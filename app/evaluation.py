"""Stratified evaluation of logged picks.

Stdlib only, so it can be unit-tested outside the image.  Every verdict is
deliberately conservative: fewer than 30 observations or an interval that
touches zero is labelled inconclusive.
"""
import math
import random
import re
from statistics import mean

# Taken-price buckets for the pick log (BET rows start at 1.20 by default).
ODDS_BUCKETS = ((1.01, 1.20), (1.20, 1.50), (1.50, 2.00), (2.00, 3.00), (3.00, math.inf))
# Closing-price buckets for the historical backtest (matches the existing table).
BACKTEST_ODDS_BUCKETS = ((1.0, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 5.0), (5.0, math.inf))
MIN_STRATUM_N = 30

_DC = {"1X", "X2", "12"}
_BTTS = {"BTTS", "NBTTS"}
_LINE = re.compile(r"^(?:[CK])?([OU])(\d+(?:\.\d+)?)$", re.I)


def bucket_label(lo, hi):
    """Short range label used by both the pick log and the backtest tables."""
    return f"{lo:.2f}+" if math.isinf(hi) else f"{lo:.2f}–{hi:.2f}"


def market_family(key):
    """Group sparse market keys into families with enough observations to assess."""
    k = str(key or "").upper()
    if k in ("1", "X", "2"):
        return "1X2 result"
    if k in _DC:
        return "Double chance"
    if k in _BTTS:
        return "BTTS"
    if _LINE.match(k):
        return "Goals O/U"
    return "Other"


def odds_bucket(price, buckets=ODDS_BUCKETS):
    """Label for a decimal price; missing/unusable prices get their own bucket."""
    try:
        p = float(price)
    except (TypeError, ValueError):
        return "No price"
    if not math.isfinite(p):
        return "No price"
    for lo, hi in buckets:
        if lo <= p < hi:
            return bucket_label(lo, hi)
    return bucket_label(buckets[-1][0], buckets[-1][1])


def mean_ci(values, draws=1000, seed=42):
    """Deterministic percentile bootstrap CI for a mean (None below two values)."""
    vals = []
    for v in values or []:
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(f):
            vals.append(f)
    n = len(vals)
    if n < 2:
        return None
    rng = random.Random(seed)
    out = []
    for _ in range(draws):
        out.append(sum(vals[rng.randrange(n)] for _ in range(n)) / n)
    out.sort()
    return (out[int(0.025 * (draws - 1))], out[int(0.975 * (draws - 1))])


def ci_verdict(n, ci, min_n=MIN_STRATUM_N):
    """Honest label for a stratum: low N and intervals touching zero are inconclusive."""
    if n < min_n:
        return f"inconclusive (N<{min_n})"
    if not ci:
        return "inconclusive (no CI)"
    lo, hi = ci
    if lo > 0:
        return "positive (CI excludes 0)"
    if hi < 0:
        return "negative (CI excludes 0)"
    return "inconclusive (CI includes 0)"


def _group_seed(group):
    return 42 + sum((i + 1) * ord(c) for i, c in enumerate(str(group)))


def _summarise(groups, min_n=MIN_STRATUM_N, draws=500):
    out = []
    for group, rows in groups.items():
        clv = [r["odds_clv"] for r in rows if r.get("odds_clv") is not None]
        novig = [r["novig_clv"] for r in rows if r.get("novig_clv") is not None]
        settled = [r for r in rows if r.get("won") is not None and r.get("price")]
        roi_vals = [r["price"] * int(r["won"]) - 1 for r in settled]
        ci = mean_ci(clv, draws=draws, seed=_group_seed(group))
        out.append({
            "group": group, "n": len(rows), "clv_n": len(clv), "settled_n": len(settled),
            "odds_clv": mean(clv) if clv else None,
            "odds_clv_ci": ci,
            "novig_clv": mean(novig) if novig else None,
            "roi": mean(roi_vals) if roi_vals else None,
            "verdict": ci_verdict(len(clv), ci, min_n),
        })
    return sorted(out, key=lambda r: str(r["group"]))


def stratify_picks(rows, bets_only=True, min_n=MIN_STRATUM_N):
    """Break the pick log into league / market-family / taken-price buckets."""
    rs = [r for r in rows if not bets_only or not r.get("no_bet")]
    groups = {}
    for keyfn, name in ((lambda r: r.get("league") or "Unknown league", "by_league"),
                        (lambda r: market_family(r.get("market_key")), "by_market"),
                        (lambda r: odds_bucket(r.get("price")), "by_odds")):
        buckets = {}
        for r in rs:
            buckets.setdefault(keyfn(r), []).append(r)
        groups[name] = _summarise(buckets, min_n=min_n)
    groups["n"] = len(rs)
    groups["bets_only"] = bool(bets_only)
    groups["min_n"] = min_n
    return groups

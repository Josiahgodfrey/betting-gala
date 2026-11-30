"""No-vig price layer: turn bookmaker quotes into comparable fair probabilities.

Raw decimal odds include the bookmaker's margin (overround).  Comparing a model
probability with a raw best price therefore mixes model skill, margin and
execution quality.  These helpers devig a *complete* market (all mutually
exclusive outcomes) under named assumptions, so edge can be computed against a
market probability rather than against a priced-in-margin number.

Devig methods follow the definitions in the SportsBettingMath benchmark:
https://sportsbettingmath.org/en/learn/multiplicative-vs-shin-devig-methods/
All four methods scored the same Brier score on 2,490 EPL matches, but they
allocate margin differently on longshots, which can flip the sign of a small
edge.  We therefore report both a baseline and a conservative estimate.
"""
import math
import re

METHODS = ("multiplicative", "shin", "power", "additive")
CONSERVATIVE = "shin"  # used with multiplicative to bracket small edges

# 1X2 is a complete three-way market; double chance is derived from its fair
# probabilities (the three DC outcomes overlap, so they cannot be devigged as a set).
RESULT_KEYS = ("1", "X", "2")
DC_FROM_RESULT = {"1X": ("1", "X"), "X2": ("X", "2"), "12": ("1", "2")}
PAIR = re.compile(r"^([A-Z]?)([OU])([0-9]+(?:\.[0-9]+)?)$")


def _prices(prices):
    out = []
    for p in prices:
        try:
            p = float(p)
        except (TypeError, ValueError):
            continue
        if 1.01 <= p < 1000:
            out.append(p)
    return out


def overround(prices, method=None):
    """Sum of raw implied probabilities minus one; None for an incomplete market."""
    vals = _prices(prices)
    if not vals:
        return None
    return sum(1.0 / p for p in vals) - 1.0


def devig(prices, method="multiplicative"):
    """Fair probabilities for a complete market of decimal prices.

    Returns a list of probabilities that sums to 1, or raises ValueError when
    the method is inapplicable (e.g. additive with negative longshot probability).
    """
    vals = _prices(prices)
    if len(vals) < 2:
        raise ValueError("a complete market needs at least two prices")
    raw = [1.0 / p for p in vals]
    total = sum(raw)
    if method == "multiplicative":
        return [r / total for r in raw]
    if method == "additive":
        out = [r - (total - 1.0) / len(raw) for r in raw]
        if min(out) <= 0:
            raise ValueError("additive devig inapplicable: negative probability")
        return out
    if method == "power":
        lo, hi = 1.0, 2.0
        while sum(r ** hi for r in raw) > 1.0 and hi < 1024:
            hi *= 2
        for _ in range(200):
            mid = (lo + hi) / 2
            if sum(r ** mid for r in raw) > 1.0:
                lo = mid
            else:
                hi = mid
        k = (lo + hi) / 2
        return [r ** k for r in raw]
    if method == "shin":
        def probs(z):
            den = 2.0 * (1.0 - z)
            return [(math.sqrt(z * z + 4.0 * (1.0 - z) * r * r / total) - z) / den
                    for r in raw]

        lo, hi = 0.0, 0.95
        for _ in range(200):
            mid = (lo + hi) / 2
            if sum(probs(mid)) > 1.0:
                lo = mid
            else:
                hi = mid
        return probs((lo + hi) / 2)
    raise ValueError(f"unknown devig method: {method}")


def _pair_key(key):
    """Return the over/under pair key for a goal/corner/card line, else None."""
    m = PAIR.match(key)
    return (m.group(1) + m.group(3)) if m else None


def market_fair_probs(best_prices, method="multiplicative"):
    """Fair probability per market key from a dict of best prices.

    Devigs 1X2 and every available over/under and BTTS pair; derives double
    chance from the fair 1X2 probabilities.  Keys without a complete quoted
    market are omitted rather than guessed.
    """
    out = {}
    if all(k in best_prices for k in RESULT_KEYS):
        prices = [best_prices[k] for k in RESULT_KEYS]
        fair = devig(prices, method)
        for k, p in zip(RESULT_KEYS, fair):
            out[k] = {"p": float(p), "overround": overround(prices), "method": method,
                      "fair_odds": 1.0 / p if p > 1e-9 else None}
        for k, parts in DC_FROM_RESULT.items():
            p = sum(out[x]["p"] for x in parts)
            out[k] = {"p": p, "overround": None, "method": method + "+derived",
                      "fair_odds": 1.0 / p if p > 1e-9 else None}
    pairs = {}
    for key in best_prices:
        pk = _pair_key(key)
        if pk:
            pairs.setdefault(pk, []).append(key)
    pairs["BTTS"] = [k for k in ("BTTS", "NBTTS") if k in best_prices]
    for pk, keys in pairs.items():
        if len(keys) != 2 or any(k in out for k in keys):
            continue
        prices = [best_prices[k] for k in keys]
        try:
            fair = devig(prices, method)
        except ValueError:
            continue
        for k, p in zip(keys, fair):
            out[k] = {"p": float(p), "overround": overround(prices), "method": method,
                      "fair_odds": 1.0 / p if p > 1e-9 else None}
    return out


def conservative_fair(fair_by_method, key):
    """Highest fair probability across methods -> smallest (safest) edge."""
    values = [fair_by_method[m].get(key, {}).get("p") for m in fair_by_method]
    values = [v for v in values if v is not None]
    return max(values) if values else None


SHARP_BOOK = "Pinnacle"


def _reference(prices, key, book):
    fair = {m: market_fair_probs(prices, m) for m in ("multiplicative", CONSERVATIVE)}
    p = conservative_fair(fair, key)
    if p is None or key not in prices:
        return None
    base = fair["multiplicative"].get(key, {})
    return {"book": book, "price": prices[key], "fair_p": p,
            "base_p": base.get("p"), "overround": base.get("overround")}


def reference_fair(quotes, key, sharp=SHARP_BOOK):
    """Sharp no-vig reference for one market key from a multi-book quote list.

    Prefers the sharp book's own complete market (Pinnacle's margin is low and its
    prices are the usual closing-line benchmark). Otherwise uses a consensus: the
    median price per outcome across books, devigged as one market. Returns
    {book, price, fair_p, base_p, overround} or None when no complete market exists.
    """
    by_book = {}
    for q in quotes or []:
        prices = by_book.setdefault(q["book"], {})
        prices[q["key"]] = max(prices.get(q["key"], 0), q["price"])
    if sharp in by_book:
        ref = _reference(by_book[sharp], key, sharp)
        if ref:
            return ref
    if not by_book:
        return None
    per_key = {}
    for prices in by_book.values():
        for k, v in prices.items():
            per_key.setdefault(k, []).append(v)
    median = {k: sorted(v)[len(v) // 2] if len(v) % 2 else
              (sorted(v)[len(v) // 2 - 1] + sorted(v)[len(v) // 2]) / 2
              for k, v in per_key.items()}
    label = next(iter(by_book)) if len(by_book) == 1 else f"consensus ({len(by_book)} books)"
    return _reference(median, key, label)

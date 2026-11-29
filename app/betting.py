"""Decision gate and scenario-only staking.

The app has no demonstrated edge against closing prices, so an `EDGE` label is not a
bet signal.  `should_bet()` applies a conservative, pre-declared gate; staking helpers
show *scenarios* only, never a recommended stake.  No API calls happen here.
"""
DEFAULT_MIN_EDGE = 0.02       # 2 percentage points of conservative edge
DEFAULT_MIN_PRICE = 1.20      # avoid short-priced near-certainties
DEFAULT_MAX_QUOTE_AGE = 3600  # seconds; matches the odds cache TTL

FLAT_STAKES = (0.0025, 0.005, 0.01)
KELLY_SCENARIOS = (("Quarter Kelly", 0.25, 0.01), ("Half Kelly", 0.5, 0.02))


def should_bet(*, edge, price, quote_age, min_edge=DEFAULT_MIN_EDGE,
               min_price=DEFAULT_MIN_PRICE, max_quote_age=DEFAULT_MAX_QUOTE_AGE,
               seen=None, fixture_id=None):
    """Return (is_bet, reasons). One selection per match; reasons are short UI labels."""
    reasons = []
    if seen is not None and fixture_id is not None:
        if fixture_id in seen:
            reasons.append("one pick per match")
        else:
            seen.add(fixture_id)
    if price is None:
        reasons.append("no price")
    elif price < min_price:
        reasons.append(f"price < {min_price:g}")
    if edge is None:
        reasons.append("no complete market")
    elif edge < min_edge:
        reasons.append(f"edge < {min_edge * 100:.1f}pp")
    if quote_age is None or quote_age > max_quote_age:
        reasons.append("stale quotes")
    return (not reasons), reasons


def kelly_fraction(p, price, fraction, cap):
    """Fractional Kelly with a hard cap; zero when there is no positive edge."""
    try:
        p, price = float(p), float(price)
    except (TypeError, ValueError):
        return 0.0
    b = price - 1.0
    if b <= 0 or p <= 0:
        return 0.0
    full = (p * b - (1.0 - p)) / b
    return max(0.0, min(full * fraction, cap))


def suggested_stake_pct(r):
    """Display-only quarter-Kelly stake (capped 1%) for a BET row."""
    if r.get("no_bet") or not r.get("price") or r.get("p") is None:
        return None
    return kelly_fraction(r["p"], r["price"], 0.25, 0.01)


def stake_scenarios(rows, bankroll):
    """Aggregate flat and fractional-Kelly scenarios for the current BET list."""
    bets = [r for r in rows if not r.get("no_bet") and r.get("price") and r.get("p") is not None]
    out = []

    def add(name, stakes, note):
        total_pct = sum(stakes)
        out.append({"name": name, "n": len(bets), "per_bet_pct": stakes[0] if stakes else None,
                    "total_pct": total_pct, "total": total_pct * bankroll,
                    "max_match_pct": max(stakes) if stakes else None, "note": note})

    for pct in FLAT_STAKES:
        add(f"Flat {pct * 100:.2f}%".replace(".00", ""), [pct] * len(bets),
            "fixed fraction of bankroll per bet")
    for name, fraction, cap in KELLY_SCENARIOS:
        stakes = [kelly_fraction(r["p"], r["price"], fraction, cap) for r in bets]
        add(f"{name} (cap {cap * 100:g}%)", stakes,
            f"{fraction:g} × Kelly, capped per match")
    return out

"""Decision gate and scenario-only staking.

The app has no demonstrated edge against closing prices, so an `EDGE` label is not a
bet signal.  `should_bet()` applies a conservative, pre-declared gate; staking helpers
show *scenarios* only, never a recommended stake.  No API calls happen here.
"""
DEFAULT_MIN_EDGE = 0.02       # 2 percentage points of conservative edge
DEFAULT_MIN_PRICE = 1.20      # avoid short-priced near-certainties
DEFAULT_MAX_QUOTE_AGE = 3600  # seconds; quote freshness gate (Kambi TTL is 10 minutes)
MAX_EDGE_PP = 50.0            # UI/clamp limit for the percentage-point control

FLAT_STAKES = (0.0025, 0.005, 0.01)
KELLY_SCENARIOS = (("Quarter Kelly", 0.25, 0.01), ("Half Kelly", 0.5, 0.02))


def edge_pp_to_fraction(value):
    """Convert the UI's percentage-point edge control to a fraction safely.

    The URL parameter `min_edge` remains a fraction for API callers; the form posts
    `min_edge_pp` (e.g. 2 means 2pp) so the visible unit and the gate agree.
    """
    try:
        pp = float(value)
    except (TypeError, ValueError):
        pp = DEFAULT_MIN_EDGE * 100
    return min(max(pp, -MAX_EDGE_PP), MAX_EDGE_PP) / 100.0


def should_bet(*, edge, price, quote_age, min_edge=DEFAULT_MIN_EDGE,
               min_price=DEFAULT_MIN_PRICE, max_quote_age=DEFAULT_MAX_QUOTE_AGE,
               seen=None, fixture_id=None):
    """Return (is_bet, reasons). One selection per match; reasons are short UI labels.

    A fixture is only marked as seen after it passes the price/edge/age checks, so a
    later market for the same match is not suppressed by an earlier unusable row.
    """
    reasons = []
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
    if not reasons and seen is not None and fixture_id is not None:
        if fixture_id in seen:
            reasons.append("one pick per match")
        else:
            seen.add(fixture_id)
    return (not reasons), reasons


# Quota plan on API-Football's free tier (100/day, app guard 90):
#   1 fixture list + up to 30 sharp BET checks + up to 30 near-close pulls = 61 calls.
MAX_BETS_PER_DAY = 30      # distinct matches that may be BET on one day
SHARP_CHECKS_PER_RUN = 30  # API-Football odds calls one /top run may spend on BET checks


def sharp_check(*, p, ref, ref_age, min_edge=DEFAULT_MIN_EDGE,
                max_quote_age=DEFAULT_MAX_QUOTE_AGE):
    """Second BET condition: the edge must also hold against a sharp reference.

    `ref` comes from pricing.reference_fair() on API-Football's multi-book quotes
    (Pinnacle no-vig when quoted, else a consensus). A row that would BET against the
    soft execution book alone is downgraded to TRACK unless the sharp edge also clears
    `min_edge`. Missing or stale references fail closed. Returns (ok, reason).
    """
    if ref is None:
        return False, "no sharp reference"
    if ref_age is None or ref_age > max_quote_age:
        return False, "stale sharp reference"
    sharp_edge = p - ref["fair_p"]
    label = ref["book"]
    if sharp_edge < min_edge:
        return False, f"{label} edge {sharp_edge * 100:.1f}pp < {min_edge * 100:.1f}pp"
    return True, f"{label} edge {sharp_edge * 100:.1f}pp"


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

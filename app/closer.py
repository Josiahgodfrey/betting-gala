"""Quota-aware near-close odds collector.

A `close` snapshot is only written here, from a forced fresh odds fetch taken shortly
before (or just after) kickoff. `/top` writes `latest` only. One attempt per fixture/day
is recorded even on failure, so retries cannot silently burn the free API quota.
"""
from datetime import datetime, timedelta, timezone

from .pricing import CONSERVATIVE, conservative_fair, market_fair_probs
from .providers import ProviderError

FINAL_STATUS = {"FT", "AET", "PEN", "CANC", "POSTP"}


def _price_maps(quotes):
    best, books = {}, {}
    for q in quotes or []:
        key, price = q.get("key"), q.get("price")
        if not key or price is None:
            continue
        if price > best.get(key, 0):
            best[key], books[key] = price, q.get("book")
    return best, books


def collect_closes(store, provider, *, now=None, before=20, after=10,
                   max_calls=10, daily_cap=30, retry=False):
    """Fetch fresh closing prices for BET rows near kickoff; return a summary dict."""
    now = now or datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    lo, hi = ((now - timedelta(days=1)).strftime("%Y-%m-%d"),
              (now + timedelta(days=2)).strftime("%Y-%m-%d"))
    budget = min(max_calls, daily_cap - store.close_calls_today(today),
                 getattr(provider, "remaining", 10 ** 6))
    summary = {"calls": 0, "budget": max(budget, 0), "stored": 0, "skipped": 0,
               "days": 0, "errors": [], "before": before, "after": after}
    if budget <= 0:
        summary["errors"].append("Close-collection budget exhausted for today.")
        return summary

    groups = {}
    for row in store.close_candidates(lo, hi):
        fid, day = row["fixture_id"], row["day"]
        if store.close_attempted(fid, day) and not retry:
            summary["skipped"] += 1
            continue
        groups.setdefault((day, fid), []).append(row)

    fixtures_by_day = {}
    for (day, fid), rows in sorted(groups.items()):
        if summary["calls"] >= budget:
            break
        if day not in fixtures_by_day:
            age = (provider.cache_age(f"fixtures_{day}")
                   if hasattr(provider, "cache_age") else None)
            # The fixture list is itself an API call when its 15-minute cache is stale.
            if age is None or age > 900:
                if summary["calls"] >= budget:
                    break
                summary["calls"] += 1
            try:
                fixtures_by_day[day] = provider.fixtures(day)
                summary["days"] += 1
            except ProviderError as e:
                fixtures_by_day[day] = []
                if "daily limit" not in str(e).lower():
                    summary["errors"].append(f"{day}: {e}")
        fx = next((f for f in fixtures_by_day[day] if f.get("id") == fid), None)
        if not fx:
            summary["skipped"] += len(rows)
            continue
        try:
            kick = datetime.fromisoformat(str(fx["date"]).replace("Z", "+00:00"))
        except (KeyError, ValueError):
            summary["skipped"] += len(rows)
            continue
        if kick.tzinfo is None:
            kick = kick.replace(tzinfo=timezone.utc)
        minutes = (kick - now).total_seconds() / 60.0
        if fx.get("status") in FINAL_STATUS or not (-after <= minutes <= before):
            summary["skipped"] += len(rows)
            continue
        if summary["calls"] >= budget:
            break

        try:
            quotes = provider.quotes(fid, force=True)
        except ProviderError as e:
            limited = "daily limit" in str(e).lower()
            store.record_close_attempt(fid, day, "skipped" if limited else "failed", str(e))
            if not limited:
                summary["errors"].append(f"fixture {fid}: {e}")
            summary["skipped"] += len(rows)
            continue
        summary["calls"] += 1
        best, books = _price_maps(quotes)
        fair_by = {m: market_fair_probs(best, m) for m in ("multiplicative", CONSERVATIVE)}
        stored = 0
        for r in rows:
            key = r["market_key"]
            price = best.get(key)
            if price is None:
                continue  # no quoted close: keep the candidate, do not fake a snapshot
            fair = conservative_fair(fair_by, key)
            base = fair_by.get("multiplicative", {}).get(key, {}).get("p")
            margin = fair_by.get("multiplicative", {}).get(key, {}).get("overround")
            store.record_snapshot(day, fid, key, "close", price, books.get(key),
                                  r["model_p"], fair, base, margin, quotes)
            stored += 1
        status = "stored" if stored else "no_price"
        store.record_close_attempt(fid, day, status, f"{len(quotes)} quotes")
        summary["stored"] += stored
        if not stored:
            summary["skipped"] += len(rows)
    return summary

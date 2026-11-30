"""Snapshot live Kambi (Unibet) odds for every league the app models.

This is the maintained replacement for the `soccerapi` package, whose Kambi host was
retired. It uses the same client the app uses for live prices (app/kambi.py), so the
CSV shows exactly what /top, Predict selected and the near-close collector see:
1X2, double chance, BTTS, every goal line and every corner line, per match.

Stdlib only; no API key; nothing secret is read or written. Usage:

    python -m scraper.kambi_odds                      # all mapped leagues
    python -m scraper.kambi_odds --leagues E0 "BRA:Serie A"
    python -m scraper.kambi_odds --check-paths        # which league paths have events
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.kambi import BOOK, KAMBI_PATHS, Kambi, KambiError, event_state, name_score, parse_quotes  # noqa: E402

DEFAULT_OUTPUT = ROOT / "SCRAPED-DATA" / "kambi_odds.csv"
# Same directory the app uses by default (ApiFootball.cache), with an explicit
# KAMBI_CACHE_DIR override so both processes can be pointed at one shared cache.
DEFAULT_CACHE = Path(os.environ.get("KAMBI_CACHE_DIR") or os.environ.get("CACHE_DIR")
                     or ROOT / "cache")
DEFAULT_BASELINE = ROOT / "FOOTBALL-DATA"
COLUMNS = ["captured_at", "Div", "kambi_path", "event_id", "start", "state",
           "home", "away", "HomeTeam", "AwayTeam", "market_key", "price", "book"]


def load_known_teams(data_dir):
    """CSV team names per Div so rows can be joined to the model; {} if unavailable."""
    if not data_dir or not Path(data_dir).exists():
        return {}
    try:
        import pandas as pd  # lazy: only needed for this optional join
        from app.data import load_matches
        df = load_matches(data_dir, verbose=False)
    except Exception:
        return {}
    recent = df[df.Date >= df.Date.max() - pd.Timedelta(days=400)]
    return {div: set(g.HomeTeam) | set(g.AwayTeam) for div, g in recent.groupby("Div")}


def canonical(name, known):
    """Best CSV spelling of a Kambi team name, or '' when nothing is convincing."""
    best, score = "", 0.0
    for team in known:
        s = name_score(name, team)
        if s > score:
            best, score = team, s
    return best if score >= 0.6 else ""


def snapshot(kambi, leagues, known=None, force=False):
    """Return (rows, summary) for the upcoming events of the given Divs."""
    known = known or {}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows, summary = [], {"leagues": {}, "events": 0, "priced_events": 0,
                         "unmapped_team_slots": 0, "errors": []}
    for div in leagues:
        path = KAMBI_PATHS.get(div)
        if not path:
            summary["errors"].append(f"{div}: no Kambi path mapped")
            continue
        try:
            events = kambi.league_events(div, force=force)
        except KambiError as e:
            summary["errors"].append(f"{div}: {e}")
            continue
        priced, unmapped = 0, 0
        for ev in events:
            if ev.get("state") == "STARTED":
                continue  # in-play prices are not pre-match odds
            try:
                payload = kambi.event(ev["id"], force=force)
            except KambiError as e:
                summary["errors"].append(f"{div} event {ev['id']}: {e}")
                continue
            # Count mapping quality for every priced-or-past event, not only events
            # that happen to have quotes right now.
            home_csv = canonical(ev["home"], known.get(div, ()))
            away_csv = canonical(ev["away"], known.get(div, ()))
            unmapped += int(not home_csv) + int(not away_csv)
            quotes = parse_quotes(payload)
            if not quotes:
                continue
            priced += 1
            for q in quotes:
                rows.append({"captured_at": now, "Div": div, "kambi_path": path,
                             "event_id": ev["id"], "start": ev.get("start"),
                             "state": event_state(payload) or ev.get("state"),
                             "home": ev["home"], "away": ev["away"],
                             "HomeTeam": home_csv, "AwayTeam": away_csv,
                             "market_key": q["key"], "price": q["price"], "book": q["book"]})
        summary["leagues"][div] = {"events": len(events), "priced": priced,
                                   "unmapped": unmapped}
        summary["events"] += len(events)
        summary["priced_events"] += priced
        summary["unmapped_team_slots"] += unmapped
    keys = sorted({r["market_key"] for r in rows})
    summary["rows"] = len(rows)
    summary["market_keys"] = keys
    summary["book"] = BOOK
    return rows, summary


def write_rows(rows, path):
    """Atomic CSV write: a failed run leaves neither a half-written file nor a temp."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent,
                                         prefix=f".{path.stem}-", suffix=".tmp",
                                         delete=False) as fh:
            tmp = Path(fh.name)
            writer = csv.DictWriter(fh, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(path)
        tmp = None
        return str(path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def check_paths(kambi, leagues):
    out = {}
    for div in leagues:
        try:
            out[div] = {"path": KAMBI_PATHS.get(div), "events": len(kambi.league_events(div))}
        except KambiError as e:
            out[div] = {"path": KAMBI_PATHS.get(div), "error": str(e)}
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--leagues", nargs="+", default=list(KAMBI_PATHS),
                        help="app league keys (Div), e.g. E0 SP1 'BRA:Serie A' (default: all)")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--baseline-dir", type=Path, default=DEFAULT_BASELINE,
                        help="CSV/ZIP history used to add the model's team names")
    parser.add_argument("--force", action="store_true", help="ignore the 10-minute cache")
    parser.add_argument("--check-paths", action="store_true",
                        help="only report how many events each league path lists")
    args = parser.parse_args(argv)
    kambi = Kambi(args.cache_dir)
    if args.check_paths:
        print(json.dumps(check_paths(kambi, args.leagues), indent=2))
        return 0
    rows, summary = snapshot(kambi, args.leagues, load_known_teams(args.baseline_dir), args.force)
    summary["output"] = write_rows(rows, args.output)
    print(json.dumps(summary, indent=2))
    return 0 if summary["events"] or not summary["errors"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

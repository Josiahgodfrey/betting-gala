"""Kambi odds client: parsing, team/kickoff matching and caching (stdlib only)."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.kambi import (Kambi, best_prices, event_state, match_event, name_score,
                       parse_events, parse_quotes)


def offer(crit_id, label, outcomes, suspended=False):
    return {"criterion": {"id": crit_id, "englishLabel": label}, "suspended": suspended,
            "outcomes": outcomes}


def out(type_, odds, line=None, status="OPEN"):
    o = {"type": type_, "odds": odds, "status": status}
    if line is not None:
        o["line"] = line
    return o


EVENT = {
    "events": [{"id": 7, "homeName": "Coventry City", "awayName": "Ipswich Town",
                "start": "2026-12-01T20:00:00Z", "state": "NOT_STARTED"}],
    "betOffers": [
        offer(1001159858, "Full Time", [out("OT_ONE", 2280), out("OT_CROSS", 3750), out("OT_TWO", 3050)]),
        offer(1001159922, "Double Chance", [out("OT_ONE_OR_CROSS", 1380), out("OT_ONE_OR_TWO", 1270),
                                            out("OT_CROSS_OR_TWO", 1640)]),
        offer(1001642858, "Both Teams To Score", [out("OT_YES", 1570), out("OT_NO", 2250)]),
        # Under listed first: order must not matter, the outcome type decides the side.
        offer(1001159926, "Total Goals", [out("OT_UNDER", 2140, 2500), out("OT_OVER", 1680, 2500)]),
        offer(1001159926, "Total Goals", [out("OT_OVER", 1030, 500), out("OT_UNDER", 11500, 500)]),
        offer(1001159926, "Total Goals", [out("OT_OVER", 21000, 6500), out("OT_UNDER", 1001, 6500, "SUSPENDED")]),
        offer(1001159897, "Total Corners", [out("OT_OVER", 1950, 9500), out("OT_UNDER", 1740, 9500)]),
        offer(1001159926, "Total Goals", [out("OT_OVER", 1500, 3500), out("OT_UNDER", 2500, 3500)],
              suspended=True),
        offer(999, "Total Goals - 1st Half", [out("OT_OVER", 2000, 500), out("OT_UNDER", 1800, 500)]),
    ],
}


class ParseTests(unittest.TestCase):
    def test_full_time_markets_use_app_keys(self):
        best = best_prices(parse_quotes(EVENT))
        self.assertEqual(best["1"], 2.28)
        self.assertEqual(best["X"], 3.75)
        self.assertEqual(best["2"], 3.05)
        self.assertEqual((best["1X"], best["12"], best["X2"]), (1.38, 1.27, 1.64))
        self.assertEqual((best["BTTS"], best["NBTTS"]), (1.57, 2.25))
        self.assertEqual((best["O2.5"], best["U2.5"]), (1.68, 2.14))
        self.assertEqual((best["O0.5"], best["U0.5"]), (1.03, 11.5))
        self.assertEqual((best["CO9.5"], best["CU9.5"]), (1.95, 1.74))

    def test_suspended_and_non_full_time_offers_are_dropped(self):
        best = best_prices(parse_quotes(EVENT))
        self.assertIn("O6.5", best)          # open side kept
        self.assertNotIn("U6.5", best)       # suspended outcome dropped
        self.assertNotIn("O3.5", best)       # whole offer suspended
        self.assertEqual(best["O0.5"], 1.03)  # 1st-half line did not overwrite full time

    def test_quotes_carry_the_book(self):
        self.assertTrue(all(q["book"] == "Unibet" for q in parse_quotes(EVENT)))

    def test_empty_and_missing_payloads(self):
        self.assertEqual(parse_quotes(None), [])
        self.assertEqual(parse_events(None), [])
        self.assertIsNone(event_state(None))
        self.assertEqual(event_state(EVENT), "NOT_STARTED")

    def test_parse_events_skips_outrights(self):
        payload = {"events": [{"event": {"id": 1, "homeName": "A", "awayName": "B",
                                         "start": "2026-12-01T20:00:00Z", "state": "NOT_STARTED"}},
                              {"event": {"id": 2, "name": "Winner 2026/27"}}]}
        self.assertEqual([e["id"] for e in parse_events(payload)], [1])


class MatchTests(unittest.TestCase):
    EVENTS = [
        {"id": 1, "home": "Coventry City", "away": "Ipswich Town", "start": "2026-12-01T20:00:00Z"},
        {"id": 2, "home": "Wolverhampton Wanderers", "away": "Nottingham Forest",
         "start": "2026-12-01T19:30:00Z"},
        {"id": 3, "home": "Manchester United", "away": "Coventry City", "start": "2026-12-08T20:00:00Z"},
    ]
    KO = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)

    def test_name_score(self):
        self.assertEqual(name_score("Ipswich", "Ipswich Town"), 0.9)
        self.assertEqual(name_score("Botafogo RJ", "Botafogo-RJ"), 1.0)
        self.assertLess(name_score("Arsenal", "Chelsea"), 0.5)
        self.assertEqual(name_score("Real Sociedad", "Sociedad"), 0.9)
        # Regression: 'ø' used to vanish, and 'troms' then matched inside 'stromsgodset'.
        self.assertEqual(name_score("Tromsø", "Tromso"), 1.0)
        self.assertLess(name_score("Tromsø", "Stromsgodset"), 0.9)
        self.assertEqual(name_score("Atlético Mineiro-MG", "Atletico-MG"), 0.9)
        self.assertEqual(name_score("Bodø/Glimt", "Bodo/Glimt"), 1.0)

    def test_matches_on_names_and_kickoff(self):
        ev = match_event(self.EVENTS, ["Coventry", "Coventry"], ["Ipswich", "Ipswich"], self.KO)
        self.assertEqual(ev["id"], 1)

    def test_exact_kickoff_rescues_short_names(self):
        ko = datetime(2026, 12, 1, 19, 30, tzinfo=timezone.utc)
        ev = match_event(self.EVENTS, ["Wolves"], ["Nott'm Forest"], ko)
        self.assertEqual(ev["id"], 2)

    def test_wrong_day_is_rejected(self):
        # Same teams' names would match, but a week apart is a different fixture.
        ev = match_event(self.EVENTS, ["Man United"], ["Coventry"], self.KO)
        self.assertIsNone(ev)

    def test_unrelated_teams_are_rejected(self):
        self.assertIsNone(match_event(self.EVENTS, ["Arsenal"], ["Chelsea"], self.KO))


class CacheTests(unittest.TestCase):
    def test_cache_and_negative_cache(self):
        calls = []

        def fetch(url):
            calls.append(url)
            return None if "missing" in url else EVENT

        with tempfile.TemporaryDirectory() as d:
            k = Kambi(d, fetch=fetch, min_interval=0)
            self.assertEqual(k.event(7)["events"][0]["id"], 7)
            k.event(7)
            self.assertEqual(len(calls), 1)              # second read served from disk
            self.assertIsNotNone(k.event_age(7))
            k.event(7, force=True)
            self.assertEqual(len(calls), 2)              # force bypasses the cache
            self.assertEqual(k.league_events("NOPE"), [])  # unmapped league: no request
            self.assertEqual(len(calls), 2)
            self.assertTrue(all("eu1.offering-api.kambicdn.com" in u for u in calls))
            self.assertTrue(any(Path(d).glob("kambi_event_7.json")))


if __name__ == "__main__":
    unittest.main()

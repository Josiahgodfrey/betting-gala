"""Kambi-first provider: no-key degradation and optional API fill-in."""
import tempfile
import unittest

from app.kambi import parse_events
from app.providers import KambiProvider, ProviderError, resolve_fixture


CATALOG = {
    "E0": {"name": "England Premier League", "teams": ["Man City", "Aston Villa"]},
}


class FakeKambi:
    """Feeds raw listView events through the real parser, like Kambi.league_events()."""
    def __init__(self, events):
        self.events = events

    def league_events(self, div):
        return parse_events({"events": [{"event": e} for e in self.events]}) if div == "E0" else []


class FakeApiFootball:
    def __init__(self, enabled=False, fixtures=None, quotes=None):
        self.enabled = enabled
        self._fixtures = fixtures or []
        self._quotes = quotes or []
        self.remaining = 10
        self.quoted_ids = []

    def cached_fixtures(self, day):
        return list(self._fixtures)

    def fixtures(self, day):
        if not self.enabled:
            raise ProviderError("API_FOOTBALL_KEY is not set")
        return list(self._fixtures)

    def cached_quotes(self, fixture_id):
        return list(self._quotes)

    def quotes(self, fixture_id, force=False):
        if not self.enabled:
            raise ProviderError("API_FOOTBALL_KEY is not set")
        self.quoted_ids.append(fixture_id)
        return list(self._quotes)

    def cache_age(self, key):
        return 120


class HybridProviderTests(unittest.TestCase):
    EVENTS = [{"id": 77, "homeName": "Manchester City", "awayName": "Aston Villa",
               "start": "2026-11-30T20:00:00Z", "state": "NOT_STARTED"}]

    def test_missing_key_never_breaks_fixtures_or_resolve(self):
        with tempfile.TemporaryDirectory() as d:
            p = KambiProvider(cache_dir=d, kambi=FakeKambi(self.EVENTS),
                              api=FakeApiFootball(enabled=False))
            rows = p.fixtures("2026-11-30")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["id"], 77)
            self.assertEqual(rows[0]["source"], "kambi")
            self.assertEqual(rows[0]["div"], "E0")
            m = resolve_fixture(CATALOG, rows[0])
            self.assertEqual(m["div"], "E0")
            self.assertEqual((m["home"], m["away"]), ("Man City", "Aston Villa"))
            self.assertFalse(p.sharp_available)
            self.assertEqual(p.quotes(77), [])  # no key error reaches /top
            with self.assertRaises(ProviderError):
                p.quotes(77, force=True)         # forced close never fakes a reference

    def test_nameless_events_are_skipped_not_crashing(self):
        # Kambi league feeds also list outrights/specials with no home/away team
        # (production /top crashed with "normalize() argument 2 must be str, not None").
        events = self.EVENTS + [
            {"id": 78, "homeName": None, "awayName": None, "name": "Premier League 2026/27",
             "start": "2026-11-30T21:00:00Z", "state": "NOT_STARTED"},
            {"id": 79, "homeName": "Man City", "start": "2026-11-30T21:00:00Z"}]
        with tempfile.TemporaryDirectory() as d:
            p = KambiProvider(cache_dir=d, kambi=FakeKambi(events), api=FakeApiFootball())
            rows = p.fixtures("2026-11-30")
            self.assertEqual([r["id"] for r in rows], [77])

    def test_resolve_survives_missing_team_names(self):
        for home, away in ((None, "Aston Villa"), ("Man City", None), (None, None), ("", "")):
            fx = {"div": "E0", "country": None, "league": None, "home": home, "away": away}
            self.assertIsNone(resolve_fixture(CATALOG, fx))

    def test_api_fill_in_maps_scores_and_sharp_quotes(self):
        api_fx = [{"id": 900, "date": "2026-11-30T20:00:00Z", "time": "20:00",
                   "status": "FT", "home_goals": 2, "away_goals": 1,
                   "league": "Premier League", "country": "England", "league_id": 1,
                   "home": "Manchester City", "away": "Aston Villa", "source": "api-football"}]
        quotes = [{"book": "Pinnacle", "key": "1", "price": 2.1}]
        with tempfile.TemporaryDirectory() as d:
            api = FakeApiFootball(enabled=True, fixtures=api_fx, quotes=quotes)
            p = KambiProvider(cache_dir=d, kambi=FakeKambi(self.EVENTS), api=api)
            rows = p.fixtures("2026-11-30")
            self.assertEqual(rows[0]["api_fixture_id"], 900)
            self.assertEqual((rows[0]["home_goals"], rows[0]["away_goals"]), (2, 1))
            self.assertEqual(p.quotes(77), quotes)
            self.assertEqual(api.quoted_ids, [900])
            self.assertEqual(p.cache_age("odds_77"), 120)


if __name__ == "__main__":
    unittest.main()

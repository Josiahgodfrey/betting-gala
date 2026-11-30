"""Unit tests for the quota-aware near-close collector.
Run: python -m unittest tests/test_closer.py
"""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from app.closer import collect_closes
from app.providers import ProviderError
from app.store import Store


class FakeProvider:
    def __init__(self, fixtures, quotes, remaining=100, fixture_age=0):
        self.fixtures_list = fixtures
        self.quotes_map = quotes
        self.remaining = remaining
        self.age = fixture_age
        self.calls = []

    def fixtures(self, day):
        return self.fixtures_list

    def cache_age(self, key):
        return self.age

    def quotes(self, fixture_id, force=False):
        self.calls.append((fixture_id, force))
        if isinstance(self.quotes_map, Exception):
            raise self.quotes_map
        return self.quotes_map[fixture_id]


class CloserTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.now = datetime.now(timezone.utc)
        self.day = self.now.strftime("%Y-%m-%d")
        self.store.record_pick(self.day, 1, "L", "A", "B", "O1.5", 1.30,
                               "BookA", 0.80, 0.75, 0.05, False, "gate passed")
        self.store.record_snapshot(self.day, 1, "O1.5", "pick", 1.30, "BookA",
                                   0.80, 0.75, 0.74, 0.04, [])
        self.quotes = {1: [
            {"book": "B1", "key": "O1.5", "price": 1.40},
            {"book": "B1", "key": "U1.5", "price": 2.90},
        ]}

    def tearDown(self):
        self.tmp.cleanup()

    def provider(self, minutes=10, **kw):
        kick = self.now + timedelta(minutes=minutes)
        fx = [{"id": 1, "date": kick.isoformat(), "status": "NS"}]
        return FakeProvider(fx, self.quotes, **kw)

    def test_forced_close_is_stored_once(self):
        p = self.provider()
        r = collect_closes(self.store, p, now=self.now)
        self.assertEqual(r["stored"], 1)
        self.assertEqual(p.calls, [(1, True)])  # forced, not cached
        row = self.store.picks_with_clv()[0]
        self.assertEqual(row["ref_phase"], "close")
        self.assertAlmostEqual(row["ref_price"], 1.40)
        # Took 1.30, closed 1.40: the line drifted away, so CLV is negative.
        self.assertAlmostEqual(row["odds_clv"], 1.30 / 1.40 - 1)
        self.assertLess(row["odds_clv"], 0)
        self.assertTrue(self.store.close_attempted(1, self.day))

        again = collect_closes(self.store, p, now=self.now)
        self.assertEqual(again["stored"], 0)
        self.assertEqual(p.calls, [(1, True)])  # no second API call

    def test_close_is_pinnacle_not_best_price(self):
        self.quotes = {1: [
            {"book": "Soft", "key": "O1.5", "price": 1.50},
            {"book": "Soft", "key": "U1.5", "price": 2.40},
            {"book": "Pinnacle", "key": "O1.5", "price": 1.36},
            {"book": "Pinnacle", "key": "U1.5", "price": 3.20},
        ]}
        r = collect_closes(self.store, self.provider(), now=self.now)
        self.assertEqual(r["stored"], 1)
        row = self.store.picks_with_clv()[0]
        self.assertEqual(row["ref_price"], 1.36)   # sharp close, not the 1.50 best price
        snap_fair = (1 / 1.36) / (1 / 1.36 + 1 / 3.20)
        self.assertAlmostEqual(row["ref_fair_p"], snap_fair, delta=0.01)

    def test_outside_window_is_skipped(self):
        p = self.provider(minutes=120)
        r = collect_closes(self.store, p, now=self.now)
        self.assertEqual(r["stored"], 0)
        self.assertEqual(p.calls, [])

    def test_zero_remaining_quota_is_not_spent(self):
        p = self.provider(remaining=0)
        r = collect_closes(self.store, p, now=self.now)
        self.assertEqual(r["calls"], 0)
        self.assertEqual(p.calls, [])
        self.assertTrue(r["errors"])

    def test_failed_fetch_is_recorded_and_not_retried(self):
        p = self.provider()
        p.quotes_map = ProviderError("API-Football HTTP 429")
        r = collect_closes(self.store, p, now=self.now)
        self.assertEqual(r["stored"], 0)
        self.assertTrue(r["errors"])
        self.assertTrue(self.store.close_attempted(1, self.day))
        again = collect_closes(self.store, p, now=self.now)
        self.assertEqual(p.calls, [(1, True)])  # still only one call

    def test_stale_fixture_cache_counts_against_budget(self):
        p = self.provider(fixture_age=9999)
        r = collect_closes(self.store, p, now=self.now, max_calls=1)
        self.assertEqual(r["calls"], 1)  # fixture list used the whole budget
        self.assertEqual(p.calls, [])  # no odds call
        self.assertEqual(r["stored"], 0)


if __name__ == "__main__":
    unittest.main()

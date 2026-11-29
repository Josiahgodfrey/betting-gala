"""Unit tests for the pick/CLV log. Run: python -m unittest tests/test_store.py"""
import tempfile
import unittest
from pathlib import Path

from app.store import Store, market_won


class MarketWonTests(unittest.TestCase):
    def test_result_and_double_chance(self):
        for key, expected in (("1", True), ("X", False), ("2", False),
                              ("1X", True), ("X2", False), ("12", True)):
            with self.subTest(key=key):
                self.assertIs(market_won(key, 2, 0), expected)

    def test_btts(self):
        self.assertIs(market_won("BTTS", 1, 1), True)
        self.assertIs(market_won("NBTTS", 1, 1), False)
        self.assertIs(market_won("NBTTS", 0, 2), True)

    def test_goal_lines_and_push(self):
        self.assertIs(market_won("O2.5", 2, 1), True)
        self.assertIs(market_won("U2.5", 2, 1), False)
        self.assertIs(market_won("O2.0", 1, 1), None)
        self.assertIs(market_won("U3.0", 1, 2), None)

    def test_missing_score(self):
        self.assertIsNone(market_won("1X", None, None))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_snapshots_are_immutable_for_pick_and_close(self):
        s = self.store
        args = ("2026-11-29", 1, "O1.5", "pick", 1.30, "BookA",
                0.80, 0.75, 0.74, 0.04, [])
        s.record_snapshot(*args)
        s.record_snapshot("2026-11-29", 1, "O1.5", "pick", 9.99, "BookB",
                          0.80, 0.75, 0.74, 0.04, [])
        s.record_snapshot("2026-11-29", 1, "O1.5", "latest", 1.30, "BookA",
                          0.80, 0.75, 0.74, 0.04, [])
        s.record_snapshot("2026-11-29", 1, "O1.5", "latest", 1.20, "BookB",
                          0.80, 0.77, 0.76, 0.04, [])
        rows = s.picks_with_clv()
        # No picks yet, inspect the join directly through a pick insertion below.
        s.record_pick("2026-11-29", 1, "L", "A", "B", "O1.5", 1.30, "BookA",
                      0.80, 0.75, 0.05, False)
        row = s.picks_with_clv()[0]
        self.assertEqual(rows, [])
        self.assertEqual(row["taken_price"], 1.30)
        self.assertEqual(row["taken_book"], "BookA")
        self.assertEqual(row["ref_price"], 1.20)  # latest replaced, pick did not
        self.assertEqual(row["ref_phase"], "latest")
        self.assertAlmostEqual(row["odds_clv"], 1.20 / 1.30 - 1.0)

    def test_pick_dedup_and_settlement(self):
        s = self.store
        for _ in range(2):
            s.record_pick("2026-11-29", 2, "L", "C", "D", "1X", 1.25, "BookA",
                          0.82, 0.77, 0.05, False, "pre-set gate passed")
        self.assertEqual(len(s.picks_with_clv()), 1)
        self.assertEqual(s.refresh_results([
            {"id": 2, "status": "NS", "home_goals": None, "away_goals": None}]), 0)
        self.assertEqual(s.refresh_results([
            {"id": 2, "status": "FT", "home_goals": 1, "away_goals": 1}]), 1)
        row = s.picks_with_clv()[0]
        self.assertEqual(row["status"], "settled")
        self.assertEqual(row["won"], 1)
        self.assertEqual(row["reason"], "pre-set gate passed")
        summary = s.summary()
        self.assertEqual(summary["n"], 1)
        self.assertAlmostEqual(summary["hit_rate"], 1.0)
        self.assertAlmostEqual(summary["roi"], 0.25)
        self.assertEqual(s.refresh_results([
            {"id": 2, "status": "FT", "home_goals": 2, "away_goals": 0}]), 0)

    def test_no_bet_excluded_from_bet_summary(self):
        s = self.store
        s.record_pick("2026-11-29", 3, "L", "E", "F", "O0.5", 1.05,
                      "BookA", 0.86, 0.91, -0.05, True)
        s.refresh_results([{"id": 3, "status": "FT", "home_goals": 0,
                            "away_goals": 0}])
        self.assertEqual(s.summary()["n"], 0)
        self.assertEqual(s.summary(bets_only=False)["n"], 1)


if __name__ == "__main__":
    unittest.main()

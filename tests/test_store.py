"""Unit tests for the pick/CLV log. Run: python -m unittest tests/test_store.py"""
import tempfile
import unittest
from pathlib import Path

from app.store import Store, market_won, summarise_bets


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
        # Took 1.30, line shortened to 1.20: the pick beat the close (positive CLV).
        self.assertAlmostEqual(row["odds_clv"], 1.30 / 1.20 - 1.0)
        self.assertGreater(row["odds_clv"], 0)
        self.assertAlmostEqual(row["novig_clv"], 0.77 - 0.75)  # fair p rose toward the pick

    def test_bet_fixtures_counts_distinct_bet_matches_per_day(self):
        s = self.store
        s.record_pick("2026-11-30", 1, "L", "A", "B", "O1.5", 1.30, "Unibet", 0.8, 0.75, 0.05, False)
        s.record_pick("2026-11-30", 2, "L", "C", "D", "1X", 1.40, "Unibet", 0.8, 0.70, 0.10, True)
        s.record_pick("2026-12-01", 3, "L", "E", "F", "O2.5", 1.90, "Unibet", 0.6, 0.52, 0.08, False)
        self.assertEqual(s.bet_fixtures("2026-11-30"), {1})   # TRACK and other days excluded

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


class MyBetsTests(unittest.TestCase):
    DAY = "2026-11-30"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = Store(self.tmp.name)
        for fid, key, price, no_bet in ((1, "O1.5", 1.30, False), (2, "1X", 1.40, True),
                                        (3, "O2.5", 1.90, False)):
            self.s.record_pick(self.DAY, fid, "L", f"H{fid}", f"A{fid}", key, price,
                               "Unibet", 0.8, 0.7, 0.05, no_bet)
        self.ids = {r["fixture_id"]: r["id"] for r in self.s.picks_with_clv()}

    def tearDown(self):
        self.tmp.cleanup()

    def test_choose_update_and_remove(self):
        i = self.ids
        r = self.s.set_my_bets(self.DAY, {i[1]: (2.0, None), i[2]: (1.0, 1.45)})
        self.assertEqual((r["added"], r["removed"]), (2, 0))
        mine = {b["fixture_id"]: b for b in self.s.my_bets()}
        self.assertEqual(mine[1]["my_price"], 1.30)   # blank price -> logged price
        self.assertEqual(mine[2]["my_price"], 1.45)   # price actually obtained
        r = self.s.set_my_bets(self.DAY, {i[1]: (3.0, None)})
        self.assertEqual((r["updated"], r["removed"]), (1, 1))
        self.assertEqual([(b["fixture_id"], b["stake"]) for b in self.s.my_bets()], [(1, 3.0)])

    def test_settled_picks_are_locked(self):
        i = self.ids
        self.s.set_my_bets(self.DAY, {i[1]: (1.0, None)})
        self.s.refresh_results([{"id": 1, "status": "FT", "home_goals": 2, "away_goals": 0},
                                {"id": 3, "status": "FT", "home_goals": 0, "away_goals": 0}])
        # Try to drop the winner and add the (now known) loser: both refused.
        r = self.s.set_my_bets(self.DAY, {i[3]: (1.0, None)})
        self.assertEqual(r["locked"], 2)
        self.assertEqual([b["fixture_id"] for b in self.s.my_bets()], [1])

    def test_reselecting_a_settled_pick_is_reported_as_locked(self):
        i = self.ids
        self.s.set_my_bets(self.DAY, {i[1]: (1.0, None)})
        self.s.refresh_results([{"id": 1, "status": "FT", "home_goals": 2,
                                 "away_goals": 0}])
        # Even an unchanged resubmission is a refused edit, not a silent no-op.
        r = self.s.set_my_bets(self.DAY, {i[1]: (3.0, 2.0)})
        self.assertEqual(r["locked"], 1)
        self.assertEqual([(b["fixture_id"], b["stake"]) for b in self.s.my_bets()], [(1, 1.0)])

    def test_pnl_and_summary(self):
        i = self.ids
        self.s.set_my_bets(self.DAY, {i[1]: (2.0, 1.35), i[2]: (1.0, None), i[3]: (1.0, None)})
        self.s.refresh_results([{"id": 1, "status": "FT", "home_goals": 2, "away_goals": 0},
                                {"id": 2, "status": "FT", "home_goals": 0, "away_goals": 1}])
        rows = {b["fixture_id"]: b for b in self.s.my_bets()}
        self.assertAlmostEqual(rows[1]["pnl"], 2.0 * 0.35)   # won at your price
        self.assertEqual(rows[2]["pnl"], -1.0)                # lost
        self.assertIsNone(rows[3]["pnl"])                     # still open
        s = summarise_bets(list(rows.values()))
        self.assertEqual((s["n"], s["settled"], s["open"], s["wins"], s["track"]), (3, 2, 1, 1, 1))
        self.assertAlmostEqual(s["pnl"], 0.70 - 1.0)
        self.assertAlmostEqual(s["roi"], (0.70 - 1.0) / 3.0)

    def test_other_days_are_untouched(self):
        self.s.record_pick("2026-12-01", 9, "L", "X", "Y", "O2.5", 2.0, "Unibet", 0.6, 0.5, 0.1, False)
        other = [r["id"] for r in self.s.picks_with_clv() if r["fixture_id"] == 9][0]
        self.s.set_my_bets("2026-12-01", {other: (1.0, None)})
        self.s.set_my_bets(self.DAY, {})
        self.assertEqual([b["fixture_id"] for b in self.s.my_bets()], [9])


if __name__ == "__main__":
    unittest.main()

"""Unit tests for the BET/TRACK gate and scenario staking.
Run: python -m unittest tests/test_betting.py
"""
import unittest

from app.betting import (edge_pp_to_fraction, kelly_fraction, should_bet,
                         stake_scenarios, suggested_stake_pct)


class GateTests(unittest.TestCase):
    def test_ui_edge_percentage_points_become_a_fraction(self):
        self.assertAlmostEqual(edge_pp_to_fraction(2), 0.02)
        self.assertAlmostEqual(edge_pp_to_fraction(50), 0.5)
        self.assertAlmostEqual(edge_pp_to_fraction(-100), -0.5)
        self.assertAlmostEqual(edge_pp_to_fraction("bad"), 0.02)

    def test_clean_pick_passes(self):
        ok, reasons = should_bet(edge=0.03, price=1.50, quote_age=120,
                                 min_edge=0.02, min_price=1.20)
        self.assertTrue(ok)
        self.assertEqual(reasons, [])

    def test_all_gate_failures_are_reported(self):
        ok, reasons = should_bet(edge=0.01, price=1.10, quote_age=7200,
                                 min_edge=0.02, min_price=1.20)
        self.assertFalse(ok)
        self.assertIn("edge < 2.0pp", reasons)
        self.assertIn("price < 1.2", reasons)
        self.assertIn("stale quotes", reasons)

    def test_missing_price_and_market(self):
        ok, reasons = should_bet(edge=None, price=None, quote_age=10)
        self.assertFalse(ok)
        self.assertIn("no price", reasons)
        self.assertIn("no complete market", reasons)

    def test_one_pick_per_match(self):
        seen = set()
        should_bet(edge=0.05, price=2.0, quote_age=10, seen=seen, fixture_id=7)
        ok, reasons = should_bet(edge=0.05, price=2.0, quote_age=10,
                                 seen=seen, fixture_id=7)
        self.assertFalse(ok)
        self.assertIn("one pick per match", reasons)

    def test_failed_rows_do_not_consume_a_fixture_slot(self):
        seen = set()
        # Edge, price and quote-age failures must not block a later good market.
        for edge, price, age in ((0.01, 2.0, 10), (0.05, 1.10, 10), (0.05, 2.0, 7200)):
            ok, reasons = should_bet(edge=edge, price=price, quote_age=age,
                                     seen=seen, fixture_id=7)
            self.assertFalse(ok)
            self.assertNotIn(7, seen)
        ok, reasons = should_bet(edge=0.05, price=2.0, quote_age=10,
                                 seen=seen, fixture_id=7)
        self.assertTrue(ok, reasons)
        self.assertEqual(seen, {7})


class StakingTests(unittest.TestCase):
    def test_fractional_kelly_is_capped(self):
        # Full Kelly = 20%; quarter = 5% but cap at 1%.
        self.assertAlmostEqual(kelly_fraction(0.6, 2.0, 0.25, 0.01), 0.01)
        self.assertEqual(kelly_fraction(0.5, 2.0, 0.25, 0.01), 0.0)
        self.assertEqual(kelly_fraction(0.6, 1.0, 0.25, 0.01), 0.0)

    def test_track_rows_have_no_stake(self):
        self.assertIsNone(suggested_stake_pct({"no_bet": True, "price": 2.0, "p": 0.6}))
        self.assertAlmostEqual(
            suggested_stake_pct({"no_bet": False, "price": 2.0, "p": 0.6}), 0.01)

    def test_scenarios_ignore_track_rows(self):
        rows = [{"no_bet": False, "price": 2.0, "p": 0.6},
                {"no_bet": True, "price": 1.5, "p": 0.5}]
        s = stake_scenarios(rows, 1000)
        self.assertEqual(len(s), 5)  # three flat + two fractional Kelly
        self.assertEqual(s[0]["n"], 1)
        self.assertAlmostEqual(s[0]["total"], 2.5)
        self.assertAlmostEqual(s[3]["total_pct"], 0.01)  # quarter Kelly capped 1%
        self.assertAlmostEqual(s[4]["total_pct"], 0.02)  # half Kelly capped 2%


if __name__ == "__main__":
    unittest.main()

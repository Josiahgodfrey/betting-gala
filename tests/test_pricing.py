"""Unit tests for the no-vig price layer. Run: python -m unittest tests/test_pricing.py"""
import unittest

from app.pricing import (conservative_fair, devig, market_fair_probs,
                         overround)


class DevigTests(unittest.TestCase):
    def test_overround(self):
        self.assertAlmostEqual(overround([2.0, 2.0]), 0.0)
        self.assertAlmostEqual(overround([1.95, 1.95]), 0.025641, places=5)

    def test_all_methods_sum_to_one(self):
        prices = [1.33, 5.20, 9.80]
        for method in ("multiplicative", "power", "shin", "additive"):
            with self.subTest(method=method):
                self.assertAlmostEqual(sum(devig(prices, method)), 1.0, places=8)
                self.assertTrue(all(p > 0 for p in devig(prices, method)))

    def test_conservative_shifts_longshot_down(self):
        prices = [1.33, 5.20, 9.80]
        base = devig(prices, "multiplicative")
        shin = devig(prices, "shin")
        self.assertLess(shin[2], base[2])   # longshot loses probability
        self.assertGreater(shin[0], base[0])  # favourite gains probability
        fair = {m: {k: {"p": float(p)} for k, p in zip(("1", "X", "2"), devig(prices, m))}
                for m in ("multiplicative", "shin")}
        self.assertAlmostEqual(conservative_fair(fair, "2"), base[2])
        self.assertAlmostEqual(conservative_fair(fair, "1"), shin[0])

    def test_additive_inapplicable_when_negative(self):
        with self.assertRaises(ValueError):
            devig([1.10, 5.00, 100.00], "additive")


class MarketTests(unittest.TestCase):
    def setUp(self):
        self.prices = {"1": 1.33, "X": 5.20, "2": 9.80,
                       "O2.5": 1.95, "U2.5": 1.95,
                       "BTTS": 1.80, "NBTTS": 2.10}

    def test_double_chance_derived_from_result(self):
        fair = market_fair_probs(self.prices)
        self.assertAlmostEqual(fair["1X"]["p"], fair["1"]["p"] + fair["X"]["p"])
        self.assertAlmostEqual(fair["X2"]["p"], fair["X"]["p"] + fair["2"]["p"])
        self.assertIsNone(fair["1X"]["overround"])

    def test_pairs_devigged(self):
        fair = market_fair_probs(self.prices)
        self.assertAlmostEqual(fair["O2.5"]["p"], 0.5)
        self.assertAlmostEqual(fair["BTTS"]["p"] + fair["NBTTS"]["p"], 1.0)

    def test_incomplete_market_is_omitted(self):
        prices = dict(self.prices)
        del prices["2"]
        fair = market_fair_probs(prices)
        self.assertNotIn("1", fair)
        self.assertNotIn("1X", fair)
        self.assertIn("O2.5", fair)


if __name__ == "__main__":
    unittest.main()

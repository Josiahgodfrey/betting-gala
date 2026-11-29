"""Unit tests for stratified pick evaluation (stdlib only).
Run: python -m unittest tests/test_evaluation.py
"""
import unittest

from app.evaluation import (bucket_label, ci_verdict, market_family, mean_ci,
                            odds_bucket, stratify_picks)


class HelpersTests(unittest.TestCase):
    def test_market_families(self):
        self.assertEqual(market_family("1"), "1X2 result")
        self.assertEqual(market_family("1X"), "Double chance")
        self.assertEqual(market_family("O2.5"), "Goals O/U")
        self.assertEqual(market_family("BTTS"), "BTTS")
        self.assertEqual(market_family(None), "Other")

    def test_odds_buckets(self):
        self.assertEqual(odds_bucket(1.19), "1.01–1.20")
        self.assertEqual(odds_bucket(1.20), "1.20–1.50")
        self.assertEqual(odds_bucket(3.0), "3.00+")
        self.assertEqual(odds_bucket(None), "No price")
        self.assertEqual(bucket_label(1.0, 1.5), "1.00–1.50")

    def test_ci_and_verdicts(self):
        self.assertIsNone(mean_ci([0.1]))
        ci = mean_ci([0.1] * 10, draws=100, seed=1)
        self.assertAlmostEqual(ci[0], 0.1)
        self.assertAlmostEqual(ci[1], 0.1)
        self.assertEqual(ci_verdict(29, ci), "inconclusive (N<30)")
        self.assertEqual(ci_verdict(30, (-0.1, 0.1)), "inconclusive (CI includes 0)")
        self.assertEqual(ci_verdict(30, (0.01, 0.05)), "positive (CI excludes 0)")
        self.assertEqual(ci_verdict(30, (-0.05, -0.01)), "negative (CI excludes 0)")


class StratifyTests(unittest.TestCase):
    def setUp(self):
        self.rows = [{
            "league": "L1", "market_key": "O1.5", "price": 1.40,
            "no_bet": False, "won": 1, "odds_clv": 0.05, "novig_clv": 0.01,
        } for _ in range(6)]
        self.rows.append({
            "league": "L2", "market_key": "1X", "price": 1.10,
            "no_bet": True, "won": 0, "odds_clv": -0.02, "novig_clv": -0.01,
        })

    def test_bets_only_and_group_counts(self):
        s = stratify_picks(self.rows, bets_only=True, min_n=2)
        self.assertEqual(s["n"], 6)
        self.assertEqual(s["by_league"][0]["group"], "L1")
        self.assertEqual(s["by_league"][0]["n"], 6)
        self.assertEqual(s["by_market"][0]["group"], "Goals O/U")
        self.assertEqual(s["by_odds"][0]["group"], "1.20–1.50")
        self.assertTrue(s["by_odds"][0]["verdict"].startswith("positive"))

    def test_include_track_adds_second_stratum(self):
        s = stratify_picks(self.rows, bets_only=False, min_n=2)
        self.assertEqual(s["n"], 7)
        groups = {r["group"] for r in s["by_odds"]}
        self.assertIn("1.01–1.20", groups)
        self.assertIn("1.20–1.50", groups)

    def test_low_n_is_inconclusive(self):
        s = stratify_picks(self.rows[:1], bets_only=True, min_n=30)
        self.assertEqual(s["by_league"][0]["verdict"], "inconclusive (N<30)")


if __name__ == "__main__":
    unittest.main()

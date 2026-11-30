"""Sharp reference (Pinnacle / consensus) and the second BET condition (stdlib only)."""
import unittest

from app.betting import sharp_check
from app.pricing import reference_fair


def q(book, key, price):
    return {"book": book, "key": key, "price": price}


QUOTES = [
    q("Pinnacle", "O2.5", 1.90), q("Pinnacle", "U2.5", 2.00),
    q("Bet365", "O2.5", 1.80), q("Bet365", "U2.5", 2.00),
    q("Betano", "O2.5", 1.85), q("Betano", "U2.5", 1.95),
    q("1xBet", "O2.5", 2.10), q("1xBet", "U2.5", 1.75),
]


class ReferenceTests(unittest.TestCase):
    def test_pinnacle_is_preferred(self):
        ref = reference_fair(QUOTES, "O2.5")
        self.assertEqual(ref["book"], "Pinnacle")
        self.assertEqual(ref["price"], 1.90)
        # Pinnacle no-vig: (1/1.9) / (1/1.9 + 1/2.0) = 0.5128; Shin is never lower.
        self.assertGreaterEqual(ref["fair_p"], 0.5128 - 1e-4)
        self.assertLess(ref["fair_p"], 0.52)

    def test_consensus_when_pinnacle_lacks_the_market(self):
        quotes = [x for x in QUOTES if x["book"] != "Pinnacle"]
        ref = reference_fair(quotes, "O2.5")
        self.assertEqual(ref["book"], "consensus (3 books)")
        self.assertEqual(ref["price"], 1.85)   # median of 1.80 / 1.85 / 2.10

    def test_pinnacle_with_incomplete_market_falls_back(self):
        quotes = [x for x in QUOTES if not (x["book"] == "Pinnacle" and x["key"] == "U2.5")]
        self.assertTrue(reference_fair(quotes, "O2.5")["book"].startswith("consensus"))

    def test_single_book_keeps_its_name(self):
        ref = reference_fair([q("B1", "O1.5", 1.40), q("B1", "U1.5", 2.90)], "O1.5")
        self.assertEqual((ref["book"], ref["price"]), ("B1", 1.40))

    def test_no_complete_market(self):
        self.assertIsNone(reference_fair([q("Pinnacle", "O2.5", 1.9)], "O2.5"))
        self.assertIsNone(reference_fair([], "O2.5"))


class SharpCheckTests(unittest.TestCase):
    REF = {"book": "Pinnacle", "fair_p": 0.50}

    def test_passes_when_sharp_edge_clears(self):
        ok, why = sharp_check(p=0.53, ref=self.REF, ref_age=60, min_edge=0.02)
        self.assertTrue(ok)
        self.assertEqual(why, "Pinnacle edge 3.0pp")

    def test_downgrades_when_edge_exists_only_against_soft_book(self):
        ok, why = sharp_check(p=0.51, ref=self.REF, ref_age=60, min_edge=0.02)
        self.assertFalse(ok)
        self.assertEqual(why, "Pinnacle edge 1.0pp < 2.0pp")

    def test_fails_closed(self):
        self.assertEqual(sharp_check(p=0.9, ref=None, ref_age=60),
                         (False, "no sharp reference"))
        self.assertEqual(sharp_check(p=0.9, ref=self.REF, ref_age=7200),
                         (False, "stale sharp reference"))
        self.assertEqual(sharp_check(p=0.9, ref=self.REF, ref_age=None),
                         (False, "stale sharp reference"))


if __name__ == "__main__":
    unittest.main()

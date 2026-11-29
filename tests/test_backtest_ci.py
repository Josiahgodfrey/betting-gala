"""Unit checks for backtest uncertainty helpers (run inside the image: numpy is required).

    docker run --rm -v %CD%:/work -w /work footy-predictor:latest \
        python -m unittest tests/test_backtest_ci.py
"""
import unittest

import numpy as np

from app.model import blend, bootstrap_ci


class BootstrapTests(unittest.TestCase):
    def test_ci_is_deterministic_and_brackets_estimate(self):
        data = np.arange(200) / 199.0
        stat = lambda s: float(data[s].mean())
        a = bootstrap_ci(stat, 200, draws=500)
        b = bootstrap_ci(stat, 200, draws=500)
        self.assertEqual(a, b)
        self.assertLessEqual(a[0], a[1])
        self.assertGreater(a[0], 0.4)
        self.assertLess(a[1], 0.6)

    def test_empty_stat_returns_none(self):
        self.assertIsNone(bootstrap_ci(lambda s: np.nan, 10, draws=20))


class BlendTests(unittest.TestCase):
    def test_log_linear_pool_is_normalised(self):
        p = np.array([[0.5, 0.3, 0.2]])
        q = np.array([[0.4, 0.4, 0.2]])
        for w in (0.0, 0.25, 0.75, 1.0):
            with self.subTest(w=w):
                out = blend(p, q, w)
                self.assertAlmostEqual(out.sum(), 1.0)
                self.assertTrue(np.all(out > 0))


if __name__ == "__main__":
    unittest.main()

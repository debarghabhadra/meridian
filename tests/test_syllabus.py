"""Syllabus additions: PAM, ID3 gain, discrete Naive Bayes example, chi-square, rule quality, regression, rounding."""
import itertools
import unittest

import numpy as np

from backend import config as C
from backend import insight as I
from backend import mining as M
from tests.test_features import Base, call


class PamTests(unittest.TestCase):
    def test_pam_finds_the_optimal_medoids_on_a_small_problem(self):
        rng = np.random.default_rng(1)
        X = np.r_[rng.normal(0, 1, (12, 2)), rng.normal(6, 1, (12, 2))]
        D = np.sqrt(((X[:, None] - X[None]) ** 2).sum(-1))
        med, lab = M.kmedoids(D, 2)
        best = min(D[:, list(c)].min(1).sum() for c in itertools.combinations(range(len(D)), 2))
        self.assertAlmostEqual(D[:, med].min(1).sum(), best, places=6)

    def test_pam_trace_never_increases(self):
        rng = np.random.default_rng(2)
        D = rng.random((60, 60)); D = (D + D.T) / 2; np.fill_diagonal(D, 0)
        tr = []
        M.kmedoids(D, 4, trace=tr)
        self.assertTrue(all(b <= a + 1e-9 for a, b in zip(tr, tr[1:])))


class SyllabusEndpointTests(Base):
    def test_id3_gain_is_info_minus_expected_info(self):
        _, w = call("GET", "workings", tok=self.welfare)
        for r in w["id3"]["rows"]:
            self.assertAlmostEqual(r["gain"], w["id3"]["info_d"] - r["info_a"], places=3)
        self.assertEqual(w["id3"]["rows"][0]["question"], w["id3"]["root"])

    def test_naive_bayes_example_posteriors_sum_to_one(self):
        _, w = call("GET", "workings", tok=self.welfare)
        self.assertAlmostEqual(sum(c["posterior"] for c in w["nb"]["classes"]), 1.0, places=2)

    def test_factors_use_chi_square_at_five_percent(self):
        _, f = call("GET", "factors", tok=self.welfare)
        for g in f["all_gaps"]:
            if g["chi2"]:
                self.assertEqual(g["strong"], g["chi2"]["p"] < 0.05)
                self.assertNotIn("cramers_v", g["chi2"])

    def test_rule_counts_and_confusion_are_rounded(self):
        _, r = call("GET", "rules", tok=self.welfare)
        self.assertTrue(all(x["n"] % C.COUNT_ROUND == 0 for x in r["rules"]))
        self.assertTrue(all(0 <= x["quality"]["cosine"] <= 1 for x in r["rules"]))
        _, c = call("GET", "classification", tok=self.welfare)
        self.assertTrue(all(v % C.COUNT_ROUND == 0 for v in c["confusion"].values()))
        self.assertIn("Naive Bayes", [m["name"] for m in c["models"]])

    def test_regression_matches_least_squares(self):
        _, w = call("GET", "workings", tok=self.welfare)
        r = w["regression"]
        self.assertAlmostEqual(r["slope"], r["sxy"] / r["sxx"], places=2)
        self.assertGreaterEqual(r["model"]["rmse"], r["model"]["mae"])          # RMSE >= MAE always
        self.assertNotIn("baseline", r)
        self.assertTrue(all(p["n"] >= C.K for p in r["points"]))

    def test_describe_hides_rare_extremes(self):
        import pandas as pd
        s = pd.Series([0] + [50] * 20 + [100] * 6)
        d = I.describe(s)
        self.assertIsNone(d["min"])                    # only one student at 0
        self.assertEqual(d["max"], 100.0)               # six students share 100


if __name__ == "__main__":
    unittest.main()

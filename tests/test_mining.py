import itertools
import random
import tempfile
import unittest

import numpy as np

from backend import config as C
from backend import mining as M
from tests.helpers import NOISE, SIGNAL, frame_for


def brute_force(trans, min_count, max_len):
    items = sorted({i for t in trans for i in t})
    out = {}
    for r in range(1, max_len + 1):
        for combo in itertools.combinations(items, r):
            n = sum(1 for t in trans if set(combo) <= t)
            if n >= min_count:
                out[combo] = n
    return out


class FrequentItemsetTests(unittest.TestCase):
    def test_textbook_example_matches_brute_force(self):
        trans = [frozenset(t) for t in ("ab", "bcd", "acde", "ade", "abc", "abcd", "a", "abc", "abd", "bce")]
        want = brute_force(trans, 3, 3)
        self.assertEqual(M.apriori(trans, 3, 3), want)
        self.assertEqual(M.fpgrowth(trans, 3, 3), want)

    def test_random_data_all_three_agree(self):
        rnd = random.Random(1)
        for _ in range(5):
            trans = [frozenset(rnd.sample("abcdefgh", rnd.randint(1, 5))) for _ in range(60)]
            mc = rnd.choice([2, 4, 8])
            want = brute_force(trans, mc, 3)
            self.assertEqual(M.apriori(trans, mc, 3), want)
            self.assertEqual(M.fpgrowth(trans, mc, 3), want)


class SignalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.mkdtemp()
        cls.sig, cls.noise = frame_for(SIGNAL, tmp), frame_for(NOISE, tmp)

    def test_gower_properties(self):
        D = M.gower_matrix(self.sig.head(200))
        self.assertTrue(np.allclose(D, D.T))
        self.assertTrue(np.allclose(np.diag(D), 0))
        self.assertTrue(D.min() >= 0 and D.max() <= 1)

    def test_kmedoids_recovers_obvious_groups(self):
        pts = np.r_[np.random.default_rng(0).normal(0, .1, (30, 2)), np.random.default_rng(1).normal(5, .1, (30, 2))]
        D = np.linalg.norm(pts[:, None] - pts[None], axis=2)
        _, labels = M.kmedoids(D, 2)
        self.assertEqual(len(set(labels[:30])), 1)
        self.assertEqual(len(set(labels[30:])), 1)
        self.assertNotEqual(labels[0], labels[30])

    def test_clustering_runs_and_reports_absolute_error(self):
        D = M.gower_matrix(self.sig)
        k, labels, costs = M.cluster(self.sig, D)
        self.assertIn(k, range(3, 8))                         # the elbow is never an end point
        self.assertEqual(len(labels), 1000)
        self.assertTrue(all(v > 0 for v in costs.values()))

    def test_elbow_picks_the_bend(self):
        self.assertEqual(M.elbow({2: 100, 3: 60, 4: 50, 5: 46, 6: 44}), 3)
        self.assertEqual(M.elbow({2: 100, 3: 90, 4: 50, 5: 46, 6: 44}), 4)

    def test_classifier_finds_planted_signal_but_not_noise(self):
        sig = max(m["accuracy"] for m in M.classify(self.sig)["models"])
        noise = max(m["accuracy"] for m in M.classify(self.noise)["models"])
        p = float(self.noise["risk_flag"].mean())
        self.assertGreater(sig, 0.66, "should recover the planted relationships")
        self.assertLess(noise, max(p, 1 - p) + 0.03, "uniform noise must NOT beat always guessing the larger class (that would mean leakage)")

    def test_planted_drivers_outrank_planted_non_drivers(self):
        imp = {r["feature"]: r["importance"] for r in M.classify(self.sig)["importance"]}
        strong = ["Anxious without phone", "Failed to cut down", "Checks phone in class", "Phone after midnight",
                  "Social media", "Notification disruption", "Support", "Workload manageable", "Backlogs"]
        weak = ["Knows services", "Part-time job", "Study hours"]
        self.assertGreater(np.mean([imp[f] for f in strong]), np.mean([imp[f] for f in weak]))

    def test_importance_is_information_gain(self):
        imp = M.classify(self.sig)["importance"]
        self.assertEqual(len(imp), 20)
        self.assertTrue(all(0 <= r["importance"] <= 1 for r in imp))
        g = {r["question"]: r["gain"] for r in __import__("backend.insight", fromlist=["id3_root"]).id3_root(self.sig)["rows"]}
        top = imp[0]
        self.assertAlmostEqual(top["importance"], g[top["feature"]], delta=0.002)

    def test_cluster_all_matches_cluster_and_profile_shape(self):
        D = M.gower_matrix(self.sig)
        fits, costs = M.cluster_all(D)
        k, labels, sc = M.cluster(self.sig, D)
        self.assertEqual(k, M.elbow(costs))
        prof = M.cluster_profile(self.sig, fits[k])
        self.assertEqual(len(prof), k)
        self.assertTrue(all(len(v) == 20 for v in prof.values()))
        for f in range(20):                                   # size-weighted cluster z-scores average to ~0
            w = np.bincount(fits[k]) / len(fits[k])
            self.assertAlmostEqual(sum(w[j] * prof[j][f]["z"] for j in prof), 0, delta=0.05)

    def test_rules_carry_a_domain(self):
        res, _ = M.risk_rules(M.transactions(self.sig), "fpgrowth")
        self.assertTrue(all(r["domain"] in ("Academic", "Life", "Digital", "Mixed") for r in res["rules"]))
        for r in res["rules"]:
            doms = {M.NAME_DOMAIN[a.split(" = ")[0]] for a in r["antecedent"]}
            self.assertEqual(r["domain"], doms.pop() if len(doms) == 1 else "Mixed")

    def test_wellbeing_items_never_used_as_predictors(self):
        self.assertTrue(all(f.startswith("q") and 5 <= int(f[1:]) <= 24 for f in M.FEATURES))
        self.assertNotIn("who5_index", M.FEATURES)

    def test_rules_respect_k_thresholds_and_math(self):
        T = M.transactions(self.sig)
        res, _ = M.risk_rules(T, "fpgrowth")
        self.assertGreater(len(res["rules"]), 0)
        base = sum("RISK = elevated" in t for t in T) / len(T)
        for r in res["rules"]:
            self.assertGreaterEqual(r["n"], C.K)
            self.assertGreaterEqual(r["lift"], 1.2)
            self.assertFalse(any(a.startswith("RISK") for a in r["antecedent"]))
        r = res["rules"][0]                       # recompute the top rule from scratch
        ante = [t for t in T if set(r["antecedent"]) <= t]
        hit = [t for t in ante if "RISK = elevated" in t]
        self.assertEqual(len(hit), r["n"])
        self.assertAlmostEqual(len(hit) / len(ante), r["confidence"], places=3)
        self.assertAlmostEqual(len(hit) / len(ante) / base, r["lift"], delta=0.01)

    def test_min_count_never_below_k(self):
        T = M.transactions(self.sig)
        res, _ = M.risk_rules(T, "apriori", min_support=0.001)
        self.assertGreaterEqual(res["min_count"], C.K)
        self.assertTrue(all(r["n"] >= C.K for r in res["rules"]))


if __name__ == "__main__":
    unittest.main()

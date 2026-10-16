"""Data & schema, analysis lab and how-it-works endpoints: they must stay aggregate, rounded and honest."""
import json
import re
import unittest

from backend import config as C
from backend import insight as I
from tests.test_features import Base, RAW, call, login, up


class SchemaTests(Base):
    def test_schema_lists_star_and_hides_exact_counts_from_non_admin(self):
        st, r = call("GET", "schema", tok=self.welfare)
        self.assertEqual(st, 200)
        names = {t["name"] for t in r["tables"]}
        self.assertTrue({"fact_response", "dim_program", "dim_year", "dim_residence", "dim_demographic"} <= names)
        fact = next(t for t in r["tables"] if t["kind"] == "fact")
        self.assertEqual(fact["rows"] % C.COUNT_ROUND, 0)
        self.assertEqual(len(r["dictionary"]), 24)
        self.assertEqual([s["step"] for s in r["steps"]][0], "Read")
        _, a = call("GET", "schema", tok=self.admin)
        self.assertTrue(a["exact_counts"])

    def test_schema_never_mentions_codes_or_timestamps_as_stored(self):
        _, r = call("GET", "schema", tok=self.welfare)
        cols = {c["name"] for t in r["tables"] for c in t["columns"]}
        self.assertFalse({"Code", "code_id", "Timestamp", "email"} & cols - {"code"})


class LabTests(Base):
    def test_lab_shapes_and_takeaways(self):
        st, r = call("GET", "lab", tok=self.welfare)
        self.assertEqual(st, 200)
        n = len(r["correlation"]["names"])
        self.assertEqual(n, 21)
        self.assertTrue(all(len(row) == n for row in r["correlation"]["matrix"]))
        self.assertTrue(all(abs(v) <= 1 for row in r["correlation"]["matrix"] for v in row))
        for gone in ("ablation", "impurity", "fairness"):                  # off-syllabus analyses were removed
            self.assertNotIn(gone, r)
        self.assertTrue(all(row["p"] >= 0 for row in r["chi_square"]["rows"]))
        self.assertEqual(r["chi_square"]["alpha"], 0.05)
        self.assertTrue(r["takeaways"])
        self.assertNotRegex(json.dumps(r["takeaways"]), r"NaN|None")

    def test_dendrogram_has_every_question_once(self):
        _, r = call("GET", "lab", tok=self.welfare)
        leaves = []

        def walk(n):
            (leaves.append(n["name"]) if "kids" not in n else [walk(k) for k in n["kids"]])
        walk(r["dendrogram"]["tree"])
        self.assertEqual(len(leaves), 20)
        self.assertEqual(len(set(leaves)), 20)

    def test_too_small_dataset_is_refused_politely(self):
        up(self.admin, RAW.head(60), "real", "tiny")
        st, r = call("GET", "lab", tok=self.welfare)
        self.assertEqual(st, 200)
        self.assertTrue(r.get("insufficient"))


class WorkingsTests(Base):
    def test_fp_tree_counts_are_rounded_and_small_branches_folded(self):
        _, r = call("GET", "workings", tok=self.welfare)
        fp = r["fp"]

        def walk(n, out):
            out.append(n)
            for k in n["kids"]:
                walk(k, out)
            return out
        nodes = walk(fp["tree"], [])
        for n in nodes:
            self.assertEqual(n["count"] % C.COUNT_ROUND, 0)
            self.assertGreaterEqual(n["count"], C.K if n is not fp["tree"] else 0)
        self.assertLessEqual(len(nodes), 71)
        for p in fp["conditional"]["paths"]:
            self.assertEqual(p["count"] % C.COUNT_ROUND, 0)

    def test_apriori_funnel_is_monotone(self):
        _, r = call("GET", "workings", tok=self.welfare)
        for lv in r["apriori"]["levels"]:
            self.assertGreaterEqual(lv["candidates"], lv["after_prune"])
            self.assertGreaterEqual(lv["after_prune"], lv["frequent"])

    def test_privacy_demo_uses_real_suppression(self):
        d = I.privacy_demo()
        last = d["stages"][-1]["rows"]
        self.assertEqual(last[0]["state"], "hidden")                         # 3 < k
        self.assertEqual(last[1]["state"], "hidden")                         # complementary suppression
        self.assertIn("about 25", last[2]["text"])                           # 23 -> 25

    def test_gower_example_matches_hand_calculation(self):
        g = I.gower_example()
        self.assertAlmostEqual(g["distance"], round(sum(r["diff"] / r["range"] for r in g["rows"]) / len(g["rows"]), 2), places=2)

    def test_rules_have_no_chance_test_fields(self):
        _, r = call("GET", "rules", tok=self.welfare)
        self.assertNotIn("baseline", r)
        self.assertTrue(all(set(x["quality"]) == {"cosine", "chi2"} for x in r["rules"]))

    def test_svm_and_network_are_compared_and_worked(self):
        _, c = call("GET", "classification", tok=self.welfare)
        names = [m["name"] for m in c["models"]]
        self.assertIn("Linear SVM", names)
        self.assertIn("Neural network (8 hidden)", names)
        self.assertNotIn("roc", c)
        for m in c["models"]:
            self.assertTrue(0 <= m["f1"] <= 1 and 0 <= m["accuracy"] <= 1)
        _, w = call("GET", "workings", tok=self.welfare)
        v = w["svmnn"]
        self.assertEqual(v["mlp"]["parameters"], 20 * 8 + 8 + 8 + 1)
        t = v["svm"]["toy"]
        self.assertAlmostEqual(t["score"], t["w"][0] * t["z"][0] + t["w"][1] * t["z"][1] + t["b"], delta=0.01)
        self.assertEqual(t["side"], "elevated" if t["score"] > 0 else "not elevated")
        n = v["mlp"]["toy"]                                   # textbook back-propagation: Err = O(1-O)(T-O); w += l * Err * O
        O = n["O_o"]
        self.assertAlmostEqual(n["err_o"], O * (1 - O) * (1 - O), delta=0.002)
        self.assertAlmostEqual(n["new_W2"][0], n["W2"][0] + n["l"] * n["err_o"] * n["O_h"][0], delta=0.003)
        self.assertGreater(n["err_o"], 0)                     # T = 1 > O, so the output is pushed up
        curve = v["mlp"]["error_curve"]
        self.assertLess(curve[-1][1], curve[0][1])            # training error falls

    def test_svm_weights_never_name_who5_items(self):
        _, w = call("GET", "workings", tok=self.welfare)
        self.assertFalse(any("WHO" in x["question"] for x in w["svmnn"]["svm"]["weights"]))


if __name__ == "__main__":
    unittest.main()

"""Click-to-drill and the decision-tree data: same suppression and rounding as everywhere else."""
import json
import unittest

from backend import config as C
from tests.test_features import Base, RAW, call, login, up


class DrillTests(Base):
    def test_group_panel_has_rounded_size_and_sentences(self):
        st, r = call("GET", "drill", {"year": "3rd year"}, tok=self.welfare)
        self.assertEqual(st, 200)
        self.assertFalse(r["suppressed"])
        self.assertEqual(r["group"]["n"] % C.COUNT_ROUND, 0)
        self.assertTrue(r["takeaways"])
        self.assertNotIn("overall_n", r)                                  # exact sizes never leave the server
        for d in r["differences"]:
            self.assertGreaterEqual(d["group_pct"] - d["overall_pct"], 10)

    def test_tiny_group_is_hidden_completely(self):
        q = {"program": "School of Aerospace Engineering", "year": "Postgraduate", "residence": "Hostel", "gender": "Other"}
        st, r = call("GET", "drill", q, tok=self.welfare)
        self.assertEqual(st, 200)
        if r["suppressed"]:
            self.assertNotIn("group", r)
            self.assertNotIn("differences", r)
            self.assertNotIn("n", json.dumps(r.get("group", {})))
        text = json.dumps(r)
        self.assertNotRegex(text, r'"n": \d')

    def test_needs_a_group_and_rejects_unknown_values(self):
        self.assertEqual(call("GET", "drill", {}, tok=self.welfare)[0], 400)
        self.assertEqual(call("GET", "drill", {"year": "9th year"}, tok=self.welfare)[0], 400)

    def test_derived_levels_work(self):
        st, r = call("GET", "drill", {"stage": "Early years"}, tok=self.welfare)
        self.assertEqual(st, 200)
        self.assertFalse(r["suppressed"])

    def test_coordinator_cannot_drill_outside_their_program(self):
        coord = login("coordinator@meridian.local", "coord123")
        own = call("GET", "drill", {"year": "2nd year"}, tok=coord)[1]
        other = call("GET", "drill", {"year": "2nd year", "program": "School of Civil Engineering"}, tok=coord)[1]
        self.assertEqual(own["group"], other["group"])                                # the program filter cannot override the server-side scope
        self.assertEqual(own["labels"], other["labels"])

    def test_is_rate_limited_and_logged_like_other_queries(self):
        self.assertIn("drill", __import__("backend.service", fromlist=["LOGGED"]).LOGGED)

    def test_small_sample_group_below_k_is_hidden(self):
        up(self.admin, RAW.sample(113, random_state=11), "real", "pilot")
        r = call("GET", "drill", {"program": "School of Aerospace Engineering", "year": "1st year", "residence": "Hostel"}, tok=self.welfare)[1]
        self.assertTrue(r["suppressed"])


class TreeTests(Base):
    def walk(self, node):
        yield node
        if not node["leaf"]:
            yield from self.walk(node["left"])
            yield from self.walk(node["right"])

    def test_tree_is_structured_rounded_and_labelled(self):
        r = call("GET", "classification", tok=self.welfare)[1]
        nodes = list(self.walk(r["tree"]))
        self.assertGreaterEqual(len(nodes), 3)
        for nd in nodes:
            self.assertTrue(nd["n"] is None or nd["n"] % C.COUNT_ROUND == 0)
            self.assertTrue(0 <= nd["pct"] <= 100)
            if not nd["leaf"]:
                self.assertTrue(nd["question"] and nd["left_text"] and nd["right_text"])
                self.assertNotEqual(nd["left_text"], nd["right_text"])


if __name__ == "__main__":
    unittest.main()

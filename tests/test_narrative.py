"""The written overview: deterministic, honest, never reveals a hidden group, runs on Python 3.8+."""
import ast
import unittest
from pathlib import Path

from backend import narrative as N
from tests.test_features import Base, SIGNAL, RAW, call, up


def cell(label, n, pct, key="year", suppressed=False):
    if suppressed:
        return {"labels": {key: label}, "suppressed": True}
    return {"labels": {key: label}, "suppressed": False, "n": n, "elevated_pct": pct}


class NarrativeUnit(unittest.TestCase):
    def test_source_is_valid_on_old_python(self):                         # f-strings with backslashes break before 3.12
        src = Path(N.__file__).read_text()
        ast.parse(src, feature_version=(3, 8))
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.JoinedStr):
                for part in node.values:
                    if isinstance(part, ast.FormattedValue):
                        seg = ast.get_source_segment(src, part.value) or ""
                        self.assertNotIn("\\", seg)

    def _overview(self, years, programs=()):
        return {"suppressed": False, "k": 5, "grain": {"finest": True, "finest_coverage_pct": 100},
                "kpis": {"responses": 200, "responses_exact": True, "elevated_pct": 40, "avg_who5": 55, "avg_digital_strain": 12, "coverage_pct": 100},
                "by_year": years, "by_program": list(programs)}

    def test_hidden_group_is_never_named(self):
        d = self._overview([cell("1st year", 80, 60), cell("2nd year", 70, 20), cell("SECRET GROUP", 0, 0, suppressed=True)])
        text = " ".join(N.overview(d))
        self.assertNotIn("SECRET", text)
        self.assertIn("1st year", text)

    def test_small_groups_are_not_compared(self):
        d = self._overview([cell("1st year", 5, 100), cell("2nd year", 5, 0)])             # n below the comparison floor
        self.assertNotIn("highest", " ".join(N.overview(d)))

    def test_gap_inside_noise_is_called_chance(self):
        d = self._overview([cell("1st year", 30, 45), cell("2nd year", 30, 38)])
        text = " ".join(N.overview(d))
        self.assertIn("chance", text)
        self.assertNotIn("highest for", text)

    def test_real_gap_is_reported(self):
        d = self._overview([cell("1st year", 200, 60), cell("2nd year", 200, 30)])
        self.assertIn("highest for 1st year (60%) and lowest for 2nd year (30%)", " ".join(N.overview(d)))

    def test_no_causal_wording(self):
        d = self._overview([cell("1st year", 200, 60), cell("2nd year", 200, 30)])
        for sentence in N.overview(d):
            for bad in ("causes", "because of", "leads to", "diagnos"):
                self.assertNotIn(bad, sentence.replace("not a diagnosis", ""))

    def test_rules_with_nothing_found_say_so(self):
        out = N.rules({"total_rules": 0, "rules": []})
        self.assertIn("No combination", out[0])
        self.assertIn("treat this as a result", " ".join(out))

    def test_classification_names_the_best_f1_model(self):
        d = {"active": "Naive Bayes", "quality": "weak", "models": [{"name": "Naive Bayes", "f1": 0.41, "accuracy": 0.6}],
             "confusion": {"tn": 40, "fp": 20, "fn": 20, "tp": 20}}
        out = " ".join(N.classification(d))
        self.assertIn("weak signal", out)
        self.assertIn("Naive Bayes (F1 0.41", out)
        self.assertIn("(precision)", out)


class NarrativeOnData(Base):
    def test_every_mining_page_has_takeaways(self):
        for path in ("overview", "factors", "clusters", "classification", "rules"):
            st, r = call("GET", path, tok=self.welfare)
            self.assertEqual(st, 200, path)
            self.assertTrue(r["takeaways"] and all(isinstance(t, str) and t for t in r["takeaways"]), path)
        st, r = call("GET", "lab", tok=self.welfare)
        self.assertTrue(r["takeaways"])

    def test_small_real_sample_does_not_overclaim(self):
        up(self.admin, RAW.sample(113, random_state=11), "real", "pilot")
        r = call("GET", "factors", tok=self.welfare)[1]
        self.assertTrue(r["takeaways"])
        self.assertTrue(any("links, not causes" in t for t in r["takeaways"]))
        o = call("GET", "overview", tok=self.welfare)[1]
        self.assertTrue(any("small" in t for t in o["takeaways"]))


if __name__ == "__main__":
    unittest.main()

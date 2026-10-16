import unittest

from backend import privacy as P
from tests.helpers import SIGNAL, frame_for
import tempfile


def cell(n, e, label="x"):
    return {"labels": {"g": label}, "n": n, "elevated_n": e, "who5_sum": 50.0 * n, "strain_sum": 12.0 * n}


class SuppressionTests(unittest.TestCase):
    def test_configured_k_is_at_least_5(self):
        from backend import config as C
        self.assertGreaterEqual(C.K, 5)          # hard-coded floor: other tests read K from config, this one cannot be fooled

    def test_k_boundary(self):
        big = cell(100, 40, "big")
        self.assertTrue(P.suppress_cells([cell(4, 2)], k=5, homogeneity=False)[0]["suppressed"])        # n = 4 hidden
        self.assertFalse(P.suppress_cells([cell(5, 2)], k=5, homogeneity=False)[0]["suppressed"])       # n = 5 shown (exactly k)
        out = P.suppress_cells([big, cell(5, 2, "five")], k=5, homogeneity=False)
        self.assertFalse(out[1]["suppressed"])                                                           # n = 5 beside a big cell
        out = P.suppress_cells([big, cell(4, 2, "four"), cell(90, 30, "b2")], k=5, homogeneity=False)
        self.assertTrue(out[1]["suppressed"])

    def test_hidden_cell_leaks_nothing_numeric(self):
        out = P.suppress_cells([cell(3, 1), cell(50, 20)], k=5)[0]
        self.assertEqual(set(out), {"labels", "suppressed", "message"})
        self.assertNotIn("3", out["message"])

    def test_homogeneous_small_group_hidden(self):
        out = P.suppress_cells([cell(6, 6, "a"), cell(6, 0, "b"), cell(60, 60, "c"), cell(80, 40, "d"), cell(90, 30, "e")], k=5)
        self.assertTrue(out[0]["suppressed"] and out[1]["suppressed"])   # everyone elevated / nobody elevated
        self.assertTrue(out[2]["suppressed"])                            # uniform at ANY size reveals each member (2-diversity)
        self.assertFalse(out[3]["suppressed"] or out[4]["suppressed"])

    def test_two_way_table_complementary_per_row_and_column(self):
        # Program A row and Program B row each have one small cell; across the whole table that is 2 hidden cells,
        # but each row total is public, so each row needs a second hidden cell (and then the columns are checked too).
        def c2(p, y, n, e):
            return {"labels": {"program": p, "year": y}, "n": n, "elevated_n": e, "who5_sum": 50 * n, "strain_sum": 10 * n}
        cells = [c2("A", "1", 3, 1), c2("A", "2", 40, 10), c2("A", "3", 50, 20),
                 c2("B", "1", 30, 10), c2("B", "2", 45, 15), c2("B", "3", 2, 1),
                 c2("C", "1", 35, 12), c2("C", "2", 60, 25), c2("C", "3", 55, 20)]
        out = P.suppress_cells(cells, k=5)
        hidden = {(c["labels"]["program"], c["labels"]["year"]) for c in out if c["suppressed"]}
        for dim in ("program", "year"):
            for v in {c["labels"][dim] for c in cells}:
                line = [c for c in out if c["labels"][dim] == v]
                self.assertNotEqual(sum(c["suppressed"] for c in line), 1, (dim, v, sorted(hidden)))
        self.assertIn(("A", "1"), hidden)
        self.assertIn(("B", "3"), hidden)

    def test_complementary_suppression_blocks_subtraction(self):
        out = P.suppress_cells([cell(40, 10, "a"), cell(30, 9, "b"), cell(3, 1, "c")], k=5)
        self.assertEqual(sum(o["suppressed"] for o in out), 2)           # the 3 AND the smallest other (30)
        self.assertFalse(out[0]["suppressed"])

    def test_no_extra_hiding_when_two_already_hidden(self):
        out = P.suppress_cells([cell(40, 10), cell(3, 1), cell(2, 1)], k=5)
        self.assertEqual(sum(o["suppressed"] for o in out), 2)

    def test_single_cell_breakdown_not_over_suppressed(self):
        self.assertFalse(P.suppress_cells([cell(30, 10)], k=5)[0]["suppressed"])

    def test_count_suppression_hides_small_bins_and_blocks_subtraction(self):
        mk = lambda *ns: [{"label": str(i), "n": n} for i, n in enumerate(ns)]
        out = P.suppress_counts(mk(50, 4, 30, 0, 12), k=5)
        hidden = [i for i, o in enumerate(out) if o["suppressed"]]
        self.assertIn(1, hidden)                                  # n = 4 hidden
        self.assertEqual(len(hidden), 2)                          # plus the smallest visible non-empty bin (12)
        self.assertEqual(hidden, [1, 4])
        self.assertTrue(all("n" not in out[i] for i in hidden))   # no count leaks
        self.assertEqual(out[3]["n"], 0)                          # an empty bin discloses nobody
        two = P.suppress_counts(mk(50, 4, 3, 20), k=5)
        self.assertEqual(sum(o["suppressed"] for o in two), 2)    # already two hidden: no extra hiding

    def test_coverage_falls_as_detail_rises(self):
        df = frame_for(SIGNAL, tempfile.mkdtemp())
        rows = {tuple(r["dimensions"]): r for r in P.coverage(df)}
        one = rows[("program",)]["respondents_reportable_pct"]
        four = rows[("program", "year", "residence", "gender")]["respondents_reportable_pct"]
        self.assertEqual(one, 100.0)
        self.assertLess(four, 15.0)


if __name__ == "__main__":
    unittest.main()

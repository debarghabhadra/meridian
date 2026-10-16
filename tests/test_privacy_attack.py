"""Regression test for audit finding W1: differencing a few queries used to recover hidden cells EXACTLY.
This replays that attack against the live API. Rounding must make the recovered numbers carry real error."""
import unittest

import numpy as np

from backend import auth, service as S
from backend import config as C


def call(path, q=None, tok=None):
    return S.handle("GET", path, q, None, f"Bearer {tok}")[1]


class DifferencingAttackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        S.init()
        auth._FAILS.clear()
        cls.tok = S.handle("POST", "auth/login", None, {"email": "welfare@meridian.local", "password": "welfare123"}, None)[1]["token"]

    def attack(self):
        """5 queries: program x year totals, then the same grid filtered to each gender. Recover the one hidden gender part."""
        cells = lambda q: {(c["labels"]["program"], c["labels"]["year"]): c for c in call("cohorts", {"by": "program,year", **q}, self.tok)["cells"]}
        total = cells({})
        parts = {g: cells({"gender": g}) for g in S._options()["gender"]}
        truth = S._frame().groupby(["program", "year", "gender"]).agg(n=("risk_flag", "size"))["n"]
        results = []
        for key, T in total.items():
            if T["suppressed"]:
                continue
            hidden = [g for g, d in parts.items() if key in d and d[key]["suppressed"]]
            if len(hidden) != 1:
                continue
            shown = sum(d[key]["n"] for g, d in parts.items() if key in d and not d[key]["suppressed"])
            results.append((T["n"] - shown, int(truth.loc[(key[0], key[1], hidden[0])])))
        return results

    def test_hidden_cells_are_not_recovered_exactly(self):
        res = self.attack()
        self.assertGreaterEqual(len(res), 5, "the attack must have enough targets for the test to mean anything")
        exact = sum(1 for rec, true in res if rec == true)
        err = np.mean([abs(rec - true) for rec, true in res])
        self.assertLess(exact / len(res), 0.5, f"{exact}/{len(res)} hidden cells still recovered exactly")
        self.assertGreater(err, 1.0, "recovered sizes should be off by more than a person on average")

    def test_every_displayed_size_is_a_multiple_of_the_rounding_base(self):
        for q in ({"by": "program,year"}, {"by": "year,residence"}, {"by": "sleep"}):
            for c in call("cohorts", q, self.tok)["cells"]:
                if not c["suppressed"]:
                    self.assertEqual(c["n"] % C.COUNT_ROUND, 0)
                    self.assertIsInstance(c["elevated_pct"], int)
        for b in call("overview", None, self.tok)["histogram"]:
            if not b["suppressed"]:
                self.assertEqual(b["n"] % C.COUNT_ROUND, 0)

    def test_exact_counts_never_appear_in_cell_payloads(self):
        for c in call("cohorts", {"by": "program"}, self.tok)["cells"]:
            self.assertFalse({"elevated_n", "who5_sum", "strain_sum", "_o"} & set(c))

    def test_queries_are_logged_and_rate_limited(self):
        before = {u["email"]: u["last_hour"] for u in auth.query_summary()}.get("welfare@meridian.local", 0)
        call("cohorts", {"by": "program"}, self.tok)
        after = {u["email"]: u["last_hour"] for u in auth.query_summary()}["welfare@meridian.local"]
        self.assertEqual(after, before + 1)
        old = C.RATE_LIMIT_QUERIES
        try:
            C.RATE_LIMIT_QUERIES = 3
            auth._QUERIES.clear()
            codes = [S.handle("GET", "cohorts", {"by": "program"}, None, f"Bearer {self.tok}")[0] for _ in range(5)]
            self.assertEqual(codes, [200, 200, 200, 429, 429])
        finally:
            C.RATE_LIMIT_QUERIES = old
            auth._QUERIES.clear()


if __name__ == "__main__":
    unittest.main()

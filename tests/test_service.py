import time
import unittest

import jwt

from backend import auth, service as S
from backend import config as C


def call(method, path, q=None, body=None, tok=None):
    return S.handle(method, path, q, body, f"Bearer {tok}" if tok else None)


def login(email, pw):
    auth._FAILS.clear()
    st, r = call("POST", "auth/login", body={"email": email, "password": pw})
    assert st == 200, r
    return r["token"]


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        S.init()
        cls.welfare = login("welfare@meridian.local", "welfare123")
        cls.admin = login("admin@meridian.local", "admin123")
        cls.coord = login("coordinator@meridian.local", "coord123")
        cls.scope = call("GET", "meta", tok=cls.coord)[1]["user"]["scope"]       # resolved server-side, not carried in the token

    def tearDown(self):
        auth._FAILS.clear()

    # ---- authentication / authorisation
    def test_wrong_password_and_unknown_user_look_identical(self):
        a = call("POST", "auth/login", body={"email": "welfare@meridian.local", "password": "nope"})
        b = call("POST", "auth/login", body={"email": "ghost@x.y", "password": "nope"})
        self.assertEqual(a, b)
        self.assertEqual(a[0], 401)

    def test_login_rate_limit(self):
        for _ in range(5):
            call("POST", "auth/login", body={"email": "researcher@meridian.local", "password": "bad"})
        st, _ = call("POST", "auth/login", body={"email": "researcher@meridian.local", "password": "research123"})
        self.assertEqual(st, 429)

    def test_requires_token(self):
        self.assertEqual(call("GET", "overview")[0], 401)
        self.assertEqual(call("GET", "overview", tok="garbage")[0], 401)
        self.assertEqual(call("GET", "overview", tok=self.welfare[:-3] + "abc")[0], 401)   # tampered signature

    def test_expired_token_rejected(self):
        old = jwt.encode({"email": "a@b.c", "role": "admin", "exp": time.time() - 10}, C.JWT_SECRET, algorithm="HS256")
        self.assertEqual(call("GET", "overview", tok=old)[0], 401)

    def test_token_signed_with_other_secret_rejected(self):
        forged = jwt.encode({"email": "a@b.c", "role": "admin", "exp": time.time() + 99}, "other-secret", algorithm="HS256")
        self.assertEqual(call("GET", "admin/audit", tok=forged)[0], 401)

    def test_admin_only_routes(self):
        self.assertEqual(call("POST", "admin/reload", tok=self.welfare)[0], 403)
        self.assertEqual(call("GET", "admin/audit", tok=self.coord)[0], 403)
        self.assertEqual(call("GET", "admin/audit", tok=self.admin)[0], 200)

    # ---- row-level scope
    def test_coordinator_is_forced_to_own_program_server_side(self):
        other = next(p for p in S._options()["program"] if p != self.scope)
        st, r = call("GET", "overview", {"program": other}, tok=self.coord)
        self.assertEqual(st, 200)
        self.assertEqual([c["labels"]["program"] for c in r["by_program"]], [self.scope])
        _, mine = call("GET", "overview", {"program": self.scope}, tok=self.coord)
        self.assertEqual(r["kpis"], mine["kpis"])
        _, allp = call("GET", "overview", tok=self.welfare)
        self.assertLess(r["kpis"]["responses"], allp["kpis"]["responses"])

    def test_coordinator_meta_hides_other_programs(self):
        self.assertEqual(call("GET", "meta", tok=self.coord)[1]["options"]["program"], [self.scope])

    # ---- privacy through the API
    def test_small_combined_group_is_suppressed_even_if_each_filter_alone_is_large(self):
        df = S._frame()
        keys = ["program", "year", "residence", "gender"]
        sizes = df.groupby(keys).size()
        combo = sizes[sizes < C.K].index[0]
        for key, val in zip(keys, combo):                       # each filter alone is comfortably large
            self.assertGreaterEqual((df[key] == val).sum(), 30)
        st, r = call("GET", "overview", dict(zip(keys, combo)), tok=self.welfare)
        self.assertEqual((st, r["suppressed"]), (200, True))
        self.assertNotIn("kpis", r)

    def test_every_shown_cell_is_k_anonymous_and_hidden_cells_have_no_numbers(self):
        for by in ("program,year", "year,residence,gender", "residence,gender", "sleep,phone_after_midnight,gender"):
            for prog in ("", S._options()["program"][0]):
                st, r = call("GET", "cohorts", {"by": by, "program": prog}, tok=self.welfare)
                self.assertEqual(st, 200)
                for c in r["cells"]:
                    if c["suppressed"]:
                        self.assertEqual(set(c), {"labels", "suppressed", "message"})
                    else:
                        self.assertGreaterEqual(c["n"], C.K)
                        self.assertTrue(0 < c["n"])
                # never exactly one hidden cell next to a public total (subtraction attack)
                self.assertTrue(r["hidden_cells"] != 1 or len(r["cells"]) == 1, (by, prog))

    def test_histogram_is_privacy_safe_and_consistent(self):
        for prog, year in (("", ""), (S._options()["program"][0], ""), (S._options()["program"][0], "Postgraduate")):
            st, r = call("GET", "overview", {"program": prog, "year": year}, tok=self.welfare)
            if r["suppressed"]:
                continue
            h = r["histogram"]
            self.assertEqual(len(h), 10)
            self.assertEqual(h[5]["lo"], 50)
            self.assertTrue(all(b["elevated"] == (b["lo"] < 50) for b in h))
            for b in h:
                self.assertTrue(b["suppressed"] or b["n"] == 0 or b["n"] >= C.K)
                if b["suppressed"]:
                    self.assertNotIn("n", b)
            hidden = sum(b["suppressed"] for b in h)
            self.assertNotEqual(hidden, 1)                               # no subtraction from the public total
            if hidden == 0:                                              # bins are rounded to 5: the sum matches within rounding error
                self.assertLessEqual(abs(sum(b["n"] for b in h) - r["kpis"]["responses"]), 2.5 * len(h))

    def test_factors_endpoint_is_privacy_safe(self):
        for q in ({}, {"program": S._options()["program"][0]}, {"program": S._options()["program"][0], "year": "Postgraduate"}):
            st, r = call("GET", "factors", q, tok=self.welfare)
            self.assertEqual(st, 200)
            if r["suppressed"]:
                continue
            self.assertEqual(len(r["features"]), 20)
            self.assertEqual({f["domain"] for f in r["features"]}, {"Academic", "Life", "Digital"})
            for f in r["features"]:
                hidden = [c for c in f["cells"] if c["suppressed"]]
                self.assertTrue(len(hidden) != 1 or len(f["cells"]) == 1, f["key"])
                for c in f["cells"]:
                    if c["suppressed"]:
                        self.assertEqual(set(c), {"labels", "suppressed", "message"})
                    else:
                        self.assertGreaterEqual(c["n"], C.K)

    def test_factors_scoped_for_coordinator(self):
        _, r = call("GET", "factors", {"program": "School of Civil Engineering"}, tok=self.coord)
        _, mine = call("GET", "factors", tok=self.coord)
        self.assertEqual(r["n"], mine["n"])
        self.assertLess(r["n"], 200)

    def test_cohort_axes_cover_all_labels_in_order(self):
        _, r = call("GET", "cohorts", {"by": "program,year"}, tok=self.welfare)
        self.assertEqual(r["axes"]["year"], ["1st year", "2nd year", "3rd year", "4th year", "Postgraduate"])
        self.assertEqual(r["axes"]["program"], S._options()["program"])
        for c in r["cells"]:
            self.assertIn(c["labels"]["year"], r["axes"]["year"])
        _, b = call("GET", "cohorts", {"by": "sleep"}, tok=self.welfare)
        self.assertEqual(b["axes"]["sleep"][0], "Less than 5 hours")

    def test_cluster_profiles_exposed(self):
        _, cl = call("GET", "clusters", tok=self.welfare)
        for c in cl["clusters"]:
            if c["suppressed"]:
                self.assertNotIn("profile", c)                           # hidden clusters leak no profile
            else:
                self.assertEqual(len(c["profile"]), 20)
        _, again = call("GET", "clusters", {"k": str(cl["k"])}, tok=self.welfare)
        self.assertEqual(again["k_costs"], cl["k_costs"])
        _, other = call("GET", "clusters", {"k": "5" if cl["k"] != 5 else "4"}, tok=self.welfare)
        self.assertNotEqual(other["k"], cl["k"])
        _, cf = call("GET", "classification", tok=self.welfare)
        self.assertEqual(len(cf["models"]), 5)

    def test_cohort_totals_are_consistent(self):
        _, r = call("GET", "cohorts", {"by": "program"}, tok=self.welfare)
        shown = [c for c in r["cells"] if not c["suppressed"]]
        self.assertLessEqual(abs(sum(c["n"] for c in shown) - r["total_n"]), 2.5 * (len(shown) + 1))   # rounding error only
        self.assertTrue(all(c["n"] % C.COUNT_ROUND == 0 for c in shown) and r["total_n"] % C.COUNT_ROUND == 0)

    def test_mining_outputs_respect_k(self):
        _, cl = call("GET", "clusters", tok=self.welfare)
        self.assertTrue(all(c["suppressed"] or c["n"] >= C.K for c in cl["clusters"]))
        _, ru = call("GET", "rules", tok=self.welfare)
        self.assertTrue(all(r["n"] >= C.K for r in ru["rules"]))
        self.assertTrue(ru["compare"]["identical_itemsets"])
        _, cf = call("GET", "classification", tok=self.welfare)
        self.assertIn("does not diagnose", cf["limitations"])

    # ---- input validation / robustness
    def test_bad_input_is_rejected_not_executed(self):
        t = self.welfare
        cases = [("overview", {"program": "x' OR 1=1 --"}), ("cohorts", {"by": "program;DROP TABLE fact_response"}),
                 ("cohorts", {"by": "program,year,residence,gender"}), ("cohorts", {"by": "program,program"}),
                 ("clusters", {"k": "99"}), ("clusters", {"k": "abc"}), ("rules", {"min_support": "abc"}),
                 ("rules", {"min_support": "5"}), ("rules", {"algorithm": "magic"})]
        for path, q in cases:
            self.assertEqual(call("GET", path, q, tok=t)[0], 400, (path, q))
        self.assertEqual(call("POST", "auth/login", body=["not", "a", "dict"])[0], 400)
        self.assertEqual(call("POST", "auth/login", body={"email": 1, "password": 2})[0], 400)
        self.assertEqual(call("GET", "nope", tok=t)[0], 404)
        self.assertEqual(call("POST", "overview", tok=t)[0], 405)
        _, r = call("GET", "overview", tok=t)           # data still intact after the attempts above
        self.assertEqual(r["kpis"]["responses"], 1000)

    def test_server_errors_do_not_leak_internals(self):
        S.ROUTES[("GET", "boom")] = (lambda u, q, b: {"x": 1 / 0}, None, True)
        try:
            st, r = call("GET", "boom")
        finally:
            del S.ROUTES[("GET", "boom")]
        self.assertEqual(st, 500)
        self.assertNotIn("division", str(r))

    # ---- admin reload keeps working
    def test_reload_preserves_users_and_data(self):
        st, r = call("POST", "admin/reload", tok=self.admin)
        self.assertEqual(st, 200)
        self.assertEqual(r["report"]["rows_ok"], 1000)
        self.assertEqual(call("GET", "overview", tok=self.welfare)[1]["kpis"]["responses"], 1000)
        login("welfare@meridian.local", "welfare123")

    def test_audit_log_records_events(self):
        events = call("GET", "admin/audit", tok=self.admin)[1]["events"]
        self.assertTrue(any(e["action"] == "login" for e in events))
        self.assertTrue(any(e["action"] == "forbidden" for e in events))


if __name__ == "__main__":
    unittest.main()

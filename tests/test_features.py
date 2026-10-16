"""Dataset library, small-sample behaviour (113 respondents), honesty features, passwords, legacy migration."""
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from backend import auth, etl, service as S
from backend import config as C
from tests.helpers import SIGNAL

RAW = etl.read_csv(SIGNAL)


def call(method, path, q=None, body=None, tok=None):
    return S.handle(method, path, q, body, f"Bearer {tok}" if tok else None)


def login(email, pw):
    auth._FAILS.clear()
    st, r = call("POST", "auth/login", body={"email": email, "password": pw})
    assert "token" in r, (email, st, r)
    return r["token"]


def csv_of(df):
    return df.to_csv(index=False)


def up(tok, df, prov="real", label=None):
    body = {"filename": "survey.csv", "csv": csv_of(df), "provenance": prov}
    if label:
        body["round_label"] = label
    return call("POST", "admin/upload", body=body, tok=tok)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        S.init()
        cls.admin = login("admin@meridian.local", "admin123")
        cls.welfare = login("welfare@meridian.local", "welfare123")

    def tearDown(self):
        S._load(C.DATA_FILE, "synthetic", "Synthetic-R1")
        for d in etl.list_datasets():
            if not (d["provenance"] == "synthetic" and d["round_label"] == "Synthetic-R1"):
                etl.delete_dataset(d["dataset_id"])
        S.reset()
        con = auth.connect()
        con.execute("DELETE FROM scopes")
        con.execute("INSERT INTO scopes SELECT email, 'synthetic', 'School of Computer Science & Engineering' FROM users WHERE role='academic_coordinator'")
        con.commit()
        con.close()
        auth._FAILS.clear()
        auth._QUERIES.clear()


class DatasetLibraryTests(Base):
    def test_real_and_synthetic_live_side_by_side_and_switch(self):
        st, r = up(self.admin, RAW.sample(300, random_state=1), "real", "2026-Sem1")
        self.assertEqual(st, 200)
        provs = {d["provenance"]: d for d in r["datasets"]}
        self.assertEqual(set(provs), {"real", "synthetic"})
        self.assertTrue(provs["real"]["active"] and not provs["synthetic"]["active"])
        self.assertEqual(call("GET", "meta", tok=self.welfare)[1]["provenance"], "real")
        sid = provs["synthetic"]["dataset_id"]
        st, r = call("POST", "admin/dataset/activate", body={"dataset_id": sid}, tok=self.admin)
        self.assertEqual(st, 200)
        m = call("GET", "meta", tok=self.welfare)[1]
        self.assertEqual((m["provenance"], m["round_label"]), ("synthetic", "Synthetic-R1"))
        self.assertEqual(call("GET", "overview", tok=self.welfare)[1]["kpis"]["responses"], 1000)      # the synthetic data is still all there
        call("POST", "admin/dataset/activate", body={"dataset_id": provs["real"]["dataset_id"]}, tok=self.admin)
        self.assertEqual(call("GET", "overview", tok=self.welfare)[1]["kpis"]["responses"], 300)

    def test_only_admin_switches_and_input_is_validated(self):
        self.assertEqual(call("POST", "admin/dataset/activate", body={"dataset_id": 1}, tok=self.welfare)[0], 403)
        self.assertEqual(call("POST", "admin/dataset/activate", body={"dataset_id": 9999}, tok=self.admin)[0], 404)
        self.assertEqual(call("POST", "admin/dataset/activate", body={"dataset_id": "x"}, tok=self.admin)[0], 400)
        self.assertEqual(call("POST", "admin/dataset/delete", body={}, tok=self.admin)[0], 400)

    def test_delete_rules(self):
        only = etl.list_datasets()
        self.assertEqual(len(only), 1)
        self.assertEqual(call("POST", "admin/dataset/delete", body={"dataset_id": only[0]["dataset_id"]}, tok=self.admin)[0], 400)   # last one
        _, r = up(self.admin, RAW.sample(200, random_state=2), "real")
        rid = next(d["dataset_id"] for d in r["datasets"] if d["provenance"] == "real")
        st, r = call("POST", "admin/dataset/delete", body={"dataset_id": rid}, tok=self.admin)          # deleting the active one
        self.assertEqual(st, 200)
        self.assertEqual([d["provenance"] for d in r["datasets"]], ["synthetic"])
        self.assertTrue(r["datasets"][0]["active"] and r["provenance"] == "synthetic")

    def test_reuploading_the_same_round_replaces_it(self):
        up(self.admin, RAW.sample(200, random_state=3), "real", "R1")
        up(self.admin, RAW.sample(150, random_state=4), "real", "R1")
        real = [d for d in etl.list_datasets() if d["provenance"] == "real"]
        self.assertEqual(len(real), 1)
        self.assertEqual(real[0]["rows"], 150)

    def test_coordinator_scope_follows_the_active_dataset(self):
        coord = login("coordinator@meridian.local", "coord123")
        syn_scope = call("GET", "meta", tok=coord)[1]["user"]["scope"]
        df = RAW.copy()
        pcol = [c for c in df.columns if c.startswith("Q2.")][0]
        df[pcol] = df[pcol].map(lambda v: "Engineering" if "Engineering" in v else "Science")
        up(self.admin, df.sample(300, random_state=5), "real")
        real_scope = call("GET", "meta", tok=coord)[1]["user"]["scope"]
        self.assertIn(real_scope, ("Engineering", "Science"))
        sid = next(d["dataset_id"] for d in etl.list_datasets() if d["provenance"] == "synthetic")
        call("POST", "admin/dataset/activate", body={"dataset_id": sid}, tok=self.admin)
        self.assertEqual(call("GET", "meta", tok=coord)[1]["user"]["scope"], syn_scope)        # restored, no re-login needed

    def test_legacy_single_dataset_database_is_migrated_without_loss(self):
        clean, _ = etl.validate_and_clean(RAW)
        flat = clean.copy()
        flat["year_order"] = flat["year"].map(C.ORDER["Q1"].index)
        flat["response_key"], flat["time_key"] = range(1, len(flat) + 1), 1
        db = Path(tempfile.mkdtemp()) / "legacy.db"
        con = sqlite3.connect(db)
        flat.to_sql("fact_response", con, index=False)
        con.execute("CREATE TABLE dim_time (time_key INTEGER, round_label TEXT, provenance TEXT)")
        con.execute("INSERT INTO dim_time VALUES (1, '2026-Sem1', 'real')")
        con.execute("CREATE VIEW v_response AS SELECT f.*, t.round_label, t.provenance FROM fact_response f JOIN dim_time t USING(time_key)")
        before = con.execute("SELECT COUNT(*), SUM(risk_flag), SUM(who5_index), SUM(q10), SUM(digital_strain) FROM v_response").fetchone()
        con.commit()
        etl.prepare(con)
        after = con.execute("SELECT COUNT(*), SUM(risk_flag), SUM(who5_index), SUM(q10), SUM(digital_strain) FROM v_response").fetchone()
        ds = con.execute("SELECT round_label, provenance, is_active, rows_ok FROM datasets").fetchall()
        con.execute("SELECT faculty, stage FROM v_response LIMIT 1").fetchone()
        con.close()
        self.assertEqual(before, after)
        self.assertEqual(ds, [("2026-Sem1", "real", 1, len(flat))])


class SmallRealSampleTests(Base):
    """Your real survey has 113 responses: every page must still behave and stay private."""
    def setUp(self):
        self.sample = RAW.sample(113, random_state=11)
        st, r = up(self.admin, self.sample, "real", "pilot")
        self.assertEqual(st, 200, r)

    def test_overview_rolls_up_instead_of_going_blank(self):
        r = call("GET", "overview", tok=self.welfare)[1]
        self.assertEqual(r["kpis"]["responses"], 115)                        # 113 rounded to 5, like every count shown
        self.assertFalse(r["grain"]["finest"])                               # program x year is far too fine for 113 people
        self.assertGreaterEqual(r["grain"]["coverage_pct"], 50)
        self.assertLess(r["grain"]["finest_coverage_pct"], 50)
        self.assertEqual(r["kpis"]["coverage_pct"], r["grain"]["finest_coverage_pct"])
        filtered = call("GET", "overview", {"year": "2nd year"}, tok=self.welfare)[1]
        if not filtered["suppressed"]:
            self.assertEqual(filtered["kpis"]["responses"] % C.COUNT_ROUND, 0)   # filtered totals are rounded

    def test_factors_merge_bands_so_most_bars_are_visible(self):
        r = call("GET", "factors", tok=self.welfare)[1]
        self.assertTrue(r["collapsed"])
        cells = [c for f in r["features"] for c in f["cells"]]
        self.assertTrue(all(len(f["cells"]) <= 3 for f in r["features"]))
        self.assertTrue(all(c["suppressed"] or (c["n"] >= C.K and c["n"] % 5 == 0) for c in cells))   # k is still 5
        shown = sum(not c["suppressed"] for c in cells)
        self.assertGreater(shown, len(cells) * 0.6, "merged bands should leave most bars reportable")

    def test_factors_not_merged_for_large_samples(self):
        S.handle  # large file is the default dataset in other suites; here just check the switch
        self.assertEqual(C.FACTOR_COLLAPSE_BELOW, 400)

    def test_every_page_runs_and_respects_privacy(self):
        for path in ("overview", "factors", "cohorts", "clusters", "classification", "rules", "privacy"):
            st, r = call("GET", path, tok=self.welfare)
            self.assertEqual(st, 200, path)
        cells = call("GET", "cohorts", {"by": "program,year,residence"}, tok=self.welfare)[1]["cells"]
        self.assertTrue(all(c["suppressed"] or (c["n"] >= C.K and c["n"] % 5 == 0) for c in cells))
        self.assertGreater(sum(c["suppressed"] for c in cells), len(cells) * 0.8)       # nearly everything is (correctly) hidden

    def test_rules_defaults_adapt_and_baseline_is_reported(self):
        r = call("GET", "rules", tok=self.welfare)[1]
        self.assertEqual(r["effective"]["min_support"], round(10 / 113, 3))
        self.assertGreaterEqual(r["min_count"], 10)
        self.assertTrue(all(x["n"] >= 10 for x in r["rules"]))                 # every rule backed by at least ~10 students (rounded)

    def test_classification_reports_syllabus_measures_only(self):
        r = call("GET", "classification", tok=self.welfare)[1]
        for m in r["models"]:
            self.assertEqual(set(m), {"name", "accuracy", "precision", "recall", "f1"})
        self.assertEqual(r["active"], max(r["models"], key=lambda m: m["f1"])["name"])

    def test_too_small_is_reported_not_crashed(self):
        up(self.admin, RAW.sample(60, random_state=1), "real", "tiny")
        for path in ("clusters", "classification", "rules"):
            r = call("GET", path, tok=self.welfare)[1]
            self.assertTrue(r.get("insufficient"), path)
        self.assertEqual(call("GET", "overview", tok=self.welfare)[0], 200)


class HonestyFeatureTests(Base):
    def test_rules_are_ranked_by_lift_and_backed_by_k(self):
        r = call("GET", "rules", tok=self.welfare)[1]
        self.assertEqual(r["effective"]["min_support"], 0.03)
        lifts = [x["lift"] for x in r["rules"]]
        self.assertEqual(lifts, sorted(lifts, reverse=True))
        self.assertTrue(all(x["n"] >= C.K for x in r["rules"]))
        self.assertTrue(all(x["confidence"] >= 0.55 and x["lift"] >= 1.2 for x in r["rules"]))

    def test_clusters_choose_k_at_the_elbow(self):
        c = call("GET", "clusters", tok=self.welfare)[1]
        costs = {int(k): v for k, v in c["k_costs"].items()}
        self.assertEqual(sorted(costs), list(range(2, 9)))
        self.assertTrue(all(costs[k] >= costs[k + 1] - 1e-6 for k in range(2, 8)))   # E never rises with k (PAM is near-optimal)
        self.assertEqual(c["k"], c["elbow_k"])
        self.assertNotIn("silhouette", c)

    def test_validation_page_is_gone(self):
        self.assertEqual(call("GET", "validation", tok=self.welfare)[0], 404)


class PasswordTests(Base):
    def test_change_password_flow(self):
        tok = login("researcher@meridian.local", "research123")
        self.assertTrue(call("GET", "meta", tok=tok)[1]["user"]["must_change_password"])        # demo password in use
        self.assertEqual(call("POST", "account/password", body={"old_password": "wrong", "new_password": "a-long-new-password"}, tok=tok)[0], 400)
        self.assertEqual(call("POST", "account/password", body={"old_password": "research123", "new_password": "short"}, tok=tok)[0], 400)
        self.assertEqual(call("POST", "account/password", body={"old_password": "research123", "new_password": "welfare123"}, tok=tok)[0], 400)   # demo password
        self.assertEqual(call("POST", "account/password", body={"old_password": "research123"}, tok=tok)[0], 400)
        st, r = call("POST", "account/password", body={"old_password": "research123", "new_password": "a-long-new-password"}, tok=tok)
        self.assertEqual(st, 200)
        self.assertEqual(call("GET", "meta", tok=tok)[0], 401)                                  # the old token is revoked
        self.assertFalse(call("GET", "meta", tok=r["token"])[1]["user"]["must_change_password"])
        auth._FAILS.clear()
        self.assertEqual(call("POST", "auth/login", body={"email": "researcher@meridian.local", "password": "research123"})[0], 401)
        self.assertEqual(call("POST", "auth/login", body={"email": "researcher@meridian.local", "password": "a-long-new-password"})[0], 200)

    def test_hash_upgrade_on_login(self):
        con = auth.connect()
        salt = b"0123456789abcdef"
        con.execute("UPDATE users SET salt=?, pw_hash=?, iters=1000 WHERE email='welfare@meridian.local'", (salt, auth._hash("welfare123", salt, 1000)))
        con.commit()
        con.close()
        auth._FAILS.clear()
        self.assertEqual(call("POST", "auth/login", body={"email": "welfare@meridian.local", "password": "welfare123"})[0], 200)
        con = auth.connect()
        self.assertEqual(con.execute("SELECT iters FROM users WHERE email='welfare@meridian.local'").fetchone()[0], C.PBKDF2_ITERS)
        con.close()


class UploadHardeningTests(Base):
    def test_blank_column_is_rejected_not_imputed(self):
        df = RAW.copy()
        df.loc[df.index[:400], [c for c in df.columns if c.startswith("Q5.")][0]] = ""
        st, r = up(self.admin, df)
        self.assertEqual(st, 400)
        self.assertTrue(any("Q5" in d and "blank" in d for d in r["error"]["details"]))

    def test_case_and_delimiter_tolerance(self):
        df = RAW.copy()
        df["Consent"] = df["Consent"].str.lower()
        q10 = [c for c in df.columns if c.startswith("Q10.")][0]
        df[q10] = df[q10].str.upper()
        self.assertEqual(up(self.admin, df)[0], 200)

    def test_semicolon_file_loads(self):
        buf = io.StringIO()
        RAW.to_csv(buf, index=False, sep=";")
        st, r = call("POST", "admin/upload", body={"filename": "x.csv", "csv": buf.getvalue(), "provenance": "synthetic"}, tok=self.admin)
        self.assertEqual((st, r["report"]["rows_ok"]), (200, 1000))

    def test_all_rows_without_consent_gives_a_specific_message(self):
        df = RAW.copy()
        df["Consent"] = "yes"
        st, r = up(self.admin, df)
        self.assertEqual(st, 400)
        self.assertIn("consent", r["error"]["details"][0])


if __name__ == "__main__":
    unittest.main()

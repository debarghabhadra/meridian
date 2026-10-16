import io
import unittest

import pandas as pd

from backend import auth, etl, service as S
from backend import config as C
from tests.helpers import SIGNAL

TEXT = SIGNAL.read_text()


def call(method, path, q=None, body=None, tok=None):
    return S.handle(method, path, q, body, f"Bearer {tok}" if tok else None)


def login(email, pw):
    auth._FAILS.clear()
    return call("POST", "auth/login", body={"email": email, "password": pw})[1]["token"]


def up(tok, **kw):
    body = {"filename": "survey.csv", "csv": TEXT, "provenance": "synthetic", **kw}
    return call("POST", "admin/upload", body=body, tok=tok)


class UploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        S.init()
        cls.admin = login("admin@meridian.local", "admin123")
        cls.welfare = login("welfare@meridian.local", "welfare123")

    def tearDown(self):                       # restore: only the default synthetic dataset, active, with the original scope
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

    def provenance(self):
        return call("GET", "meta", tok=self.welfare)[1]["provenance"]

    def test_real_upload_flips_provenance_and_synthetic_upload_flips_back(self):
        st, r = up(self.admin, provenance="real", round_label="2026-Sem1")
        self.assertEqual((st, r["provenance"], r["round_label"], r["report"]["rows_ok"]), (200, "real", "2026-Sem1", 1000))
        m = call("GET", "meta", tok=self.welfare)[1]
        self.assertEqual((m["provenance"], m["round_label"]), ("real", "2026-Sem1"))
        self.assertEqual(call("GET", "overview", tok=self.welfare)[1]["provenance"], "real")
        up(self.admin, provenance="synthetic")
        self.assertEqual(self.provenance(), "synthetic")

    def test_default_round_labels(self):
        self.assertEqual(up(self.admin, provenance="real")[1]["round_label"], "Real-R1")
        self.assertEqual(up(self.admin, provenance="synthetic")[1]["round_label"], "Synthetic-R1")

    def test_only_admin_can_upload(self):
        self.assertEqual(up(self.welfare)[0], 403)
        self.assertEqual(call("POST", "admin/upload", body={"csv": TEXT}, tok=None)[0], 401)

    def test_input_validation(self):
        self.assertEqual(up(self.admin, provenance="maybe")[0], 400)
        self.assertEqual(up(self.admin, provenance=None)[0], 400)
        self.assertEqual(up(self.admin, filename="survey.xlsx")[0], 400)
        self.assertEqual(up(self.admin, filename="")[0], 400)
        self.assertEqual(up(self.admin, csv="   ")[0], 400)
        self.assertEqual(call("POST", "admin/upload", body="text", tok=self.admin)[0], 400)
        self.assertEqual(up(self.admin, csv="x" * (C.MAX_UPLOAD_BYTES + 1))[0], 413)

    def test_bad_file_changes_nothing(self):
        up(self.admin, provenance="real", round_label="keep-me")
        before = call("GET", "overview", tok=self.welfare)[1]
        st, r = up(self.admin, csv="a,b\n1,2\n", provenance="synthetic", round_label="should-not-apply")
        self.assertEqual(st, 400)
        self.assertIn("Nothing was changed", r["error"]["message"])
        self.assertEqual(len(r["error"]["details"]), 1)
        after = call("GET", "overview", tok=self.welfare)[1]
        self.assertEqual(before, after)                                  # same data, same provenance, same round
        self.assertEqual(call("GET", "meta", tok=self.welfare)[1]["round_label"], "keep-me")

    def test_unexpected_answer_value_is_rejected_with_a_reason(self):
        df = etl.read_csv(io.StringIO(TEXT))
        df.loc[0, [c for c in df.columns if c.startswith("Q10.")][0]] = "Eleven hours"
        st, r = up(self.admin, csv=df.to_csv(index=False))
        self.assertEqual(st, 400)
        self.assertTrue(any("Q10" in d for d in r["error"]["details"]))

    def test_upload_is_audited_without_file_contents(self):
        up(self.admin, provenance="real", round_label="audit-test")
        events = call("GET", "admin/audit", tok=self.admin)[1]["events"]
        e = next(x for x in events if x["action"] == "dataset_upload")
        self.assertIn("survey.csv", e["detail"])
        self.assertIn("real", e["detail"])
        self.assertNotIn("SYN-", e["detail"])

    def test_respondent_codes_not_persisted_after_upload(self):
        up(self.admin, provenance="real")
        self.assertNotIn(b"SYN-", C.DB_FILE.read_bytes())

    def test_caches_are_cleared_so_new_data_shows_immediately(self):
        df = etl.read_csv(io.StringIO(TEXT))
        pcol = [c for c in df.columns if c.startswith("Q2.")][0]
        df[pcol] = df[pcol].map(lambda v: "Dept " + str(abs(hash(v)) % 3))
        st, r = up(self.admin, csv=df.to_csv(index=False), provenance="real")
        self.assertEqual(st, 200)
        opts = call("GET", "meta", tok=self.welfare)[1]["options"]["program"]
        self.assertEqual(len(opts), 3)
        self.assertTrue(all(o.startswith("Dept ") for o in opts))

    def test_coordinator_scope_is_repaired_when_programs_change(self):
        df = etl.read_csv(io.StringIO(TEXT))
        pcol = [c for c in df.columns if c.startswith("Q2.")][0]
        df[pcol] = "Only Department"
        st, r = up(self.admin, csv=df.to_csv(index=False))
        self.assertEqual(st, 200)
        self.assertEqual([c["to"] for c in r["scope_changes"]], ["Only Department"])
        con = auth.connect()
        self.assertEqual(con.execute("SELECT program FROM scopes WHERE email='coordinator@meridian.local' AND provenance='synthetic'").fetchone()[0],
                         "Only Department")
        con.close()

    def test_google_forms_export_uploads_end_to_end(self):
        raw = etl.read_csv(io.StringIO(TEXT))
        labels = {v: k for k, v in C.WHO_LABELS.items()}
        out = pd.DataFrame({"Timestamp": "2026/03/01 10:00:00"}, index=raw.index)
        for c in raw.columns:
            if c != "Code":
                out[f"WHO-5 (last two weeks) [{c}]" if c.startswith("W") else c] = raw[c].map(labels) if c.startswith("W") else raw[c]
        st, r = up(self.admin, csv="\ufeff" + out.to_csv(index=False), provenance="real")
        self.assertEqual(st, 200, r)
        self.assertEqual(r["report"]["ignored_columns"], ["Timestamp"])
        self.assertNotIn(b"2026/03/01", C.DB_FILE.read_bytes())            # the Timestamp column's values are never stored
        self.assertEqual(call("GET", "overview", tok=self.welfare)[1]["kpis"]["responses"], 1000)


if __name__ == "__main__":
    unittest.main()

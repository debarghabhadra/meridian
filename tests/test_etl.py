import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from backend import config as C
from backend import etl
from tests.helpers import NOISE, SIGNAL, frame_for


class EtlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.df = frame_for(SIGNAL, cls.tmp)

    def test_loads_all_rows(self):
        self.assertEqual(len(self.df), 1000)

    def test_none_is_a_real_answer_not_missing(self):
        # pandas' default would turn "None" (Q14 clubs) into NaN and silently corrupt a third of the column
        self.assertGreater((self.df["q14"] == 0).sum(), 300)
        raw = pd.read_csv(NOISE, dtype=str)   # pandas defaults
        q14 = [c for c in raw.columns if c.startswith("Q14.")][0]
        self.assertEqual(raw[q14].isna().sum(), 328, "documents the pandas default this loader avoids")

    def test_derived_measures(self):
        d = self.df
        self.assertTrue((d["who5_index"] == d["who5_raw"] * 4).all())
        self.assertTrue(((d["who5_index"] < 50).astype(int) == d["risk_flag"]).all())
        strain = d["q21"] + d["q22"] + d["q23"] + d["q24"]
        self.assertTrue((strain == d["digital_strain"]).all())

    def test_respondent_code_never_stored(self):
        db = Path(self.tmp) / (SIGNAL.stem + ".db")
        blob = db.read_bytes()
        self.assertNotIn(b"SYN-", blob)
        self.assertNotIn(b"TEST-", blob)

    def test_rows_are_shuffled(self):
        raw = etl.read_csv(SIGNAL)
        original = raw[[c for c in raw.columns if c.startswith("W")]].astype(int).sum(axis=1).to_numpy() * 4
        self.assertFalse(np.array_equal(original, self.df["who5_index"].to_numpy()))

    def _mutate(self, fn):
        raw = etl.read_csv(SIGNAL)
        fn(raw)
        return raw

    def test_missing_column_blocks(self):
        raw = self._mutate(lambda r: r.drop(columns=[c for c in r.columns if c.startswith("Q10.")], inplace=True))
        with self.assertRaises(etl.ValidationError) as cm:
            etl.validate_and_clean(raw)
        self.assertIn("Q10", str(cm.exception))

    def test_unexpected_label_blocks(self):
        def f(r):
            r.loc[0, [c for c in r.columns if c.startswith("Q10.")][0]] = "Eleven hours"
        with self.assertRaises(etl.ValidationError):
            etl.validate_and_clean(self._mutate(f))

    def test_non_consent_and_duplicates_dropped(self):
        def f(r):
            r.loc[:9, "Consent"] = "I do not agree"
            r.loc[20, "Code"] = r.loc[21, "Code"]
        clean, rep = etl.validate_and_clean(self._mutate(f))
        self.assertEqual(len(clean), 1000 - 10 - 1)
        self.assertTrue(any("consent" in w for w in rep["warnings"]))

    def test_incomplete_who5_rows_dropped_not_imputed(self):
        def f(r):
            r.loc[5, [c for c in r.columns if c.startswith("W1.")][0]] = None
        clean, rep = etl.validate_and_clean(self._mutate(f))
        self.assertEqual(len(clean), 999)

    def test_header_wording_does_not_matter(self):
        raw = etl.read_csv(SIGNAL)
        raw = raw.rename(columns={c: c.split(".")[0] + ". Reworded question text" for c in raw.columns if c.startswith("Q2.")})
        clean, _ = etl.validate_and_clean(raw)
        self.assertEqual(len(clean), 1000)

    def test_google_forms_export_loads_unchanged(self):
        """The real export differs from the synthetic file: BOM, Timestamp, WHO-5 as text labels in bracketed grid columns, blank optional gender."""
        import io
        raw = etl.read_csv(SIGNAL)
        labels = {v: k for k, v in C.WHO_LABELS.items()}
        out = pd.DataFrame({"Timestamp": "2026/03/01 10:00:00"}, index=raw.index)
        for c in raw.columns:
            if c == "Code":
                continue
            if c.startswith("W"):
                out[f"WHO-5 (last two weeks) [{c}]"] = raw[c].map(labels)
            else:
                out[c] = raw[c]
        out.loc[:9, [c for c in out.columns if c.startswith("Q4.")][0]] = ""
        clean, rep = etl.validate_and_clean(etl.read_csv(io.StringIO("\ufeff" + out.to_csv(index=False))))
        ref, _ = etl.validate_and_clean(raw)
        self.assertEqual(len(clean), 1000)
        self.assertTrue((clean["who5_index"].values == ref["who5_index"].values).all())
        self.assertEqual(rep["ignored_columns"], ["Timestamp"])
        self.assertTrue((clean["gender"].iloc[:10] == "Prefer not to say").all())
        self.assertEqual(rep["warnings"], [])

    def test_wrong_file_gives_one_readable_error(self):
        import io
        with self.assertRaises(etl.ValidationError) as cm:
            etl.validate_and_clean(etl.read_csv(io.StringIO("a,b\n1,2\n")))
        self.assertEqual(len(cm.exception.report["errors"]), 1)
        self.assertIn("does not look like the survey export", cm.exception.report["errors"][0])

    def test_small_dataset_warns(self):
        raw = etl.read_csv(SIGNAL).head(60)
        _, rep = etl.validate_and_clean(raw)
        self.assertTrue(any("Only 60 usable" in w for w in rep["warnings"]))

    def test_noise_file_also_loads(self):
        self.assertEqual(len(frame_for(NOISE, self.tmp)), 1000)


if __name__ == "__main__":
    unittest.main()

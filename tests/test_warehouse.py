"""Warehouse structure: the snowflake SQL shown on the schema page runs, foreign keys are enforced, and replacing or
deleting a dataset leaves no orphan dimension members."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend import etl
from tests.helpers import NOISE, SIGNAL


class WarehouseTests(unittest.TestCase):
    def setUp(self):
        self.db = Path(tempfile.mkdtemp()) / "w.db"
        etl.load(csv_path=SIGNAL, db_path=self.db, provenance="synthetic", round_label="R1")

    def test_snowflake_views_give_the_same_rollup_as_the_star(self):
        con = etl.connect(self.db)
        snow = dict(con.execute("""SELECT fa.faculty, COUNT(*) FROM fact_response f
            JOIN dim_program_snow p ON p.program_key = f.program_key
            JOIN dim_faculty fa ON fa.faculty_key = p.faculty_key GROUP BY fa.faculty""").fetchall())
        star = dict(con.execute("SELECT faculty, COUNT(*) FROM v_response GROUP BY faculty").fetchall())
        self.assertEqual(snow, star)
        stage_snow = dict(con.execute("""SELECT s.stage, COUNT(*) FROM fact_response f
            JOIN dim_year_snow y ON y.year_key = f.year_key JOIN dim_stage s ON s.stage_key = y.stage_key GROUP BY s.stage""").fetchall())
        self.assertEqual(stage_snow, dict(con.execute("SELECT stage, COUNT(*) FROM v_response GROUP BY stage").fetchall()))
        con.close()

    def test_foreign_keys_are_enforced(self):
        con = etl.connect(self.db)
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("INSERT INTO fact_response (dataset_id, program_key, year_key, residence_key, demographic_key) VALUES (999, 1, 1, 1, 1)")
        con.close()

    def test_deleting_a_dataset_removes_orphan_dimension_members(self):
        rep = etl.load(csv_path=NOISE, db_path=self.db, provenance="synthetic", round_label="R2")
        con = etl.connect(self.db)
        before = con.execute("SELECT COUNT(*) FROM dim_program").fetchone()[0]
        con.close()
        self.assertEqual(etl.delete_dataset(rep["dataset_id"], db_path=self.db), "ok")
        con = etl.connect(self.db)
        orphans = con.execute("SELECT COUNT(*) FROM dim_program WHERE program_key NOT IN (SELECT program_key FROM fact_response)").fetchone()[0]
        after = con.execute("SELECT COUNT(*) FROM dim_program").fetchone()[0]
        con.close()
        self.assertEqual(orphans, 0)
        self.assertLessEqual(after, before)


if __name__ == "__main__":
    unittest.main()

import sqlite3
from pathlib import Path

import pandas as pd

from backend import config as C
from backend import etl

SIGNAL = C.ROOT / "data" / "student_wellbeing_synthetic_signal.csv"
NOISE = C.ROOT / "data" / "student_wellbeing_synthetic_1000.csv"


def frame_for(csv, tmpdir):
    """Load a CSV through the real ETL into a temp DB and return the v_response frame."""
    db = Path(tmpdir) / (Path(csv).stem + ".db")
    etl.load(csv_path=csv, db_path=db)
    con = sqlite3.connect(db)
    df = pd.read_sql("SELECT * FROM v_response", con)
    con.close()
    return df

"""ETL: CSV -> validation -> derived measures -> star schema in SQLite.

Warehouse (several datasets live side by side; exactly one is "active" and is what every query reads):
    datasets            one row per loaded dataset (round label, provenance, row counts, validation report, is_active)
    fact_response       grain: one anonymous response, tagged with its dataset_id
    dim_program         program + faculty (concept hierarchy)      dim_year   year + stage (concept hierarchy)
    dim_residence, dim_demographic, dim_band (decoder for banded answers)
View:  v_response  (fact + dimensions + dataset joined; what every query reads)

The respondent `Code` is used only to drop duplicates and is never stored. Rows are shuffled before load so
row order cannot be linked back to the source file. A load is one transaction: it fully succeeds or changes nothing.
"""
import io
import json
import re
import sqlite3
import time
from pathlib import Path

import pandas as pd

from . import config as C

# Matches "Q10. Sleep..." and also a Google Forms grid column such as "WHO-5 (last two weeks) [W1. I have felt...]"
CODE_RE = re.compile(r"(?:^|\[)(Q\d+|W\d+)\.")
REQUIRED = [f"Q{i}" for i in range(1, 25)] + C.WHO5
QCOLS = [q.lower() for q in C.BEHAVIOUR]
FACT_MEASURES = QCOLS + ["who5_raw", "who5_index", "digital_strain", "risk_flag"]


class ValidationError(Exception):
    def __init__(self, report):
        super().__init__("; ".join(report["errors"]))
        self.report = report


# ------------------------------------------------------------------ reading
def _sniff_sep(head):
    counts = {sep: head.count(sep) for sep in (",", ";", "\t")}
    return max(counts, key=counts.get)


def read_csv(source):
    """Path or file-like -> all-string DataFrame. Tolerates a UTF-8 BOM, ; or tab delimiters, padded headers."""
    if hasattr(source, "read"):
        text = source.read()
    else:
        text = Path(source).read_text(encoding="utf-8-sig")
    text = text.lstrip("\ufeff")
    sep = _sniff_sep(text.split("\n", 1)[0])
    # keep_default_na=False: pandas would otherwise turn the real answer "None" (Q14, clubs) into NaN
    df = pd.read_csv(io.StringIO(text), sep=sep, dtype=str, keep_default_na=False, na_values=[""])
    df.columns = [c.strip() for c in df.columns]
    return df


# ------------------------------------------------------------------ validation / cleaning
def _canon(series, labels):
    """Match answers to the allowed labels ignoring case and padding ('i agree', ' 6 To 7 ')."""
    m = {l.casefold(): l for l in labels}
    return series.str.strip().map(lambda v: m.get(v.casefold(), v) if isinstance(v, str) else v)


def _merge_case(series):
    """Nominal answers: merge spelling variants that differ only by case, keeping the most common spelling."""
    s = series.str.strip()
    known = s.dropna()
    if known.empty:
        return s
    top = known.groupby(known.str.casefold()).agg(lambda x: x.value_counts().index[0])
    return s.map(lambda v: top[v.casefold()] if isinstance(v, str) else v)


def validate_and_clean(raw):
    """Return (clean_df, report). Raises ValidationError on blocking problems. Never touches the database."""
    rep = {"errors": [], "warnings": [], "rows_in": len(raw)}
    colmap = {}
    for c in raw.columns:
        m = CODE_RE.search(c)
        if m:
            colmap.setdefault(m.group(1), c)
    used = set(colmap.values()) | {"Consent", "Code"}
    rep["ignored_columns"] = [c for c in raw.columns if c not in used]        # e.g. Timestamp: never read, never stored
    missing = [c for c in REQUIRED if c not in colmap]
    if missing:
        if len(missing) > 6:
            rep["errors"].append(f"This does not look like the survey export: {len(missing)} of {len(REQUIRED)} expected columns "
                                 "(Q1-Q24 and W1-W5) were not found. Check that you chose the right file.")
        else:
            rep["errors"].append(f"Missing columns: {', '.join(missing)}")
        raise ValidationError(rep)

    df = pd.DataFrame({c: raw[colmap[c]].str.strip() for c in REQUIRED})
    who_map = {k.casefold(): v for k, v in C.WHO_LABELS.items()}
    for w in C.WHO5:
        df[w] = df[w].map(lambda v: who_map.get(v.casefold(), v) if isinstance(v, str) else v)   # "Most of the time" -> "4"
    df["Q4"] = df["Q4"].fillna("Prefer not to say")                                              # optional: blank is an answer

    keep = pd.Series(True, index=raw.index)
    if "Consent" in raw.columns:
        consent = raw["Consent"].fillna("").str.strip()
        ok = consent.str.casefold().eq("i agree")
        if not ok.any():
            seen = consent[consent != ""].value_counts().head(3).to_dict()
            rep["errors"].append(f"No row has the consent answer 'I agree' (values found: {seen or 'none'}). "
                                 "Rows without consent are never loaded.")
            raise ValidationError(rep)
        keep &= ok
        if (~ok).sum():
            rep["warnings"].append(f"{int((~ok).sum())} rows without consent dropped")
    if "Code" in raw.columns:
        dup = raw["Code"].duplicated(keep="first") & raw["Code"].notna()
        keep &= ~dup
        if dup.sum():
            rep["warnings"].append(f"{int(dup.sum())} duplicate responses dropped")
    df = df[keep.values]

    allowed = {**{q: C.ORDER[q] for q in C.ORDER}, **{q: ["1", "2", "3", "4", "5"] for q in C.SCALE_1_5},
               **{w: [str(i) for i in range(6)] for w in C.WHO5}}
    for q, labels in allowed.items():
        df[q] = _canon(df[q], labels)
    for q in C.NOMINAL:
        df[q] = _merge_case(df[q])

    too_empty = df.isna().mean(axis=1) > 0.30
    no_target = df[C.WHO5].isna().any(axis=1)
    if (too_empty | no_target).sum():
        rep["warnings"].append(f"{int((too_empty | no_target).sum())} rows dropped (>30% missing or WHO-5 incomplete)")
    df = df[~(too_empty | no_target)].copy()

    for q, labels in allowed.items():
        bad = sorted(set(df[q].dropna()) - set(labels))
        if bad:
            rep["errors"].append(f"{q}: unexpected values {bad[:5]}")
    for q in C.NOMINAL:
        if df[q].nunique() > 30:
            rep["errors"].append(f"{q}: {df[q].nunique()} distinct values - looks like free text")
    if len(df):
        for q in [f"Q{i}" for i in range(1, 25)]:
            share = df[q].isna().mean()
            if share > C.MAX_MISSING_COL:
                rep["errors"].append(f"{q} is {share:.0%} blank (the limit is {C.MAX_MISSING_COL:.0%}); filling that many gaps "
                                     "would invent data. Check the file or the question.")
    if rep["errors"]:
        raise ValidationError(rep)

    rep["missing_by_column"] = {c: int(n) for c, n in df.isna().sum().items() if n}
    filled = int(df.isna().sum().sum())
    for c in df.columns:                      # remaining small gaps: impute with the most common answer
        if df[c].isna().any():
            df[c] = df[c].fillna(df[c].mode().iloc[0])
    if filled:
        rep["warnings"].append(f"{filled} missing answers imputed with the most common value")

    out = pd.DataFrame(index=df.index)
    out["program"], out["year"], out["residence"], out["gender"] = df["Q2"], df["Q1"], df["Q3"], df["Q4"]
    for q in C.BEHAVIOUR:
        out[q.lower()] = (df[q].map({l: i for i, l in enumerate(C.ORDER[q])}) if q in C.ORDER
                          else df[q].astype(int)).astype(int)
    who = df[C.WHO5].astype(int)
    out["who5_raw"] = who.sum(axis=1)
    out["who5_index"] = out["who5_raw"] * 4
    out["digital_strain"] = df[["Q21", "Q22", "Q23", "Q24"]].astype(int).sum(axis=1)
    out["risk_flag"] = (out["who5_index"] < C.RISK_CUTOFF).astype(int)
    rep["rows_ok"] = len(out)
    if len(out) < C.MIN_ROWS_ML:
        rep["warnings"].append(f"Only {len(out)} usable responses: clustering, classification and rules need at least "
                               f"{C.MIN_ROWS_ML} and will report 'not enough data'")
    if len(out) < C.K:
        rep["errors"].append(f"Only {len(out)} usable rows - fewer than k={C.K}")
        raise ValidationError(rep)
    return out.reset_index(drop=True), rep


# ------------------------------------------------------------------ warehouse
def _schema_sql():
    q = ", ".join(f"{c} INTEGER" for c in QCOLS)
    return f"""
CREATE TABLE IF NOT EXISTS datasets (dataset_id INTEGER PRIMARY KEY AUTOINCREMENT, round_label TEXT NOT NULL,
    provenance TEXT NOT NULL, loaded_at REAL, rows_in INTEGER, rows_ok INTEGER, is_active INTEGER DEFAULT 0, report_json TEXT);
CREATE TABLE IF NOT EXISTS dim_program (program_key INTEGER PRIMARY KEY AUTOINCREMENT, program_group TEXT UNIQUE NOT NULL, faculty TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dim_year (year_key INTEGER PRIMARY KEY AUTOINCREMENT, study_year TEXT UNIQUE NOT NULL, year_order INTEGER, stage TEXT);
CREATE TABLE IF NOT EXISTS dim_residence (residence_key INTEGER PRIMARY KEY AUTOINCREMENT, residence_type TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS dim_demographic (demographic_key INTEGER PRIMARY KEY AUTOINCREMENT, gender TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS dim_band (attribute TEXT NOT NULL, code INTEGER NOT NULL, label TEXT NOT NULL, PRIMARY KEY (attribute, code));
CREATE TABLE IF NOT EXISTS fact_response (response_key INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id INTEGER NOT NULL REFERENCES datasets(dataset_id),
    program_key INTEGER NOT NULL REFERENCES dim_program(program_key), year_key INTEGER NOT NULL REFERENCES dim_year(year_key),
    residence_key INTEGER NOT NULL REFERENCES dim_residence(residence_key),
    demographic_key INTEGER NOT NULL REFERENCES dim_demographic(demographic_key),
    {q},                                   -- q5..q24: behaviour answers as band codes (degenerate dimensions, decoded by dim_band)
    who5_raw INTEGER, who5_index INTEGER, digital_strain INTEGER, risk_flag INTEGER);   -- measures
CREATE INDEX IF NOT EXISTS ix_fact_dataset ON fact_response(dataset_id);
"""


def _view_sql():
    qcols = ", ".join(f"f.{c}" for c in QCOLS)
    return f"""CREATE VIEW v_response AS SELECT f.response_key, f.dataset_id, d.round_label, d.provenance,
        p.program_group AS program, p.faculty AS faculty, y.study_year AS year, y.year_order, y.stage AS stage,
        r.residence_type AS residence, g.gender AS gender, {qcols},
        f.who5_raw, f.who5_index, f.digital_strain, f.risk_flag
      FROM fact_response f JOIN datasets d USING(dataset_id) JOIN dim_program p USING(program_key)
      JOIN dim_year y USING(year_key) JOIN dim_residence r USING(residence_key)
      JOIN dim_demographic g USING(demographic_key)"""


SNOWFLAKE_SQL = """
DROP VIEW IF EXISTS dim_program_snow; DROP VIEW IF EXISTS dim_year_snow; DROP VIEW IF EXISTS dim_faculty; DROP VIEW IF EXISTS dim_stage;
CREATE VIEW dim_faculty AS SELECT ROW_NUMBER() OVER (ORDER BY faculty) AS faculty_key, faculty
    FROM (SELECT DISTINCT faculty FROM dim_program);
CREATE VIEW dim_program_snow AS SELECT p.program_key, p.program_group, fa.faculty_key
    FROM dim_program p JOIN dim_faculty fa ON fa.faculty = p.faculty;
CREATE VIEW dim_stage AS SELECT ROW_NUMBER() OVER (ORDER BY MIN(year_order)) AS stage_key, stage FROM dim_year GROUP BY stage;
CREATE VIEW dim_year_snow AS SELECT y.year_key, y.study_year, y.year_order, s.stage_key
    FROM dim_year y JOIN dim_stage s ON s.stage = y.stage;
"""
# The snowflake variant of the same warehouse, as real (read-only) views: the faculty and stage levels of the two hierarchies
# move into their own tables. Meridian queries the star; these exist so the snowflake SQL on the schema page actually runs.


def connect(path):
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")          # SQLite enforces REFERENCES only when this is on, per connection
    return con


def _drop_orphans(con):
    """Dimension members no fact row points at any more (after a dataset is replaced or deleted)."""
    for t, k in (("dim_program", "program_key"), ("dim_year", "year_key"), ("dim_residence", "residence_key"), ("dim_demographic", "demographic_key")):
        con.execute(f"DELETE FROM {t} WHERE {k} NOT IN (SELECT DISTINCT {k} FROM fact_response)")


def _is_legacy(con):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='dim_time'").fetchone())


def prepare(con):
    """Create/upgrade the warehouse schema. A database from the single-dataset version is migrated in place."""
    legacy = None
    if _is_legacy(con):
        legacy = pd.read_sql("SELECT * FROM v_response", con)
        con.execute("DROP VIEW IF EXISTS v_response")
        for t in ("fact_response", "dim_time", "dim_program", "dim_year", "dim_residence", "dim_demographic", "dim_band"):
            con.execute(f"DROP TABLE IF EXISTS {t}")
        con.commit()
    con.executescript(_schema_sql())
    if not con.execute("SELECT 1 FROM dim_band LIMIT 1").fetchone():
        rows = [(q, i, l) for q, labels in C.ORDER.items() if q in C.BEHAVIOUR for i, l in enumerate(labels)]
        rows += [(q, i, f"{i}/5") for q in C.SCALE_1_5 for i in range(1, 6)]
        con.executemany("INSERT INTO dim_band VALUES (?,?,?)", rows)
    con.execute("DROP VIEW IF EXISTS v_response")
    con.execute(_view_sql())
    con.executescript(SNOWFLAKE_SQL)
    con.commit()
    if legacy is not None and len(legacy):
        with con:
            _insert_frame(con, legacy, legacy["provenance"].iloc[0], legacy["round_label"].iloc[0],
                          {"migrated_from_single_dataset_version": True, "rows_ok": len(legacy), "rows_in": len(legacy),
                           "warnings": [], "errors": []}, activate=True)


def _insert_frame(con, clean, provenance, round_label, report, activate=True):
    """Insert one dataset (replacing any dataset with the same provenance + round). Caller owns the transaction."""
    old = con.execute("SELECT dataset_id, is_active FROM datasets WHERE provenance=? AND round_label=?",
                      (provenance, round_label)).fetchone()
    was_active = bool(old and old[1])
    if old:
        con.execute("DELETE FROM fact_response WHERE dataset_id=?", (old[0],))
        con.execute("DELETE FROM datasets WHERE dataset_id=?", (old[0],))
        _drop_orphans(con)
    no_active = not con.execute("SELECT 1 FROM datasets WHERE is_active=1").fetchone()
    make_active = bool(activate or was_active or no_active)
    if make_active:
        con.execute("UPDATE datasets SET is_active=0")
    cur = con.execute("INSERT INTO datasets (round_label, provenance, loaded_at, rows_in, rows_ok, is_active, report_json) VALUES (?,?,?,?,?,?,?)",
                      (round_label, provenance, time.time(), report.get("rows_in"), len(clean), int(make_active), json.dumps(report)))
    did = cur.lastrowid
    for p in sorted(clean["program"].unique()):
        con.execute("INSERT OR IGNORE INTO dim_program (program_group, faculty) VALUES (?,?)", (p, C.faculty_of(p)))
    for y in clean["year"].unique():
        con.execute("INSERT OR IGNORE INTO dim_year (study_year, year_order, stage) VALUES (?,?,?)",
                    (y, C.ORDER["Q1"].index(y), C.STAGE_MAP.get(y, y)))
    for r in clean["residence"].unique():
        con.execute("INSERT OR IGNORE INTO dim_residence (residence_type) VALUES (?)", (r,))
    for g in clean["gender"].unique():
        con.execute("INSERT OR IGNORE INTO dim_demographic (gender) VALUES (?)", (g,))
    key = lambda sql: {r[1]: r[0] for r in con.execute(sql)}
    pk, yk = key("SELECT program_key, program_group FROM dim_program"), key("SELECT year_key, study_year FROM dim_year")
    rk, gk = key("SELECT residence_key, residence_type FROM dim_residence"), key("SELECT demographic_key, gender FROM dim_demographic")
    cols = ["dataset_id", "program_key", "year_key", "residence_key", "demographic_key"] + FACT_MEASURES
    rows = [(did, pk[a], yk[b], rk[c], gk[d], *[int(v) for v in vals]) for a, b, c, d, *vals in
            clean[["program", "year", "residence", "gender"] + FACT_MEASURES].itertuples(index=False, name=None)]
    con.executemany(f"INSERT INTO fact_response ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", rows)
    return did


def load(csv_path=None, db_path=None, provenance=None, round_label=None, activate=True):
    """Validate, then load as one transaction. A bad file raises ValidationError before anything is touched."""
    source, db = csv_path or C.DATA_FILE, db_path or C.DB_FILE
    clean, report = validate_and_clean(read_csv(source))
    clean = clean.sample(frac=1, random_state=7).reset_index(drop=True)
    prov, label = provenance or C.PROVENANCE, round_label or C.ROUND_LABEL
    con = connect(db)
    try:
        prepare(con)
        with con:
            did = _insert_frame(con, clean, prov, label, report, activate)
    finally:
        con.close()
    report.update(dataset_id=did, provenance=prov, round_label=label)
    return report


# ------------------------------------------------------------------ dataset library
def list_datasets(db_path=None):
    con = connect(db_path or C.DB_FILE)
    try:
        rows = con.execute("SELECT dataset_id, round_label, provenance, loaded_at, rows_ok, is_active FROM datasets ORDER BY dataset_id").fetchall()
    finally:
        con.close()
    return [{"dataset_id": r[0], "round_label": r[1], "provenance": r[2], "loaded_at": r[3], "rows": r[4], "active": bool(r[5])} for r in rows]


def set_active(dataset_id, db_path=None):
    con = connect(db_path or C.DB_FILE)
    try:
        if not con.execute("SELECT 1 FROM datasets WHERE dataset_id=?", (dataset_id,)).fetchone():
            return False
        with con:
            con.execute("UPDATE datasets SET is_active=0")
            con.execute("UPDATE datasets SET is_active=1 WHERE dataset_id=?", (dataset_id,))
        return True
    finally:
        con.close()


def delete_dataset(dataset_id, db_path=None):
    """Delete one dataset. Refuses to delete the last one; if the active one goes, the newest remaining becomes active."""
    con = connect(db_path or C.DB_FILE)
    try:
        ids = [r[0] for r in con.execute("SELECT dataset_id FROM datasets ORDER BY dataset_id")]
        if dataset_id not in ids:
            return "missing"
        if len(ids) == 1:
            return "last"
        with con:
            was = con.execute("SELECT is_active FROM datasets WHERE dataset_id=?", (dataset_id,)).fetchone()[0]
            con.execute("DELETE FROM fact_response WHERE dataset_id=?", (dataset_id,))
            con.execute("DELETE FROM datasets WHERE dataset_id=?", (dataset_id,))
            _drop_orphans(con)
            if was:
                con.execute("UPDATE datasets SET is_active=1 WHERE dataset_id=(SELECT MAX(dataset_id) FROM datasets)")
        return "ok"
    finally:
        con.close()

"""All API behaviour lives here, independent of any web framework: handle() takes plain values
and returns (status, payload). backend/server.py (standard-library HTTP server) is a thin wrapper
around it, which is also what makes the whole API testable without a server.

Privacy invariants enforced in this file:
  * every cohort number goes through privacy.suppress_cells before leaving
  * academic_coordinator queries are forced to their own program on the server
  * SQL identifiers come only from the config allow-list; values are bound parameters
"""
import io
import json
import logging
import math
import sqlite3
import threading

import numpy as np
import pandas as pd

from . import narrative as N
from . import auth, etl, privacy as P
from . import config as C
from . import mining as M
from . import insight as I

log = logging.getLogger("meridian")
LOCK = threading.RLock()
_CACHE = {}
ROUTES = {}
LOGGED = {"overview", "cohorts", "factors", "drill"}


class ApiError(Exception):
    def __init__(self, status, message, details=None):
        super().__init__(message)
        self.status, self.message, self.details = status, message, details


def route(method, path, roles=None, public=False):
    def deco(fn):
        ROUTES[(method, path)] = (fn, roles, public)
        return fn
    return deco


# ------------------------------------------------------------------ setup / data access
def db():
    return etl.connect(C.DB_FILE)


def reset():
    _CACHE.clear()


def init():
    """Build the warehouse on first run, then make sure auth tables exist."""
    if C.PROVENANCE == "real" and C.JWT_SECRET == "dev-only-change-me":
        raise RuntimeError("Set MERIDIAN_SECRET to a long random value before running with real data.")
    with LOCK:
        need_load = True
        if C.DB_FILE.exists():
            con = db()
            etl.prepare(con)                      # upgrades / migrates a database from an older version in place
            need_load = not con.execute("SELECT 1 FROM datasets LIMIT 1").fetchone()
            con.close()
        if need_load:
            etl.load()
        reset()
        progs = _options()["program"]
        pref = "School of Computer Science & Engineering"
        prov = _active()["provenance"]
        auth.init(pref if pref in progs else (progs[0] if progs else None), prov)
        auth.ensure_scopes(prov, progs)


def _active():
    """The dataset every query reads (exactly one is active)."""
    if "active" not in _CACHE:
        con = db()
        row = con.execute("SELECT dataset_id, provenance, round_label, rows_ok FROM datasets WHERE is_active=1").fetchone()
        con.close()
        if row is None:
            raise ApiError(503, "No dataset is loaded")
        _CACHE["active"] = {"dataset_id": row[0], "provenance": row[1], "round_label": row[2], "rows": row[3]}
    return _CACHE["active"]


def _options():
    if "opts" not in _CACHE:
        con, a = db(), _active()["dataset_id"]
        q = lambda s: [r[0] for r in con.execute(s, (a,))]
        opts = {
            "program": q("SELECT DISTINCT program FROM v_response WHERE dataset_id=? ORDER BY 1"),
            "year": q("SELECT DISTINCT year FROM v_response WHERE dataset_id=? ORDER BY year_order"),
            "residence": q("SELECT DISTINCT residence FROM v_response WHERE dataset_id=? ORDER BY 1"),
            "gender": q("SELECT DISTINCT gender FROM v_response WHERE dataset_id=? ORDER BY 1"),
            "faculty": q("SELECT DISTINCT faculty FROM v_response WHERE dataset_id=? ORDER BY 1")}
        have = set(q("SELECT DISTINCT stage FROM v_response WHERE dataset_id=?"))
        opts["stage"] = [s for s in C.STAGE_ORDER if s in have]
        con.close()
        _CACHE["opts"] = opts
    return _CACHE["opts"]


def _frame():
    if "frame" not in _CACHE:
        con = db()
        _CACHE["frame"] = pd.read_sql("SELECT * FROM v_response WHERE dataset_id=?", con, params=(_active()["dataset_id"],))
        con.close()
    return _CACHE["frame"]


def _provenance():
    a = _active()
    return {"provenance": a["provenance"], "round_label": a["round_label"], "dataset_id": a["dataset_id"]}


# ------------------------------------------------------------------ cohort queries (SQL / OLAP)
def _where(user, q):
    clauses, params = ["dataset_id = ?"], [_active()["dataset_id"]]
    for key in C.FILTERABLE + C.DERIVED:
        v = q.get(key)
        if not v or (key == "program" and user["scope"]):
            continue
        if v not in _options()[key]:
            raise ApiError(400, f"Unknown {key} value")
        clauses.append(f"{C.sql_column(key)} = ?")
        params.append(v)
    if user["scope"]:                                  # server-side row restriction, cannot be overridden
        clauses.append("program = ?")
        params.append(user["scope"])
    return " WHERE " + " AND ".join(clauses), params


def _parse_by(q, default):
    keys = [k for k in (q.get("by", default) or "").split(",") if k]
    if len(keys) > C.MAX_DIMS:
        raise ApiError(400, f"At most {C.MAX_DIMS} dimensions per breakdown")
    if len(set(keys)) != len(keys) or any(k not in C.DIMENSIONS for k in keys):
        raise ApiError(400, "Unknown or repeated dimension")
    return keys


def _breakdown(user, by, q):
    cols = [C.sql_column(k) for k in by]
    where, params = _where(user, q)
    sql = (f"SELECT {', '.join(cols + ['COUNT(*)', 'SUM(risk_flag)', 'SUM(who5_index)', 'SUM(digital_strain)'])} "
           f"FROM v_response{where}" + (f" GROUP BY {', '.join(cols)}" if cols else ""))
    con = db()
    rows = con.execute(sql, params).fetchall()
    con.close()
    cells = []
    for r in rows:
        labels, order = {}, []
        for key, v in zip(by, r[:len(by)]):
            code = C.DIMENSIONS[key][0]
            labels[key] = C.label_of(code, v) if code in C.BEHAVIOUR else v
            order.append(int(v) if code in C.BEHAVIOUR else (C.ORDER["Q1"].index(v) if key == "year" else
                                                           (C.STAGE_ORDER.index(v) if key == "stage" else v)))
        n, e, w, s = (x or 0 for x in r[len(by):])
        cells.append({"labels": labels, "n": n, "elevated_n": e, "who5_sum": w, "strain_sum": s, "_o": order})
    cells.sort(key=lambda c: c["_o"])
    return cells


def _axis_labels(key):
    """All possible labels of a dimension in logical order (so charts have stable axes)."""
    code = C.DIMENSIONS[key][0]
    if key == "year":
        return list(C.ORDER["Q1"])
    if key in C.QUASI_IDENTIFIERS or key in C.DERIVED:
        return list(_options()[key])
    return list(C.ORDER[code]) if code in C.ORDER else [f"{i}/5" for i in range(1, 6)]


def _histogram(user, q):
    where, params = _where(user, q)
    con = db()
    got = dict(con.execute(f"SELECT MIN(who5_index / 10, 9), COUNT(*) FROM v_response{where} GROUP BY 1", params).fetchall())
    con.close()
    cells = [{"label": f"{b * 10}-{b * 10 + (10 if b == 9 else 9)}", "lo": b * 10, "n": got.get(b, 0)} for b in range(10)]
    pub = P.suppress_counts(cells)
    return [{**p, "lo": c["lo"], "elevated": c["lo"] < C.RISK_CUTOFF} for p, c in zip(pub, cells)]


def _public(user, by, q):
    cells = _breakdown(user, by, q)
    return P.suppress_cells(cells), cells


# ------------------------------------------------------------------ endpoints
@route("GET", "health", public=True)
def health(user, q, body):
    return {"status": "ok"}


@route("POST", "auth/login", public=True)
def login(user, q, body):
    if not isinstance(body, dict) or not isinstance(body.get("email"), str) or not isinstance(body.get("password"), str):
        raise ApiError(400, "email and password are required")
    try:
        token, u = auth.login(body["email"], body["password"])
    except RuntimeError:
        raise ApiError(429, "Too many failed attempts. Try again in a few minutes.")
    except PermissionError:
        raise ApiError(401, "Incorrect email or password")
    return {"token": token, "user": u}


@route("GET", "auth/config", public=True)
def auth_config(user, q, body):
    return {"demo": bool(C.PUBLIC_DEMO)}


@route("POST", "auth/demo", public=True)
def demo(user, q, body):
    """One-click read-only sign-in for visitors. Refused unless MERIDIAN_PUBLIC_DEMO=1, and never when real data is loaded."""
    if not C.PUBLIC_DEMO:
        raise ApiError(404, "Not found")
    if _active()["provenance"] == "real":
        raise ApiError(403, "The public demo is disabled while real data is loaded.")
    try:
        token, u = auth.demo_login()
    except RuntimeError:
        raise ApiError(429, "Too many demo sessions started. Try again in a few minutes.")
    except PermissionError:
        raise ApiError(404, "Not found")
    return {"token": token, "user": u}


@route("GET", "meta")
def meta(user, q, body):
    dims = [{"key": k, "label": v[1], "quasi_identifier": k in C.QUASI_IDENTIFIERS} for k, v in C.DIMENSIONS.items()]
    opts = {k: v for k, v in _options().items()}
    if user["scope"]:
        opts["program"] = [user["scope"]]
    out = {**_provenance(), "k": C.K, "user": user, "dimensions": dims, "options": opts, "max_dimensions": C.MAX_DIMS,
           "has_faculty_levels": len(_options()["faculty"]) != len(_options()["program"])}
    if user["role"] == "admin":
        out["datasets"] = etl.list_datasets()
        out["rows"] = _active()["rows"]
    return out


GRAINS = [("program", "year"), ("faculty", "year"), ("program", "stage"), ("faculty", "stage")]   # fine -> coarse


def _grain(user, q):
    """Pick the finest program x year level at which most respondents sit in reportable groups. With a small
    sample the fine level is mostly suppressed, so the Overview rolls up (concept hierarchy) instead of showing blanks."""
    opts = _options()
    same = len(opts["faculty"]) == len(opts["program"])                  # e.g. the survey form's own 5 groups
    first_cov, best = None, None
    for rows, cols in [g for g in GRAINS if not (same and "faculty" in g)]:
        cells = _breakdown(user, [rows, cols], q)
        total = sum(c["n"] for c in cells) or 1
        ok = [c for c in cells if c["n"] >= C.K]
        cov = sum(c["n"] for c in ok) / total
        first_cov = round(100 * cov) if first_cov is None else first_cov
        best = {"by": [rows, cols], "coverage_pct": round(100 * cov), "reportable_cells": len(ok), "cells": len(cells),
                "finest": (rows, cols) == GRAINS[0]}
        if cov >= 0.75 and len(ok) >= 4:
            break
    best["finest_coverage_pct"] = first_cov
    return best


@route("GET", "overview")
def overview(user, q, body):
    total_pub, total_raw = _public(user, [], q)
    base = {**_provenance(), "k": C.K}
    if total_pub[0]["suppressed"]:
        return {**base, "suppressed": True, "message": P.HIDDEN_MESSAGE, "takeaways": N.overview({"suppressed": True})}
    grain = _grain(user, q)
    t = total_pub[0]
    out = {**base, "suppressed": False, "grain": grain,
           "kpis": {"responses": t["n"], "responses_exact": False,           # rounded like every count; exact only on the admin pages
                    "elevated_pct": t["elevated_pct"], "avg_who5": t["avg_who5"],
                    "avg_digital_strain": t["avg_digital_strain"], "coverage_pct": grain["finest_coverage_pct"]},
           "by_program": _public(user, ["program"], q)[0], "by_year": _public(user, ["year"], q)[0],
           "histogram": _histogram(user, q)}
    out["takeaways"] = N.overview(out)
    return out


@route("GET", "cohorts")
def cohorts(user, q, body):
    by = _parse_by(q, "program")
    cells, _ = _public(user, by, q)
    total = _public(user, [], q)[0][0]
    return {"by": by, "by_labels": [C.DIMENSIONS[k][1] for k in by], "cells": cells,
            "axes": {k: _axis_labels(k) for k in by},
            "total_n": None if total["suppressed"] else total["n"],
            "hidden_cells": sum(1 for c in cells if c["suppressed"])}


@route("GET", "factors")
def factors(user, q, body):
    """Elevated-risk share by band for each of the 20 behaviour questions (small-multiples data)."""
    total = _public(user, [], q)[0][0]
    if total["suppressed"]:
        return {"suppressed": True, "message": P.HIDDEN_MESSAGE}
    collapse = _active()["rows"] < C.FACTOR_COLLAPSE_BELOW
    feats = []
    for c in C.BEHAVIOUR:
        key = C.SHORT[c].lower().replace(" ", "_")
        if collapse:
            raw = _collapse_bands(c, key, _breakdown(user, [key], q))
            pub = P.suppress_cells(raw)
        else:
            pub, raw = _public(user, [key], q)
        feats.append({"key": key, "label": C.SHORT[c], "domain": C.DOMAIN[c], "cells": pub, "chi2": _chi2(pub, raw)})
    out = {"suppressed": False, "overall_pct": total["elevated_pct"], "n": total["n"], "features": feats, "collapsed": collapse}
    out["takeaways"] = N.factors(out)
    out["top_gaps"] = N.top_gaps(out)
    out["all_gaps"] = N.top_gaps(out, 0)
    return out


CHI2_ALPHA = 0.05                                   # significance level of the chi-square test


def _chi2(pub, raw):
    """Chi-square test of independence between a question's answer bands and the risk flag, on the bands that are shown.
    Only the statistic and p-value leave the server (no counts)."""
    from scipy.stats import chi2_contingency
    rows = [[r["elevated_n"], r["n"] - r["elevated_n"]] for p, r in zip(pub, raw) if not p["suppressed"] and r["n"] > 0]
    if len(rows) < 2 or min(sum(x[0] for x in rows), sum(x[1] for x in rows)) == 0:
        return None
    stat, p, dof, expected = chi2_contingency(np.array(rows), correction=False)
    return {"chi2": round(float(stat), 2), "df": int(dof), "p": float(f"{p:.2g}"),
            "significant": bool(p < CHI2_ALPHA), "low_expected": bool((expected < 5).any())}


def _collapse_bands(code, key, cells):
    """Small samples: merge neighbouring answer bands with a FIXED, data-independent rule (5 bands -> low/middle/high,
    4 -> low/high, 2-3 unchanged) so each bar has enough people to be reported at k. k itself is not lowered."""
    levels = list(range(len(C.ORDER[code]))) if code in C.ORDER else [1, 2, 3, 4, 5]
    m = len(levels)
    groups = {5: [[0, 1], [2], [3, 4]], 4: [[0, 1], [2, 3]]}.get(m, [[i] for i in range(m)])
    pos = {v: i for i, v in enumerate(levels)}
    out = []
    for g in groups:
        members = [c for c in cells if pos[c["_o"][0]] in g]
        first, last = levels[g[0]], levels[g[-1]]
        a, b = C.label_of(code, first), C.label_of(code, last)
        label = a if first == last else (f"{first}\u2013{b}" if b.endswith("/5") else f"{a} / {b}")
        out.append({"labels": {key: label}, "n": sum(c["n"] for c in members), "elevated_n": sum(c["elevated_n"] for c in members),
                    "who5_sum": sum(c["who5_sum"] for c in members), "strain_sum": sum(c["strain_sum"] for c in members), "_o": [g[0]]})
    return out


def _mining_frame(user):
    df = _frame()
    if C.MINING_SCOPED and user["scope"]:
        df = df[df["program"] == user["scope"]]
    return df, (user["scope"] if C.MINING_SCOPED else None)


def _too_small(df):
    if len(df) < C.MIN_ROWS_ML or df["risk_flag"].sum() < 20 or (len(df) - df["risk_flag"].sum()) < 20:
        return {"insufficient": True, "message": f"Not enough responses to mine reliably (need at least {C.MIN_ROWS_ML}, "
                                                 "with 20+ in each risk group)."}
    return None


@route("GET", "clusters")
def clusters(user, q, body):
    df, scope = _mining_frame(user)
    if (small := _too_small(df)):
        return small
    try:
        k = int(q["k"]) if q.get("k") else None
    except ValueError:
        raise ApiError(400, "k must be an integer")
    if k is not None and not 2 <= k <= 8:
        raise ApiError(400, "k must be between 2 and 8")
    key = ("clusters", scope, k)
    with LOCK:
        if key not in _CACHE:
            if ("D", scope) not in _CACHE:
                _CACHE[("D", scope)] = M.gower_matrix(df)
            if ("fits", scope) not in _CACHE:               # every k is fitted once; picking k is then instant
                _CACHE[("fits", scope)] = M.cluster_all(_CACHE[("D", scope)])
            fits, costs = _CACHE[("fits", scope)]
            elbow = M.elbow(costs)
            best = k if k else elbow
            if best not in fits:
                raise ApiError(400, "That number of clusters could not be fitted")
            labels = fits[best]
            ids = sorted(set(labels))
            cells = [{"labels": {"cluster": int(j)}, "n": int((labels == j).sum()),
                      "elevated_n": int(df["risk_flag"][labels == j].sum()),
                      "who5_sum": float(df["who5_index"][labels == j].sum()),
                      "strain_sum": float(df["digital_strain"][labels == j].sum())} for j in ids]
            desc, prof, out = M.describe_clusters(df, labels), M.cluster_profile(df, labels), []
            for j, c, raw in zip(ids, P.suppress_cells(cells), cells):
                if c["suppressed"]:
                    out.append({"id": int(j), "suppressed": True, "message": c["message"]})
                else:
                    out.append({"id": int(j), "suppressed": False, "n": c["n"], "pct": round(100 * raw["n"] / len(df)),
                                "elevated_pct": c["elevated_pct"], "avg_who5": c["avg_who5"], "avg_digital_strain": c["avg_digital_strain"], "profile": prof[j], **desc[j]})
            _CACHE[key] = {"k": int(best), "elbow_k": int(elbow), "k_costs": {int(a): round(b, 1) for a, b in costs.items()},
                           "clusters": out, "method": "k-medoids (PAM: BUILD + SWAP) on Gower distance over the 20 behaviour questions; "
                                                       "k chosen at the elbow of the absolute-error criterion E",
                           "n": len(df)}
            _CACHE[key]["kmeans"] = I.kmeans_compare(df, _CACHE[("D", scope)], int(best), labels)
            _CACHE[key]["takeaways"] = N.clusters(_CACHE[key])
    return _CACHE[key]


@route("GET", "classification")
def classification(user, q, body):
    df, scope = _mining_frame(user)
    if (small := _too_small(df)):
        return small
    with LOCK:
        if ("clf", scope) not in _CACHE:
            res = M.classify(df)
            best = max(m["f1"] for m in res["models"])
            res["tree_rules"] = I.tree_rules(res["tree"])              # coverage from exact leaf sizes (only % leaves the server)
            res["tree"] = _round_tree(res["tree"])
            res["confusion"] = {k_: P.round_count(v) for k_, v in res["confusion"].items()}   # model counts rounded like every count
            res["quality"] = "weak" if best < .5 else "moderate" if best < .7 else "good"          # by the best F1 score
            res["n"] = len(df)
            res["limitations"] = ("A cohort-level screening model on banded survey answers. It does not diagnose, "
                                  "does not apply to any individual student, and must not be the sole basis for any decision.")
            res["takeaways"] = N.classification(res)
            _CACHE[("clf", scope)] = res
    return _CACHE[("clf", scope)]


def _round_tree(node):
    """Node sizes are shown rounded to 5, like every other group size; a node under k would be hidden (min_samples_leaf keeps them above it)."""
    n = node["n"]
    node["n"] = P.round_count(n) if n >= C.K else None
    if not node["leaf"]:
        node["left"], node["right"] = _round_tree(node["left"]), _round_tree(node["right"])
    return node


@route("GET", "drill")
def drill(user, q, body):
    """One group, opened from a chart: its headline numbers and the answers that set it apart from everyone in scope.
    Every number passes the same suppression and rounding as the rest of the dashboard."""
    asked = [k for k in C.FILTERABLE + C.DERIVED if q.get(k)]
    if not asked or len(asked) > 4:
        raise ApiError(400, "Choose between 1 and 4 group fields")
    keys = [k for k in asked if not (k == "program" and user["scope"])]          # a coordinator's program is fixed by the server
    if user["scope"] and not keys:
        keys = ["program"]
    where, params = _where(user, q)
    cell_pub, cell_raw = _public(user, [], q)
    labels = {k: (user["scope"] if k == "program" and user["scope"] else q[k]) for k in keys}
    if cell_pub[0]["suppressed"]:
        out = {"suppressed": True, "labels": labels, "message": P.HIDDEN_MESSAGE}
        out["takeaways"] = N.drill(out)
        return out
    allq = {k: q[k] for k in q if k not in asked}                  # same context (other filters, role scope) without the group itself
    all_where, all_params = _where(user, allq)
    con = db()
    diffs = []
    for code in C.BEHAVIOUR:
        col = code.lower()
        g = dict(con.execute(f"SELECT {col}, COUNT(*) FROM v_response{where} GROUP BY {col}", params).fetchall())
        a = dict(con.execute(f"SELECT {col}, COUNT(*) FROM v_response{all_where} GROUP BY {col}", all_params).fetchall())
        gn, an = sum(g.values()) or 1, sum(a.values()) or 1
        for v, c in g.items():
            if c < max(C.K, 10):                                    # a band needs real weight in the group before it is mentioned
                continue
            gp, ap = 100 * c / gn, 100 * a.get(v, 0) / an
            if gp - ap >= 10:
                diffs.append({"question": C.SHORT[code], "domain": C.DOMAIN[code], "band": C.label_of(code, v), "group_pct": round(gp), "overall_pct": round(ap), "_d": gp - ap})
    total = con.execute(f"SELECT COUNT(*), SUM(risk_flag) FROM v_response{all_where}", all_params).fetchone()
    con.close()
    diffs.sort(key=lambda x: -x["_d"])
    for x in diffs:
        x.pop("_d")
    g = cell_pub[0]
    out = {"suppressed": False, "labels": labels,
           "group": {"n": g["n"], "elevated_pct": g["elevated_pct"], "avg_who5": g["avg_who5"], "avg_digital_strain": g["avg_digital_strain"]},
           "overall_pct": round(100 * (total[1] or 0) / (total[0] or 1)), "differences": diffs[:5]}
    out["takeaways"] = N.drill({**out, "overall_n": total[0]})          # exact size is used for the noise check only; it is never returned
    return out


def _num(q, name, default, lo, hi):
    try:
        v = float(q.get(name, default))
    except ValueError:
        raise ApiError(400, f"{name.replace('min_', 'minimum_').replace('_', ' ').capitalize()} must be a number")
    if not lo <= v <= hi:
        raise ApiError(400, f"{name.replace('min_', 'minimum_').replace('_', ' ').capitalize()} must be between {lo:g} and {hi:g}")
    return v


@route("GET", "rules")
def rules(user, q, body):
    df, scope = _mining_frame(user)
    if (small := _too_small(df)):
        return small
    n = len(df)
    default_ms = round(max(0.03, 10 / n), 3)             # at least ~10 students behind a rule; 3% on a large sample
    ms, mc, ml = _num(q, "min_support", default_ms, .005, .5), _num(q, "min_confidence", .55, .3, 1), _num(q, "min_lift", 1.2, 1, 5)
    algo = q.get("algorithm", "fpgrowth")
    if algo not in ("fpgrowth", "apriori"):
        raise ApiError(400, "algorithm must be fpgrowth or apriori")
    key = ("rules", scope, ms, mc, ml, algo)
    with LOCK:
        if key not in _CACHE:
            if ("T", scope) not in _CACHE:
                _CACHE[("T", scope)] = M.transactions(df)
            T = _CACHE[("T", scope)]
            res, freq = M.risk_rules(T, algo, ms, mc, ml, limit=10 ** 6)
            other = "apriori" if algo == "fpgrowth" else "fpgrowth"
            res2, freq2 = M.risk_rules(T, other, ms, mc, ml, limit=10 ** 6)
            for r in res["rules"]:
                r["n"] = P.round_count(r["n"])                    # like every group size shown: rounded to 5
            res["compare"] = {"other_algorithm": other, "other_runtime_ms": res2["runtime_ms"], "identical_itemsets": freq == freq2}
            res["n"] = n
            res["effective"] = {"min_support": ms, "min_confidence": mc, "min_lift": ml, "default_min_support": default_ms}
            _CACHE[key] = res
    res = dict(_CACHE[key])
    res["rules"] = res["rules"][:40]
    res["takeaways"] = N.rules(res)
    return res


# ------------------------------------------------------------------ data & schema, analysis lab, how it works
@route("GET", "schema")
def schema(user, q, body):
    """The warehouse as built: tables, relationships, row counts, data dictionary and the load log of the active dataset."""
    con, a = db(), _active()
    exact = user["role"] == "admin"
    cnt = lambda t, w="": con.execute(f"SELECT COUNT(*) FROM {t}{w}").fetchone()[0]
    fact_n = cnt("fact_response", f" WHERE dataset_id={int(a['dataset_id'])}")
    dims = {"dim_program": ("program_group", "faculty"), "dim_year": ("study_year", "year_order", "stage"),
            "dim_residence": ("residence_type",), "dim_demographic": ("gender",)}
    keys = {"dim_program": "program_key", "dim_year": "year_key", "dim_residence": "residence_key", "dim_demographic": "demographic_key"}
    tables = [{"name": "fact_response", "kind": "fact", "rows": fact_n if exact else P.round_count(fact_n), "approx": not exact,
               "grain": "one anonymous survey response",
               "columns": [{"name": "response_key", "type": "INTEGER", "role": "PK"}, {"name": "dataset_id", "type": "INTEGER", "role": "FK"}] +
                          [{"name": keys[d], "type": "INTEGER", "role": "FK"} for d in dims] +
                          [{"name": "q5 \u2026 q24", "type": "INTEGER", "role": "band codes"},
                           {"name": "who5_index", "type": "INTEGER", "role": "measure (avg)"},
                           {"name": "digital_strain", "type": "INTEGER", "role": "measure (avg)"},
                           {"name": "risk_flag", "type": "INTEGER", "role": "measure (sum)"},
                           {"name": "who5_raw", "type": "INTEGER", "role": "measure (avg)"}]}]
    used = lambda k: con.execute(f"SELECT COUNT(DISTINCT {k}) FROM fact_response WHERE dataset_id=?", (a["dataset_id"],)).fetchone()[0]
    for t, cols in dims.items():                        # members the ACTIVE dataset uses, so counts match its filters
        tables.append({"name": t, "kind": "dimension", "rows": used(keys[t]), "columns": [{"name": keys[t], "type": "INTEGER", "role": "PK"}] + [{"name": c, "type": "TEXT/INT", "role": ""} for c in cols]})
    tables.append({"name": "dim_band", "kind": "lookup", "rows": cnt("dim_band"), "columns": [{"name": "attribute, code", "type": "TEXT, INT", "role": "PK"}, {"name": "label", "type": "TEXT", "role": ""}]})
    tables.append({"name": "datasets", "kind": "dimension", "rows": cnt("datasets"), "columns": [{"name": "dataset_id", "type": "INTEGER", "role": "PK"}, {"name": "round_label, provenance", "type": "TEXT", "role": "label"}, {"name": "report_json", "type": "TEXT", "role": "load log"}]})
    view = con.execute("SELECT sql FROM sqlite_master WHERE name='v_response'").fetchone()[0]
    rep = json.loads(con.execute("SELECT report_json FROM datasets WHERE dataset_id=?", (a["dataset_id"],)).fetchone()[0] or "{}")
    con.close()
    dictionary = []
    for code in ["Q1", "Q2", "Q3", "Q4"] + C.BEHAVIOUR:
        if code in C.NOMINAL or code == "Q1":
            name = {"Q1": "Year of study", "Q2": "Program", "Q3": "Residence", "Q4": "Gender"}[code]
            dictionary.append({"code": code, "name": name, "domain": "Context", "type": "ordinal" if code == "Q1" else "nominal", "column": C.sql_column({"Q1": "year", "Q2": "program", "Q3": "residence", "Q4": "gender"}[code]),
                               "levels": C.ORDER["Q1"] if code == "Q1" else [], "role": "quasi-identifier (never filtered below k)"})
        else:
            lv = C.ORDER[code] if code in C.ORDER else ["1", "2", "3", "4", "5"]
            dictionary.append({"code": code, "name": C.SHORT[code], "domain": C.DOMAIN[code], "type": "binary" if len(lv) == 2 else ("1\u20135 scale" if code in C.SCALE_1_5 else "ordinal"),
                               "column": code.lower(), "levels": lv, "role": "predictor and mining feature"})
    derived = [{"name": "who5_raw", "formula": "W1 + W2 + W3 + W4 + W5 (each 0\u20135)", "range": "0\u201325"},
               {"name": "who5_index", "formula": "who5_raw \u00d7 4", "range": "0\u2013100"},
               {"name": "risk_flag", "formula": f"1 if who5_index < {C.RISK_CUTOFF} else 0", "range": "0 / 1"},
               {"name": "digital_strain", "formula": "Q21 + Q22 + Q23 + Q24", "range": "4\u201320"}]
    n_in, n_ok = rep.get("rows_in"), rep.get("rows_ok")
    steps = [{"step": "Read", "what": "Read the CSV (any common delimiter, UTF-8 or BOM). All values are read as text, so a real answer \u201cNone\u201d is not mistaken for blank.", "rows": n_in},
             {"step": "Match columns", "what": "Columns are found by their Q/W code, so rewording a question does not break the load. Anything else (such as a timestamp) is ignored and never stored.",
              "rows": None, "note": ("Ignored: " + ", ".join(rep.get("ignored_columns", []))) if rep.get("ignored_columns") else "No extra columns"},
             {"step": "Consent and duplicates", "what": "Rows without consent are dropped. Duplicate respondent codes are dropped. The code itself is never stored.", "rows": None},
             {"step": "Clean", "what": "Labels are matched ignoring case and spacing; text answers to the WHO-5 grid become numbers; nominal answers that differ only by case are merged.", "rows": None},
             {"step": "Check", "what": f"Rows with over 30% missing answers or an incomplete WHO-5 are dropped. A question over {int(C.MAX_MISSING_COL * 100)}% blank rejects the whole file. Small gaps are filled with the most common answer.", "rows": None,
              "note": ("Missing before filling: " + ", ".join(f"{k} ({v})" for k, v in rep.get("missing_by_column", {}).items())) if rep.get("missing_by_column") else "No gaps to fill"},
             {"step": "Derive", "what": "Computes the WHO-5 score, the elevated-risk flag and the digital strain score.", "rows": None},
             {"step": "Load", "what": "Rows are shuffled so order cannot be traced back, then written to the star schema in one transaction: it fully succeeds or changes nothing.", "rows": n_ok}]
    hierarchy = {"faculty": {}, "stage": {}}
    for p in _options()["program"]:
        hierarchy["faculty"].setdefault(C.faculty_of(p), []).append(p)
    for yv in _options()["year"]:
        hierarchy["stage"].setdefault(C.STAGE_MAP.get(yv, yv), []).append(yv)
    for r in dictionary:
        r["attr_type"] = {"Q2": "nominal", "Q3": "nominal", "Q4": "nominal"}.get(r["code"]) or ("binary (symmetric)" if r["type"] == "binary" else "ordinal")
    for r in derived:
        r["attr_type"] = {"risk_flag": "binary (asymmetric: the 1s matter)"}.get(r["name"], "numeric (interval)")
    with LOCK:
        if ("stats", a["dataset_id"]) not in _CACHE:
            _CACHE[("stats", a["dataset_id"])] = I.descriptive(_frame())
    return {**_provenance(), "tables": tables, "dictionary": dictionary, "stats": _CACHE[("stats", a["dataset_id"])], "derived": derived, "steps": steps,
            "rows_in": n_in, "rows_ok": n_ok, "warnings": rep.get("warnings", []), "view_sql": view, "hierarchy": hierarchy,
            "exact_counts": exact, "k": C.K}


@route("GET", "lab")
def lab(user, q, body):
    df, scope = _mining_frame(user)
    if (small := _too_small(df)):
        return small
    with LOCK:
        if ("lab", scope) not in _CACHE:
            res = {"correlation": I.correlation(df), "dendrogram": I.dendrogram(df), "n": len(df),
                   "chi_square": I.chi_square_table(df), "regression": I.regression(df)}
            res["takeaways"] = N.lab(res)
            _CACHE[("lab", scope)] = res
    return _CACHE[("lab", scope)]


@route("GET", "workings")
def workings(user, q, body):
    """Process views built from the real data: the FP-tree, Apriori's pruning funnel, k-medoids convergence."""
    df, scope = _mining_frame(user)
    if (small := _too_small(df)):
        return small
    with LOCK:
        if ("workings", scope) not in _CACHE:
            if ("T", scope) not in _CACHE:
                _CACHE[("T", scope)] = M.transactions(df)
            if ("D", scope) not in _CACHE:
                _CACHE[("D", scope)] = M.gower_matrix(df)
            T, D = _CACHE[("T", scope)], _CACHE[("D", scope)]
            n = len(df)
            min_count = max(C.K, math.ceil(max(0.03, 10 / n) * n))
            _CACHE[("workings", scope)] = {"n": P.round_count(n), "fp": I.fp_view(T), "apriori": I.apriori_levels(T, min_count),
                                           "kmedoids": {"k": 3, "cost": I.kmedoids_trace(D, 3)}, "gower": I.gower_example(), "privacy": I.privacy_demo(),
                                           "id3": I.id3_root(df), "nb": I.nb_example(df), "chi_example": I.chi_square_example(df),
                                           "stats": I.descriptive(df), "regression": I.regression(df), "dbscan": I.dbscan_demo(D), "svmnn": I.svm_nn_demo(df),
                                           "corr_pair": {"a": "Sleep", "b": "Phone after midnight", "pearson": round(float(df["q10"].corr(df["q20"])), 3)}}
    return _CACHE[("workings", scope)]


@route("GET", "privacy")
def privacy(user, q, body):
    return {**_provenance(), "k": C.K, "homogeneity": "any size",
            "quasi_identifiers": [{"key": k, "label": C.DIMENSIONS[k][1]} for k in C.QUASI_IDENTIFIERS],
            "coverage": P.coverage(_frame()),
            "rules": ["Groups with fewer than k respondents show no numbers at all (not even the count).",
                      "Groups of any size where everyone has the same outcome (0% or 100% low well-being) are hidden too, since that would reveal each member's status.",
                      "If only one cell of a breakdown is hidden, the smallest other cell is hidden as well, so it cannot be recovered by subtraction. In two- and three-way tables this is checked for every row and every column, because their totals are shown elsewhere.",
                      f"Every group size and count shown (including rule and model counts) is rounded to a multiple of {C.COUNT_ROUND} and group percentages are whole numbers, so subtracting numbers from different queries gives an approximate, not exact, answer. Mining summaries over the whole dataset (rule support, model scores) are shown to one or two decimals; they always cover at least 10 students.",
                      f"Queries are logged and limited to {C.RATE_LIMIT_QUERIES} per {C.RATE_WINDOW_S // 60} minutes per user.",
                      "Mining output is built from groups of at least k respondents; no individual is ever plotted or listed."],
            "limits": ["k-anonymity reduces re-identification risk; it does not make data anonymous or protect against linkage with outside data.",
                       "Rounding and rate limits make reconstruction by comparing many queries harder, not impossible: a determined user with many queries can still narrow a small group down. Treat access to this tool as access to sensitive data.",
                       "Anonymisation (no names/IDs collected), aggregation, k-anonymity and access control are separate measures; all four are used.",
                       "WHO-5 is a screening indicator, not a diagnosis."]}


def _load(source, provenance, round_label):
    """Validate and load a dataset. Validation happens before anything is touched, so a bad file
    leaves the current dataset exactly as it was."""
    with LOCK:
        try:
            report = etl.load(csv_path=source, provenance=provenance, round_label=round_label)
        except etl.ValidationError as e:
            raise ApiError(400, "The file could not be loaded. Nothing was changed.", e.report["errors"])
        reset()
        moved = auth.ensure_scopes(_active()["provenance"], _options()["program"])
    return report, moved


@route("POST", "admin/upload", roles=("admin",))
def upload(user, q, body):
    if not isinstance(body, dict) or not isinstance(body.get("csv"), str) or not body["csv"].strip():
        raise ApiError(400, "No file content received")
    if len(body["csv"]) > C.MAX_UPLOAD_BYTES:
        raise ApiError(413, "File is too large (limit 10 MB)")
    name = str(body.get("filename") or "")[:120]
    if not name.lower().endswith(".csv"):
        raise ApiError(400, "Please choose a .csv file")
    prov = body.get("provenance")
    if prov not in ("synthetic", "real"):
        raise ApiError(400, "Choose whether this is synthetic or real data")
    label = str(body.get("round_label") or "").strip()[:40] or ("Real-R1" if prov == "real" else "Synthetic-R1")
    report, moved = _load(io.StringIO(body["csv"]), prov, label)
    auth.audit(user["email"], "dataset_upload", f"{name}: {report['rows_ok']} rows, {prov}, {label}")   # never the file contents
    return {"report": report, "provenance": prov, "round_label": label, "dataset_id": report["dataset_id"], "scope_changes": moved,
            "datasets": etl.list_datasets()}


@route("POST", "admin/reload", roles=("admin",))
def reload_data(user, q, body):
    report, moved = _load(C.DATA_FILE, None, None)
    auth.audit(user["email"], "dataset_reload", f"{report.get('rows_ok')} rows")
    return {"report": report, "scope_changes": moved}


@route("GET", "admin/audit", roles=("admin",))
def audit_log(user, q, body):
    con = db()
    rows = con.execute("SELECT ts, actor, action, detail FROM audit_log ORDER BY id DESC LIMIT 50").fetchall()
    con.close()
    return {"events": [{"ts": r[0], "actor": r[1], "action": r[2], "detail": r[3]} for r in rows]}


def _int_id(body):
    try:
        return int(body["dataset_id"])
    except (TypeError, ValueError, KeyError):
        raise ApiError(400, "dataset_id is required")


def _after_dataset_change(user, action, detail):
    with LOCK:
        reset()
        moved = auth.ensure_scopes(_active()["provenance"], _options()["program"])
    auth.audit(user["email"], action, detail)
    return {"datasets": etl.list_datasets(), "scope_changes": moved, **_provenance()}


@route("GET", "admin/datasets", roles=("admin",))
def datasets(user, q, body):
    return {"datasets": etl.list_datasets()}


@route("POST", "admin/dataset/activate", roles=("admin",))
def dataset_activate(user, q, body):
    did = _int_id(body or {})
    if not etl.set_active(did):
        raise ApiError(404, "No such dataset")
    return _after_dataset_change(user, "dataset_activated", f"dataset {did}")


@route("POST", "admin/dataset/delete", roles=("admin",))
def dataset_delete(user, q, body):
    did = _int_id(body or {})
    res = etl.delete_dataset(did)
    if res == "missing":
        raise ApiError(404, "No such dataset")
    if res == "last":
        raise ApiError(400, "You cannot delete the only dataset. Upload another one first.")
    return _after_dataset_change(user, "dataset_deleted", f"dataset {did}")


@route("GET", "admin/queries", roles=("admin",))
def query_overview(user, q, body):
    return {"users": auth.query_summary(), "limit": C.RATE_LIMIT_QUERIES, "window_s": C.RATE_WINDOW_S}


@route("POST", "account/password")
def account_password(user, q, body):
    if user.get("demo"):
        raise ApiError(403, "The shared demo account cannot be changed.")
    if not isinstance(body, dict) or not isinstance(body.get("old_password"), str) or not isinstance(body.get("new_password"), str):
        raise ApiError(400, "old_password and new_password are required")
    try:
        token = auth.change_password(user["email"], body["old_password"], body["new_password"])
    except PermissionError:
        raise ApiError(400, "The current password is not correct")
    except ValueError as e:
        raise ApiError(400, str(e))
    return {"token": token}


# ------------------------------------------------------------------ dispatcher
def _np(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


def handle(method, path, query=None, body=None, auth_header=None):
    """-> (status, json-safe payload). Never raises."""
    method, path, query = method.upper(), path.strip("/"), dict(query or {})
    try:
        entry = ROUTES.get((method, path))
        if entry is None:
            known = any(p == path for (_, p) in ROUTES)
            raise ApiError(405 if known else 404, "Method not allowed" if known else "Not found")
        fn, roles, public = entry
        user = None
        if not public:
            user = auth.verify(auth_header)
            if user is None:
                raise ApiError(401, "Sign in required")
            if roles and user["role"] not in roles:
                auth.audit(user["email"], "forbidden", path)
                raise ApiError(403, "You do not have access to this resource")
            if user["role"] == "academic_coordinator":              # scope is resolved server-side for the ACTIVE dataset
                prov = _active()["provenance"]
                user["scope"] = auth.scope_for(user["email"], prov)
                if user["scope"] is None:
                    auth.ensure_scopes(prov, _options()["program"])
                    user["scope"] = auth.scope_for(user["email"], prov)
            if path in LOGGED:                                      # cohort queries are rate-limited and recorded
                try:
                    auth.rate_check(user["email"])
                except RuntimeError:
                    raise ApiError(429, "Too many queries in a short time. Please wait a few minutes.")
                auth.log_query(user["email"], path, query)
        payload = fn(user, query, body)
        return 200, json.loads(json.dumps(payload, default=_np))
    except ApiError as e:
        err = {"status": e.status, "message": e.message}
        if e.details:
            err["details"] = e.details
        return e.status, {"error": err}
    except Exception:                                  # never leak internals to the client
        log.exception("unhandled error on %s %s", method, path)
        return 500, {"error": {"status": 500, "message": "Something went wrong on the server."}}

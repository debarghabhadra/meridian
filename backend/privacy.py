"""Server-side privacy rules. Every cohort number that leaves the server passes through here.

What this does:
  1. k-anonymity style suppression: a group with n < k shows NO numbers (not even n).
  2. Homogeneity guard (2-diversity on the outcome): a group of ANY size whose members all share the same outcome
     (0% or 100% elevated) would reveal each member's status to anyone who knows they belong to it, so it is hidden too.
  3. Complementary suppression: if exactly one cell of a line is hidden, the public total of that line would let
     anyone subtract it back out, so the smallest other cell in the line is hidden as well. For a one-way breakdown
     the line is the whole list; for a two- or three-way table it is every row, every column (and every fibre), because
     each of their totals is published elsewhere (e.g. the Overview's by-program and by-year charts). Repeated until
     no line has exactly one hidden cell.
  4. Rounding: every group size that is shown is rounded to a multiple of COUNT_ROUND (5) and percentages are
     whole numbers. Suppression decisions use the exact counts, which never leave the server. Without this,
     differencing a few queries (a total minus its shown parts) recovers a hidden cell exactly - measured in
     tests/test_privacy_attack.py. With it, the recovered number carries the rounding error of every term.
     This reduces that risk; it does not remove it (see the README).

What this does NOT do: k-anonymity is not anonymity. It lowers re-identification risk for the
listed quasi-identifiers; it does not protect against linkage with outside data. Access control,
aggregation and anonymisation are separate measures.
"""
import math
from itertools import combinations

from . import config as C

HIDDEN_MESSAGE = "Not shown - small group, suppressed to protect privacy."


def round_count(n, base=None):
    """Nearest multiple of `base` (halves round up). Zero stays zero."""
    base = base or C.COUNT_ROUND
    return int(base * math.floor(n / base + 0.5))


def _hidden(labels):
    # Deliberately no numbers and no reason code: the *kind* of suppression is itself information.
    return {"labels": labels, "suppressed": True, "message": HIDDEN_MESSAGE}


def _shown(cell):
    n = cell["n"]                                    # exact: used for the arithmetic only, never returned
    return {"labels": cell["labels"], "suppressed": False, "n": round_count(n),
            "elevated_pct": int(round(100.0 * cell["elevated_n"] / n)),
            "avg_who5": int(round(cell["who5_sum"] / n)),
            "avg_digital_strain": round(cell["strain_sum"] / n, 1)}


def suppress_cells(cells, k=None, homogeneity=True):
    """cells: [{labels, n, elevated_n, who5_sum, strain_sum}] -> public cells (same order)."""
    k = C.K if k is None else k
    out = []
    for c in cells:
        n, e = c["n"], c["elevated_n"]
        small = n < k
        homogeneous = homogeneity and e in (0, n)
        out.append(_hidden(c["labels"]) if (small or homogeneous) else _shown(c))
    for i in _complementary(cells, [o["suppressed"] for o in out]):
        out[i] = _hidden(cells[i]["labels"])
    return out


def _lines(cells):
    """Index groups whose total is public: the whole list, plus for multi-way tables every row / column / fibre
    (cells that agree on all dimensions but one)."""
    groups = [list(range(len(cells)))]
    keys = list(cells[0]["labels"]) if cells else []
    if len(keys) >= 2:
        for free in keys:
            by = {}
            for i, c in enumerate(cells):
                by.setdefault(tuple(c["labels"][x] for x in keys if x != free), []).append(i)
            groups += list(by.values())
    return groups


def _complementary(cells, hidden):
    """Indices that must ALSO be hidden so that no public line total has exactly one hidden member."""
    hidden, extra, changed = list(hidden), [], True
    while changed:
        changed = False
        for g in _lines(cells):
            gone = [i for i in g if hidden[i]]
            rest = [(cells[i]["n"], i) for i in g if not hidden[i]]
            if len(gone) == 1 and rest:
                j = min(rest)[1]
                hidden[j], changed = True, True
                extra.append(j)
    return extra


def suppress_counts(cells, k=None):
    """Plain counts (e.g. histogram bins): [{label, n}] -> same, hiding 0 < n < k and applying the same
    complementary rule. An empty bin (n = 0) discloses nobody and stays visible."""
    k = C.K if k is None else k
    out = [{"label": c["label"], "suppressed": True} if 0 < c["n"] < k else dict(c, n=round_count(c["n"]), suppressed=False) for c in cells]
    hidden = [i for i, o in enumerate(out) if o["suppressed"]]
    rest = [(cells[i]["n"], i) for i in range(len(cells)) if i not in hidden and cells[i]["n"] > 0]
    if len(hidden) == 1 and rest:
        j = min(rest)[1]
        out[j] = {"label": cells[j]["label"], "suppressed": True}
    return out


def coverage(df, keys=None, k=None):
    """For every combination of quasi-identifiers: how many cells / respondents are reportable.
    Shows how fast detail destroys reportability - the core privacy/utility trade-off."""
    k = C.K if k is None else k
    keys = keys or C.QUASI_IDENTIFIERS
    cols = {"program": "program", "year": "year", "residence": "residence", "gender": "gender"}
    rows, total = [], len(df)
    for r in range(1, len(keys) + 1):
        for combo in combinations(keys, r):
            sizes = df.groupby([cols[c] for c in combo], observed=True).size()
            rows.append({"dimensions": list(combo), "cells": int(len(sizes)),
                         "suppressed_cells": int((sizes < k).sum()),
                         "respondents_reportable_pct": round(100.0 * sizes[sizes >= k].sum() / total, 1)})
    return rows

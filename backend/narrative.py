"""Plain-language summaries of the mined results.

How it works: fixed sentence templates filled from numbers the server has ALREADY suppressed, rounded and
validated. No AI model is involved, so every sentence can be traced to a number, nothing is invented, nothing
leaves the server, and it works offline.

Rules the writer follows:
  * It only reads public (post-suppression) cells. A hidden group is never named, counted or hinted at.
  * It describes association, never cause ("go with", "are more common among"), and never an individual.
  * It says "no clear pattern" when the evidence does not support one: small groups, or gaps a chi-square test
    does not find significant at the 5% level.
  * Percentages are whole numbers; "x in 10" phrasing rounds to the nearest whole person.
"""
ALPHA = 0.05                # significance level of the chi-square tests
MIN_COMPARE_N = 10          # shown (rounded) group size needed before two groups are compared


def in10(pct):
    """'4 in 10' from a percentage."""
    return f"{int(round(pct / 10))} in 10"


def _within_noise(a, b):
    """True when a chi-square test of independence on the 2x2 table (group x low / not low well-being) is NOT significant
    at the 5% level, i.e. the gap between the two shown groups could be chance."""
    from scipy.stats import chi2_contingency
    n1, n2 = max(a["n"], 1), max(b["n"], 1)
    e1, e2 = round(a["elevated_pct"] / 100 * n1), round(b["elevated_pct"] / 100 * n2)
    tab = [[e1, n1 - e1], [e2, n2 - e2]]
    if min(e1 + e2, n1 + n2 - e1 - e2) == 0:
        return True
    return chi2_contingency(tab, correction=False)[1] >= ALPHA


def _usable(cells):
    return [c for c in cells if not c.get("suppressed") and c.get("n", 0) >= MIN_COMPARE_N]


def _extremes(cells, key):
    """Highest and lowest usable group by low-well-being share, or None if fewer than two can be compared."""
    use = _usable(cells)
    if len(use) < 2:
        return None
    hi, lo = max(use, key=lambda c: c["elevated_pct"]), min(use, key=lambda c: c["elevated_pct"])
    if hi is lo:
        return None
    return hi, lo, _within_noise(hi, lo)


def _name(cell, key):
    label = str(cell["labels"][key])
    if len(label) == 3 and label[1:] == "/5" and label[0].isdigit():
        return f"rated it {label[0]} out of 5"
    return label


# ------------------------------------------------------------------------------------------------ pages
def overview(d):
    if d.get("suppressed"):
        return ["This selection covers too few students to report, so no figures are shown."]
    k, out = d["kpis"], []
    n = k["responses"]
    n_txt = f"{'' if k.get('responses_exact') else 'roughly '}{n} students"
    out.append(f"Of the {n_txt} in this view, about {in10(k['elevated_pct'])} ({k['elevated_pct']}%) have a low well-being score "
               f"(below 50 out of 100 on the WHO-5 well-being questionnaire).")
    for cells, key, what in ((d["by_year"], "year", "year of study"), (d["by_program"], "program", "program")):
        ex = _extremes(cells, key)
        if ex is None:
            continue
        hi, lo, noise = ex
        if noise:
            out.append(f"By {what}, the groups look alike: the gap between the highest ({hi['elevated_pct']}%) and the lowest ({lo['elevated_pct']}%) "
                       f"is small enough to be chance with this many students.")
        else:
            out.append(f"By {what}, the share is highest for {_name(hi, key)} ({hi['elevated_pct']}%) and lowest for {_name(lo, key)} ({lo['elevated_pct']}%).")
    g = d.get("grain", {})
    if g and not g.get("finest"):
        out.append(f"The sample is small, so groups are shown more broadly: only {g['finest_coverage_pct']}% of students sit in program-by-year groups big enough to report.")
    out.append("This describes groups, not individuals, and is a screening indicator, not a diagnosis.")
    return out


def _phrase(cell, key):
    name = _name(cell, key)
    return name if name.startswith("rated") else "answered \u201c" + name + "\u201d"


def top_gaps(d, limit=6):
    """Questions ranked by the gap between their highest and lowest answer group (low-well-being share).
    `strong` is the question's chi-square test (answer bands x risk) at the 5% level."""
    ranked = []
    for f in d["features"]:
        ex = _extremes(f["cells"], f["key"])
        if ex:
            hi, lo, noise = ex
            chi = f.get("chi2")
            ranked.append({"key": f["key"], "label": f["label"], "domain": f["domain"], "gap": hi["elevated_pct"] - lo["elevated_pct"],
                           "strong": chi["significant"] if chi else not noise, "chi2": chi,
                           "hi": {"band": str(hi["labels"][f["key"]]), "pct": hi["elevated_pct"], "phrase": _phrase(hi, f["key"])},
                           "lo": {"band": str(lo["labels"][f["key"]]), "pct": lo["elevated_pct"], "phrase": _phrase(lo, f["key"])}})
    ranked.sort(key=lambda r: -r["gap"])
    return ranked[:limit] if limit else ranked


def factors(d):
    if d.get("suppressed"):
        return []
    ranked = top_gaps(d, 0)
    real = [r for r in ranked if r["strong"]]
    out = []
    if not real:
        out.append("No single question stands out: for every question, the differences between answer groups are small enough to be chance with this many students "
                   "(chi-square test at the 5% level).")
    else:
        out.append(f"{len(real)} of {len(ranked)} comparable questions are linked to low well-being beyond chance (chi-square test at the 5% level). The biggest gaps are:")
        for r in real[:3]:
            out.append(f"{r['label']}: {r['hi']['pct']}% of students who {r['hi']['phrase']} have a low well-being score, "
                       f"against {r['lo']['pct']}% of those who {r['lo']['phrase']}.")
    out.append("These are links, not causes: a habit that goes with low well-being may be a symptom, a cause, or neither.")
    return out


def clusters(d):
    if d.get("insufficient"):
        return [d["message"]]
    shown = [c for c in d["clusters"] if not c.get("suppressed")]
    out = [f"Students' answers fall into {d['k']} broad patterns of habits"
           + (" (the elbow of the absolute-error curve)." if d["k"] == d.get("elbow_k") else ".")
           + " Treat them as a description of this group of students, not as types of student."]
    if len(shown) >= 2:
        hi = max(shown, key=lambda c: c["elevated_pct"])
        lo = min(shown, key=lambda c: c["elevated_pct"])
        if hi["elevated_pct"] - lo["elevated_pct"] >= 10:
            out.append(f"Cluster {hi['id'] + 1} ({hi['pct']}% of students) has the highest share with a low well-being score ({hi['elevated_pct']}%). "
                       f"Its most distinctive answers: {hi['label']}.")
        else:
            out.append("Low well-being is about equally common in every pattern, so the habits that define the patterns do not separate students by well-being.")
    return out


def classification(d):
    if d.get("insufficient"):
        return [d["message"]]
    best = next(m for m in d["models"] if m["name"] == d["active"])
    out = [{"good": "The 20 lifestyle and study questions carry a usable signal about who has a low well-being score.",
            "moderate": "The 20 lifestyle and study questions carry a moderate signal about who has a low well-being score.",
            "weak": "The 20 lifestyle and study questions carry only a weak signal about who has a low well-being score."}[d["quality"]]
           + f" The best model by F1 score is {best['name']} (F1 {best['f1']}, accuracy {round(best['accuracy'] * 100)}%)."]
    c = d["confusion"]
    flagged, actual = c["tp"] + c["fp"], c["tp"] + c["fn"]
    if flagged and actual:
        out.append(f"If the model flagged 10 students as likely to have low well-being, about {round(10 * c['tp'] / flagged)} of them would truly be (precision), "
                   f"and it would catch about {round(10 * c['tp'] / actual)} of every 10 who are (recall).")
    out.append("This is a group-level screening exercise. It does not diagnose and must never be used to judge an individual student.")
    return out


def rules(d):
    if d.get("insufficient"):
        return [d["message"]]
    total = d["total_rules"]
    if total == 0:
        return ["No combination of answers passes the support, confidence and lift thresholds.",
                "Lower the thresholds to see weaker patterns, or treat this as a result: at these settings the data shows no strong pattern of this kind."]
    out = [f"{total} combinations of answers go with low well-being at these thresholds (support, confidence and lift). The strongest:"]
    for r in d["rules"][:3]:
        cond = " and ".join("“" + a.replace(" = ", ": ") + "”" for a in r["antecedent"])
        out.append(f"Students who answered {cond}: {round(r['confidence'] * 100)}% have a low well-being score, "
                   f"about {r['lift']}× the overall rate (backed by {r['n']} students).")
    out.append("A pattern here is an association found in this sample; it does not show that one thing causes the other.")
    return out


def drill(d):
    """Sentences for one group opened from a chart. Needs the group's public cell, the overall rate and the answer differences."""
    if d["suppressed"]:
        return ["This group is too small to report, so nothing is shown for it."]
    g, allp = d["group"], d["overall_pct"]
    out = [f"About {in10(g['elevated_pct'])} of the {g['n']} students in this group ({g['elevated_pct']}%) have a low well-being score, "
           f"compared with {allp}% of all students in scope."]
    gap = g["elevated_pct"] - allp
    if abs(gap) < 5:
        out.append("That is close to the overall rate.")
    elif _within_noise({"elevated_pct": g["elevated_pct"], "n": g["n"]}, {"elevated_pct": allp, "n": d["overall_n"]}):
        out.append("The difference from the overall rate is small enough to be chance with a group this size.")
    else:
        out.append(f"That is {abs(gap)} points {'higher' if gap > 0 else 'lower'} than the overall rate.")
    if d["differences"]:
        parts = [f"{x['question']}: {x['band']} ({x['group_pct']}% here, {x['overall_pct']}% overall)" for x in d["differences"][:3]]
        out.append("Compared with all students, this group more often answered: " + "; ".join(parts) + ".")
    out.append("These are group-level patterns, not statements about any individual.")
    return out


def lab(d):
    """Sentences for the analysis lab (correlation, chi-square, regression)."""
    out, c = [], d["correlation"]
    strong = [p for p in c["top_pairs"] if abs(p["r"]) >= 0.3]
    if strong:
        p = strong[0]
        out.append(f"{p['a']} and {p['b']} move together most strongly (r = {p['r']:+}), so they carry overlapping information (redundancy).")
    else:
        out.append("No two questions are strongly correlated (all |r| < 0.3), so each adds something different.")
    ws = c["top_with_score"]
    if ws:
        out.append(f"Closest link to the well-being score: {ws[0]['feature']} (r = {ws[0]['r']:+})" + ("; a correlation this small is weak." if abs(ws[0]["r"]) < 0.3 else "."))
    sig = [r for r in d["chi_square"]["rows"] if r["significant"]]
    out.append(f"{len(sig)} of {len(d['chi_square']['rows'])} questions are linked to low well-being by the chi-square test at the 5% level.")
    rg = d["regression"]
    out.append(f"Each extra point of digital strain goes with about {abs(rg['slope'])} points {'lower' if rg['slope'] < 0 else 'higher'} well-being "
               f"(r = {rg['r']}); predicting well-being from strain alone is off by about {rg['model']['mae']} points on average (MAE).")
    return out

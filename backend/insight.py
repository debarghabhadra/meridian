"""Analysis lab and "how it works" helpers. Pure functions over the mining frame / transactions.

Everything returned is aggregate. Counts shown to a user are rounded to COUNT_ROUND and any group below k is dropped
or merged, exactly like the other pages; the service layer calls these and does no further filtering.
"""
import math
from collections import Counter

import numpy as np
from scipy.cluster.hierarchy import linkage
from scipy.spatial.distance import squareform

from . import config as C
from . import mining as M
from . import privacy as P

FEATURES, NAMES = M.FEATURES, M.NAMES
DOMAINS = {"Academic": FEATURES[:5], "Life": FEATURES[5:14], "Digital": FEATURES[14:]}


# ------------------------------------------------------------------------------------------ analysis lab
def correlation(df):
    """Pearson correlation between the 20 answers (band codes) and the well-being score."""
    cols = FEATURES + ["who5_index"]
    pear = df[cols].corr(method="pearson").fillna(0.0)
    names = [NAMES[c] for c in FEATURES] + ["Well-being score"]
    M_ = [[round(float(pear.loc[a, b]), 2) for b in cols] for a in cols]
    pairs = sorted(((abs(M_[i][j]), M_[i][j], names[i], names[j]) for i in range(len(FEATURES)) for j in range(i + 1, len(FEATURES))), reverse=True)
    with_score = sorted(((abs(M_[i][-1]), M_[i][-1], names[i]) for i in range(len(FEATURES))), reverse=True)
    return {"names": names, "domains": [C.DOMAIN[c.upper()] for c in FEATURES] + ["Outcome"], "matrix": M_,
            "top_pairs": [{"a": a, "b": b, "r": r} for _, r, a, b in pairs[:5]],
            "top_with_score": [{"feature": f, "r": r} for _, r, f in with_score[:5]]}


def dendrogram(df):
    """Agglomerative (hierarchical) clustering of the QUESTIONS (not students): questions that move together join early.
    Distance = 1 - |Pearson r|, average linkage."""
    corr = df[FEATURES].corr(method="pearson").fillna(0.0).to_numpy()
    dist = 1 - np.abs(corr)
    np.fill_diagonal(dist, 0)
    Z = linkage(squareform(dist, checks=False), method="average")
    n = len(FEATURES)
    nodes = {i: {"name": NAMES[FEATURES[i]], "domain": C.DOMAIN[FEATURES[i].upper()], "h": 0.0} for i in range(n)}
    for j, (a, b, h, _) in enumerate(Z):
        nodes[n + j] = {"h": round(float(h), 3), "kids": [nodes[int(a)], nodes[int(b)]]}
    return {"tree": nodes[n + len(Z) - 1], "max_h": round(float(Z[-1][2]), 3)}


# ------------------------------------------------------------------------------------------ how it works
def fp_view(trans, k=None, top=7):
    """A real FP-tree built from this dataset's answers, trimmed to what can be shown: the `top` most common items, branches
    with fewer than max(k, 2%) students folded into "other". Header table and one conditional pattern base included."""
    k = C.K if k is None else k
    n = len(trans)
    cnt = Counter(i for t in trans for i in t)
    cand, seen = [], set()
    for i, _ in sorted(cnt.items(), key=lambda z: (-z[1], z[0])):
        q = i.split(" = ")[0]
        if not i.startswith("RISK") and q not in seen:          # one answer per question, so no two items in a tree exclude each other
            seen.add(q); cand.append(i)
    items = sorted(cand[:top - 1] + ["RISK = elevated"], key=lambda i: (-cnt[i], i))
    rank = {i: r for r, i in enumerate(items)}
    root = {"item": None, "count": n, "kids": {}}
    nodes_of = {i: 0 for i in items}
    for t in trans:
        node = root
        for i in sorted((i for i in t if i in rank), key=rank.get):
            kid = node["kids"].get(i)
            if kid is None:
                kid = node["kids"][i] = {"item": i, "count": 0, "kids": {}}
                nodes_of[i] += 1
            kid["count"] += 1
            node = kid

    def count_nodes(nd, floor):
        return 1 + sum(count_nodes(c, floor) for c in nd["kids"].values() if c["count"] >= floor)

    floor = max(k, math.ceil(0.02 * n))
    while count_nodes(root, floor) > 70:
        floor = int(floor * 1.3) + 1

    def view(nd):
        shown = sorted((c for c in nd["kids"].values() if c["count"] >= floor), key=lambda c: rank[c["item"]])
        return {"item": nd["item"], "count": P.round_count(nd["count"]), "kids": [view(c) for c in shown],
                "more": len(shown) < len(nd["kids"])}

    last = items[-1]
    paths = Counter()
    for t in trans:
        if last in t:
            paths[tuple(i for i in sorted((i for i in t if i in rank and rank[i] < rank[last]), key=rank.get))] += 1
    base = [{"path": list(p), "count": P.round_count(c)} for p, c in paths.most_common() if c >= max(k, floor)][:6]
    inside = Counter()
    for p, c in paths.items():
        for i in p:
            inside[i] += c
    freq_with = [{"item": i, "count": P.round_count(c)} for i, c in inside.most_common() if c >= floor][:6]
    return {"n": P.round_count(n), "items": [{"item": i, "count": P.round_count(cnt[i]), "nodes": nodes_of[i]} for i in items],
            "tree": view(root), "min_branch": floor, "total_nodes": 1 + sum(nodes_of.values()),
            "distinct_items": len(cnt), "conditional": {"item": last, "paths": base, "frequent_with_item": freq_with}}


def apriori_levels(trans, min_count, max_len=4):
    """Level-by-level Apriori with the numbers behind the downward-closure prune: how many candidates were generated,
    how many survived the 'every subset must be frequent' check, and how many met the support threshold."""
    masks = {}
    for i, t in enumerate(trans):
        for it in t:
            masks[it] = masks.get(it, 0) | (1 << i)
    pc = M._popcount
    level = {(it,): m for it, m in masks.items() if pc(m) >= min_count}
    levels = [{"size": 1, "candidates": len(masks), "after_prune": len(masks), "frequent": len(level),
               "top": [{"items": list(k_), "count": P.round_count(pc(m))} for k_, m in sorted(level.items(), key=lambda z: -pc(z[1]))[:4]]}]
    size = 2
    while level and size <= max_len:
        keys, nxt, joined, pruned = sorted(level), {}, 0, 0
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                if a[:-1] != b[:-1]:
                    break
                cand = a + (b[-1],)
                joined += 1
                if all(cand[:j] + cand[j + 1:] in level for j in range(len(cand) - 2)):
                    pruned += 1
                    m = level[a] & level[b]
                    if pc(m) >= min_count:
                        nxt[cand] = m
        levels.append({"size": size, "candidates": joined, "after_prune": pruned, "frequent": len(nxt),
                       "top": [{"items": list(k_), "count": P.round_count(pc(m))} for k_, m in sorted(nxt.items(), key=lambda z: -pc(z[1]))[:4]]})
        level, size = nxt, size + 1
    return {"min_count": P.round_count(min_count) if min_count >= 10 else min_count, "levels": levels}


def kmedoids_trace(D, k):
    """Total distance to the nearest medoid after BUILD and after every PAM swap (one deterministic run)."""
    tr = []
    M.kmedoids(D, k, trace=tr)
    return [round(c, 1) for c in tr]


def gower_example():
    """Distance between two INVENTED students over six questions, step by step. Not real data."""
    picks = {"q10": (1, 4), "q11": (3, 1), "q12": (0, 3), "q19": (4, 1), "q16": (5, 2), "q17": (2, 4)}
    rows, total = [], 0.0
    for code, (a, b) in picks.items():
        q = code.upper()
        lo, hi = (0, len(C.ORDER[q]) - 1) if q in C.ORDER else (1, 5)
        contrib = abs(a - b) / (hi - lo)
        total += contrib
        if q in C.ORDER:
            la, lb = C.ORDER[q][a], C.ORDER[q][b]
        else:
            la, lb = f"{a}/5", f"{b}/5"
        rows.append({"feature": NAMES[code], "a": la, "b": lb, "diff": abs(a - b), "range": hi - lo, "part": round(contrib, 2)})
    return {"rows": rows, "distance": round(total / len(rows), 2)}


def privacy_demo():
    """Run the real suppression code on invented group sizes and report what each stage does."""
    raw = [("Group A", 3, 1), ("Group B", 12, 5), ("Group C", 23, 9), ("Group D", 41, 15)]
    cells = [{"labels": {"g": g}, "n": n, "elevated_n": e, "who5_sum": 0, "strain_sum": 0} for g, n, e in raw]
    pub = P.suppress_cells(cells)
    stages = [{"title": "1. Raw group sizes", "note": "What is in the database for four invented groups.",
               "rows": [{"label": g, "text": f"{n} students", "state": "plain"} for g, n, e in raw]},
              {"title": "2. Hide groups smaller than k", "note": f"A group under k = {C.K} could point at one person.",
               "rows": [{"label": g, "text": "hidden" if n < C.K else f"{n} students", "state": "hidden" if n < C.K else "plain"} for g, n, e in raw]},
              {"title": "3. Hide the next smallest too", "note": "If only one group is hidden, subtracting from a known total would reveal it. So one more is hidden.",
               "rows": [{"label": g, "text": "hidden" if p["suppressed"] else f"{n} students", "state": "hidden" if p["suppressed"] else "plain"} for (g, n, e), p in zip(raw, pub)]},
              {"title": "4. Round what remains", "note": f"Sizes are rounded to the nearest {C.COUNT_ROUND}, so an exact count never leaves the server.",
               "rows": [{"label": g, "text": "hidden" if p["suppressed"] else f"about {p['n']} students", "state": "hidden" if p["suppressed"] else "shown"} for (g, n, e), p in zip(raw, pub)]}]
    return {"stages": stages, "extra": "Also hidden: any group, of any size, where everyone (or no one) has a low score, because that would reveal each member's status."}


# ------------------------------------------------------------------------------------------ syllabus additions
def _entropy(counts):
    counts = np.asarray(counts, float)
    tot = counts.sum()
    if tot == 0:
        return 0.0
    p = counts[counts > 0] / tot
    return float(-(p * np.log2(p)).sum())


def _band(code, v):
    return C.label_of(code, v)


def id3_root(df, k=None):
    """ID3 at the root: Info(D), then for every question the expected information after a multiway split on its
    answer bands, and the information gain. The question with the highest gain becomes the root."""
    k = C.K if k is None else k
    y = df["risk_flag"].to_numpy()
    n = len(y)
    info_d = _entropy([y.sum(), n - y.sum()])
    rows = []
    for f in FEATURES:
        info_a = 0.0
        for v, grp in df.groupby(f)["risk_flag"]:
            e = int(grp.sum()); m = len(grp)
            info_a += m / n * _entropy([e, m - e])
        rows.append({"question": NAMES[f], "domain": C.DOMAIN[f.upper()], "info_a": round(info_a, 4), "gain": round(info_d - info_a, 4)})
    rows.sort(key=lambda r: -r["gain"])
    best = next(f for f in FEATURES if NAMES[f] == rows[0]["question"])
    branches = []
    for v, grp in df.groupby(best)["risk_flag"]:
        m, e = len(grp), int(grp.sum())
        if m < k:
            branches.append({"band": _band(best.upper(), v), "suppressed": True})
            continue
        branches.append({"band": _band(best.upper(), v), "suppressed": False, "n": P.round_count(m), "pct": round(100 * e / m), "entropy": round(_entropy([e, m - e]), 3)})
    return {"info_d": round(info_d, 4), "base_pct": round(100 * y.mean()), "rows": rows, "root": rows[0]["question"], "branches": branches}


def nb_example(df):
    """Naive Bayes by hand for an invented student who answered four questions, with Laplace smoothing (+1),
    exactly what the discrete (categorical) Naive Bayes model does over all 20 answers."""
    pick = [("q10", 1), ("q13", 0), ("q16", 4), ("q20", 3)]          # sleep 5-6 h, no close friends, finance stress 4/5, phone after midnight 5-7 nights
    y = df["risk_flag"].to_numpy()
    out = {"answers": [], "classes": []}
    for f, v in pick:
        out["answers"].append({"question": NAMES[f], "band": _band(f.upper(), v)})
    for cls, name in ((1, "elevated"), (0, "not elevated")):
        sub = df[y == cls]
        prior = len(sub) / len(df)
        terms, prod = [], prior
        for f, v in pick:
            levels = len(C.ORDER[f.upper()]) if f.upper() in C.ORDER else 5
            p = (int((sub[f] == v).sum()) + 1) / (len(sub) + levels)
            terms.append(round(p, 3))
            prod *= p
        out["classes"].append({"class": name, "prior": round(prior, 3), "likelihoods": terms, "product": prod})
    tot = sum(c["product"] for c in out["classes"])
    for c in out["classes"]:
        c["posterior"] = round(c["product"] / tot, 3)
        c["product"] = float(f"{c['product']:.3g}")
    out["prediction"] = max(out["classes"], key=lambda c: c["posterior"])["class"]
    return out


def chi_square_table(df, k=None):
    """Chi-square test of independence for every question against the risk flag, at the 5% significance level."""
    from scipy.stats import chi2_contingency
    k = C.K if k is None else k
    alpha = 0.05
    rows = []
    for f in FEATURES:
        tab = df.groupby(f)["risk_flag"].agg(["sum", "count"])
        tab = tab[tab["count"] >= k]
        obs = np.c_[tab["sum"].to_numpy(), (tab["count"] - tab["sum"]).to_numpy()]
        if len(obs) < 2 or obs[:, 0].sum() == 0 or obs[:, 1].sum() == 0:
            continue
        stat, p, dof, exp = chi2_contingency(obs, correction=False)
        rows.append({"question": NAMES[f], "domain": C.DOMAIN[f.upper()], "chi2": round(float(stat), 2), "df": int(dof), "p": float(f"{p:.2g}"),
                     "significant": bool(p < alpha)})
    rows.sort(key=lambda r: -r["chi2"])
    return {"rows": rows, "alpha": round(alpha, 4)}


def chi_square_example(df, k=None):
    """Observed vs expected counts for the question with the largest chi-square (counts rounded to 5)."""
    k = C.K if k is None else k
    top = chi_square_table(df, k)["rows"]
    if not top:
        return None
    f = next(x for x in FEATURES if NAMES[x] == top[0]["question"])
    tab = df.groupby(f)["risk_flag"].agg(["sum", "count"])
    tab = tab[tab["count"] >= k]
    N, E = int(tab["count"].sum()), int(tab["sum"].sum())
    rows = []
    for v, r in tab.iterrows():
        e, m = int(r["sum"]), int(r["count"])
        ee, en = m * E / N, m * (N - E) / N
        rows.append({"band": _band(f.upper(), v), "obs_e": P.round_count(e), "obs_n": P.round_count(m - e), "exp_e": round(ee, 1), "exp_n": round(en, 1),
                     "part": round((e - ee) ** 2 / ee + ((m - e) - en) ** 2 / en, 2)})
    return {"question": top[0]["question"], "rows": rows, "chi2": top[0]["chi2"], "df": top[0]["df"], "p": top[0]["p"]}


def describe(series, k=None):
    """Central tendency and dispersion. Min / max are shown only when at least k students share that value."""
    k = C.K if k is None else k
    x = series.to_numpy(float)
    q1, med, q3 = np.percentile(x, [25, 50, 75])
    iqr = q3 - q1
    lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    mn, mx = x.min(), x.max()
    vals, cnts = np.unique(x, return_counts=True)
    mode = vals[cnts.argmax()]
    return {"mean": round(float(x.mean()), 2), "median": float(med), "mode": float(mode), "q1": float(q1), "q3": float(q3), "iqr": float(iqr),
            "var": round(float(x.var(ddof=1)), 2), "sd": round(float(x.std(ddof=1)), 2),
            "min": float(mn) if (x == mn).sum() >= k else None, "max": float(mx) if (x == mx).sum() >= k else None,
            "whisker_lo": float(x[x >= lo_f].min()), "whisker_hi": float(x[x <= hi_f].max()),
            "fence_lo": float(lo_f), "fence_hi": float(hi_f), "outliers": P.round_count(int(((x < lo_f) | (x > hi_f)).sum())),
            "skew": "right (long tail of high values)" if x.mean() > med + 0.1 * (x.std() or 1) else "left (long tail of low values)" if x.mean() < med - 0.1 * (x.std() or 1) else "roughly symmetric"}


def descriptive(df, k=None):
    """Descriptive statistics for the derived scores, the WHO-5 index by year (box plots), and each answer's typical band."""
    k = C.K if k is None else k
    out = {"who5": describe(df["who5_index"], k), "strain": describe(df["digital_strain"], k), "by_year": [], "answers": []}
    for yv in C.ORDER["Q1"]:
        sub = df[df["year"] == yv]
        if len(sub) >= max(k, 20):
            out["by_year"].append({"label": yv, **describe(sub["who5_index"], k)})
    for f in FEATURES:
        code = f.upper()
        x = df[f]
        # ordinal answers: every quartile must be a real band, so all three use the same rule (the first band
        # where the running share reaches 25 / 50 / 75%) instead of interpolating between bands
        q1, med, q3 = (int(np.percentile(x, p, method="inverted_cdf")) for p in (25, 50, 75))
        mode = int(x.mode().iloc[0])
        out["answers"].append({"question": NAMES[f], "domain": C.DOMAIN[code], "median": _band(code, med), "mode": _band(code, mode),
                               "q1": _band(code, q1), "q3": _band(code, q3)})
    return out


def regression(df, seed=0):
    """Simple linear regression (least squares): WHO-5 index predicted from digital strain. Error measures on 5-fold
    cross-validation (each student predicted by a line fitted without them). Points are aggregated per strain value."""
    from sklearn.model_selection import KFold
    x, y = df["digital_strain"].to_numpy(float), df["who5_index"].to_numpy(float)
    xm, ym = x.mean(), y.mean()
    sxy, sxx = float(((x - xm) * (y - ym)).sum()), float(((x - xm) ** 2).sum())
    b = sxy / sxx
    a = ym - b * xm
    r = float(np.corrcoef(x, y)[0, 1])
    pred = np.zeros_like(y)
    for tr, te in KFold(5, shuffle=True, random_state=seed).split(x):
        xt, yt = x[tr], y[tr]
        bb = ((xt - xt.mean()) * (yt - yt.mean())).sum() / ((xt - xt.mean()) ** 2).sum()
        pred[te] = yt.mean() - bb * xt.mean() + bb * x[te]

    def errs(p):
        e = y - p
        nz = y != 0
        return {"mse": round(float((e ** 2).mean()), 1), "rmse": round(float(np.sqrt((e ** 2).mean())), 2), "mae": round(float(np.abs(e).mean()), 2),
                "mape": round(float(100 * np.abs(e[nz] / y[nz]).mean()), 1)}
    pts = []
    for v in sorted(set(x.astype(int))):
        m = x == v
        if m.sum() >= C.K:
            pts.append({"x": int(v), "mean_y": round(float(y[m].mean()), 1), "n": P.round_count(int(m.sum()))})
    return {"slope": round(b, 3), "intercept": round(a, 2), "r": round(r, 3), "x_mean": round(float(xm), 2), "y_mean": round(float(ym), 2),
            "sxy": round(sxy, 1), "sxx": round(sxx, 1), "model": errs(pred), "points": pts,
            "mape_excluded": P.round_count(int((y == 0).sum()))}


def kmeans_compare(df, D, k, medoid_labels, seed=0):
    """k-means on the same answers (codes min-max scaled to 0-1 by their scale range, as Gower does) next to k-medoids.
    Both groupings are scored with the same yardstick, the absolute-error criterion E on Gower distance (each student's
    distance to the most central member of their group), and compared by how many students they place together."""
    from sklearn.cluster import KMeans
    X = df[FEATURES].to_numpy(float)
    lo = np.array([0 if f.upper() in C.ORDER else 1 for f in FEATURES], float)
    rng = np.array([M.SCALE_RANGE[f] for f in FEATURES], float)
    km = KMeans(k, n_init=10, random_state=seed).fit((X - lo) / rng)
    lab = km.labels_
    cen = km.cluster_centers_ * rng + lo
    j = int(np.argmax(np.abs(cen - np.round(cen)).max(0)))                   # the most "in-between" centroid value, to show why it is not a real answer
    i = int(np.argmax(np.abs(cen[:, j] - np.round(cen[:, j]))))

    def cost(labels):
        total = 0.0
        for c in set(labels):
            idx = np.where(labels == c)[0]
            total += float(D[np.ix_(idx, idx)].sum(1).min())                # the group's most central member acts as its medoid
        return total
    medoid_labels = np.asarray(medoid_labels)
    same = sum(int(np.bincount(lab[medoid_labels == c]).max()) for c in set(medoid_labels))
    return {"k": k, "cost_kmeans": round(cost(lab), 1), "cost_kmedoids": round(cost(medoid_labels), 1),
            "agreement_pct": round(100 * same / len(lab)),
            "example": {"question": NAMES[FEATURES[j]], "centroid": round(float(cen[i, j]), 2),
                        "between": [_band(FEATURES[j].upper(), int(np.floor(cen[i, j]))), _band(FEATURES[j].upper(), min(int(np.ceil(cen[i, j])), int(df[FEATURES[j]].max())))]}}


def dbscan_demo(D, min_pts=10):
    """DBSCAN on Gower distance: the sorted k-distance curve (used to pick eps) and what three eps values produce."""
    from sklearn.cluster import DBSCAN
    kd = np.sort(np.sort(D, axis=1)[:, min_pts])
    curve = [round(float(kd[int(i)]), 3) for i in np.linspace(0, len(kd) - 1, 40)]
    runs = []
    for q in (5, 25, 60, 95):
        eps = float(np.percentile(kd, q))
        lab = DBSCAN(eps=eps, min_samples=min_pts, metric="precomputed").fit(D).labels_
        sizes = sorted([int((lab == c).sum()) for c in set(lab) if c != -1], reverse=True)
        runs.append({"percentile": q, "eps": round(eps, 3), "clusters": len(sizes), "noise_pct": round(100 * float((lab == -1).mean())),
                     "largest_pct": round(100 * sizes[0] / len(lab)) if sizes else 0})
    return {"min_pts": min_pts, "curve": curve, "runs": runs}


def tree_rules(node, path=None, total=None):
    """IF-THEN rules read off a drawn tree: one rule per leaf, with coverage and accuracy."""
    path = path or []
    total = total or node["n"]
    if node["leaf"]:
        cls = "elevated" if node["pct"] >= 50 else "not elevated"
        return [{"if": path, "then": cls, "coverage": round(100 * (node["n"] or 0) / total) if node["n"] else None, "accuracy": max(node["pct"], 100 - node["pct"])}]
    return (tree_rules(node["left"], path + [node["question"] + ": " + node["left_text"]], total) +
            tree_rules(node["right"], path + [node["question"] + ": " + node["right_text"]], total))


# ------------------------------------------------------------------------------------------ linear SVM and small neural network
def svm_nn_demo(df, seed=0):
    """Worked views of the linear SVM and the back-propagation network. All numbers are model parameters, error rates or
    invented-student arithmetic; no individual rows leave this function. Predictors are the 20 behaviour answers."""
    import warnings
    from sklearn.neural_network import MLPClassifier
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import LinearSVC
    y = df["risk_flag"].to_numpy()
    X = df[FEATURES].to_numpy(float)
    Z = StandardScaler().fit(X).transform(X)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        svm = LinearSVC(C=0.05, max_iter=5000, random_state=seed).fit(Z, y)
    w = svm.coef_[0]
    order = np.argsort(-np.abs(w))
    weights = [{"question": NAMES[FEATURES[i]], "weight": round(float(w[i]), 3)} for i in order[:8]]
    # the full network, trained epoch by epoch so the falling training error can be shown
    net = MLPClassifier((8,), activation="logistic", solver="sgd", momentum=0.0, learning_rate_init=0.1, alpha=0.0, random_state=seed)
    epochs, err_curve = 300, []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for e in range(1, epochs + 1):
            net.partial_fit(Z, y, classes=[0, 1])
            if e == 1 or e % 20 == 0:
                err_curve.append([e, round(100 * float((net.predict(Z) != y).mean()), 1)])
    out = {"svm": {"features": len(FEATURES), "weights": weights, "margin_width": round(float(2 / np.linalg.norm(w)), 2),
                   "bias": round(float(svm.intercept_[0]), 3), "C": 0.05},
           "mlp": {"inputs": len(FEATURES), "hidden": 8, "parameters": len(FEATURES) * 8 + 8 + 8 + 1, "epochs": epochs,
                   "learning_rate": 0.1, "error_curve": err_curve}}
    # ---- two-question toy so the arithmetic fits on a screen: the two questions the full SVM leans on most
    a, b = int(order[0]), int(order[1])
    Z2 = Z[:, [a, b]]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        s2 = LinearSVC(C=0.05, max_iter=5000, random_state=seed).fit(Z2, y)
    zv = np.array([1.0, 0.5])                                    # an invented student: 1.0 and 0.5 SD above the group average
    score = float(s2.coef_[0] @ zv + s2.intercept_[0])
    out["svm"]["toy"] = {"questions": [NAMES[FEATURES[a]], NAMES[FEATURES[b]]], "w": [round(float(v), 3) for v in s2.coef_[0]],
                         "b": round(float(s2.intercept_[0]), 3), "z": [1.0, 0.5], "score": round(score, 3), "side": "elevated" if score > 0 else "not elevated",
                         "margin_width": round(float(2 / np.linalg.norm(s2.coef_[0])), 2)}
    # ---- tiny network (2 inputs -> 3 sigmoid hidden units -> 1 sigmoid output): one forward pass and one back-propagation
    # step, written exactly as in the textbook (Han & Kamber): Err_out = O(1-O)(T-O), Err_hidden = O(1-O) * sum(Err_k w_jk),
    # w_ij += l * Err_j * O_i, theta_j += l * Err_j
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tiny = MLPClassifier((3,), activation="logistic", solver="sgd", momentum=0.0, learning_rate_init=0.1, alpha=0.0,
                             max_iter=200, random_state=seed).fit(Z2, y)
    W1, b1, W2, b2 = tiny.coefs_[0], tiny.intercepts_[0], tiny.coefs_[1][:, 0], float(tiny.intercepts_[1][0])
    sig = lambda v: 1 / (1 + np.exp(-v))                                     # noqa: E731
    net_h = zv @ W1 + b1
    O_h = sig(net_h)
    net_o = float(O_h @ W2 + b2)
    O_o = float(sig(net_o))
    T, l = 1.0, 0.5                                                          # suppose this invented student was elevated; learning rate
    err_o = O_o * (1 - O_o) * (T - O_o)
    err_h = O_h * (1 - O_h) * err_o * W2
    r3 = lambda v: [round(float(t), 3) for t in v]                           # noqa: E731
    out["mlp"]["toy"] = {"questions": out["svm"]["toy"]["questions"], "z": [1.0, 0.5], "l": l, "target": 1,
                         "W1": [r3(r) for r in W1], "b1": r3(b1), "W2": r3(W2), "b2": round(b2, 3),
                         "net_h": r3(net_h), "O_h": r3(O_h), "net_o": round(net_o, 3), "O_o": round(O_o, 3),
                         "err_o": round(err_o, 4), "err_h": [round(float(v), 4) for v in err_h],
                         "new_W2": r3(W2 + l * err_o * O_h), "new_b2": round(b2 + l * err_o, 3),
                         "new_W1": [r3(r) for r in (W1 + l * np.outer(zv, err_h))], "new_b1": r3(b1 + l * err_h)}
    return out

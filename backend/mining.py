"""Data-mining algorithms. Pure functions over a pandas frame (columns q5..q24 are integer codes).
Nothing here knows about users or privacy; backend/service.py applies suppression on the way out."""
import math
import time
import warnings
from collections import Counter

import numpy as np
from sklearn.base import clone
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.naive_bayes import CategoricalNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.svm import LinearSVC
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.tree import DecisionTreeClassifier, export_text

from . import config as C

FEATURES = [q.lower() for q in C.BEHAVIOUR]       # q5 .. q24
MIN_CATS = [len(C.ORDER[q]) if q in C.ORDER else 5 for q in C.BEHAVIOUR]   # categories per answer (banded: n labels, 1-5 scales: 5)
SCALE_RANGE = {q.lower(): (len(C.ORDER[q]) - 1 if q in C.ORDER else 4) for q in C.BEHAVIOUR}
SCALE_OFFSET = np.array([1 if q in C.SCALE_1_5 else 0 for q in C.BEHAVIOUR])   # 1-5 scales are stored 1..5; NB wants 0..4


def _zero_based(X):
    """Categorical Naive Bayes counts categories from 0, so shift the 1-5 scales to 0-4. Without this every scale question
    gets a phantom category 0 and Laplace smoothing divides by N + 6 instead of N + 5."""
    return np.asarray(X) - SCALE_OFFSET
NAMES = {q.lower(): C.SHORT[q] for q in C.BEHAVIOUR}
NAME_DOMAIN = {C.SHORT[q]: C.DOMAIN[q] for q in C.BEHAVIOUR}


# --------------------------------------------------------------------------- clustering
def gower_matrix(df):
    """Gower distance over the behaviour features. All are ordinal/binary codes, so each
    feature contributes |xi - xj| / (number of states - 1); the result is the mean over features, in [0, 1]."""
    n = len(df)
    D, tmp = np.zeros((n, n), np.float32), np.empty((n, n), np.float32)      # float32 and one reused buffer: 5,000 rows ~ 200 MB
    for c in FEATURES:
        v = df[c].to_numpy(np.float32)
        np.subtract.outer(v, v, out=tmp)
        np.abs(tmp, out=tmp)
        tmp /= SCALE_RANGE[c]                           # M_f - 1 states of the scale (Han et al.), not the sample's min-max:
        D += tmp                                        # a subsample that misses an extreme band keeps the same distances
    D /= len(FEATURES)
    return D


def kmedoids(D, k, seed=0, iters=100, trace=None):
    """k-medoids by PAM (Kaufman & Rousseeuw): BUILD picks k central objects greedily, then SWAP repeatedly makes
    the single medoid <-> non-medoid exchange that lowers the total distance most, until no swap helps.
    Deterministic for a given D (`seed` is kept for API compatibility). `trace`, if a list, receives the cost after BUILD
    and after every swap."""
    n = len(D)
    D = np.asarray(D)
    med = [int(D.sum(1, dtype=np.float64).argmin())]                                   # BUILD: most central object first
    near = D[:, med[0]].copy()
    for _ in range(1, k):
        gain = np.maximum(near[None, :] - D, 0).sum(1)               # how much each candidate would reduce the cost
        gain[med] = -1
        c = int(gain.argmax())
        med.append(c)
        near = np.minimum(near, D[:, c])
    med = np.array(med)

    def nearest_two(m):
        sub = D[:, m]
        order = np.argsort(sub, axis=1)
        d1 = sub[np.arange(n), order[:, 0]]
        d2 = sub[np.arange(n), order[:, 1]] if len(m) > 1 else np.full(n, np.inf)
        return order[:, 0], d1, d2

    for _ in range(iters):
        idx, d1, d2 = nearest_two(med)
        if trace is not None:
            trace.append(float(d1.sum()))
        best = (0.0, None, None)
        is_med = np.zeros(n, bool); is_med[med] = True
        for a in range(len(med)):
            r = np.where(idx == a, d2, d1)                          # distance each object falls back to if medoid a leaves
            delta = (np.minimum(D, r[None, :]) - d1[None, :]).sum(1) # cost change for swapping a with every candidate h
            delta[is_med] = np.inf
            h = int(delta.argmin())
            if delta[h] < best[0] - 1e-9:
                best = (float(delta[h]), a, h)
        if best[1] is None:
            break
        med = med.copy(); med[best[1]] = best[2]
    labels = D[:, med].argmin(1)
    return med, labels


def medoid_cost(D, labels, med):
    """The k-medoids objective: absolute-error criterion E = sum over objects of the distance to their own medoid."""
    return float(D[np.arange(len(D)), np.asarray(med)[labels]].sum(dtype=np.float64))


def cluster_all(D, k_range=range(2, 9)):
    """Fit k-medoids for every k; return ({k: labels}, {k: absolute-error E})."""
    costs, fits = {}, {}
    for kk in k_range:
        med, labels = kmedoids(D, kk)
        if len(set(labels)) < 2:
            continue
        costs[kk] = medoid_cost(D, labels, med)
        fits[kk] = labels
    return fits, costs


def elbow(costs):
    """The elbow of the E-versus-k curve: the k farthest below the straight line joining the first and last k.
    Adding clusters always lowers E; the elbow is where the drop stops being worth an extra cluster."""
    ks = sorted(costs)
    if len(ks) < 3:
        return ks[0]
    (k0, e0), (k1, e1) = (ks[0], costs[ks[0]]), (ks[-1], costs[ks[-1]])
    gap = {k: (e0 + (e1 - e0) * (k - k0) / (k1 - k0)) - costs[k] for k in ks}
    return max(ks[1:-1], key=lambda k: gap[k])


def cluster(df, D, k=None, k_range=range(2, 9)):
    """Pick k at the elbow of the absolute-error curve (unless given); return k, labels and E per k."""
    fits, costs = cluster_all(D, k_range)
    best = k if k and k in fits else elbow(costs)
    return best, fits[best], costs


def cluster_profile(df, labels):
    """Per cluster and feature: how far the cluster mean sits from the overall mean, in standard
    deviations (positive = higher code than average). Direction only, not good/bad."""
    mu, sd = df[FEATURES].mean(), df[FEATURES].std(ddof=0).replace(0, 1)
    out = {}
    for j in sorted(set(labels)):
        z = (df[FEATURES][labels == j].mean() - mu) / sd
        out[j] = [{"feature": NAMES[c], "domain": C.DOMAIN[c.upper()], "z": round(float(z[c]), 2)} for c in FEATURES]
    return out


def describe_clusters(df, labels, top=4):
    """For each cluster, the bands that most over-represent it versus everyone (plain-language)."""
    out = {}
    for j in sorted(set(labels)):
        sub = df[labels == j]
        feats = []
        for c in FEATURES:
            code = c.upper()
            mode = int(sub[c].mode().iloc[0])
            share_c, share_all = float((sub[c] == mode).mean()), float((df[c] == mode).mean())
            feats.append({"feature": NAMES[c], "domain": C.DOMAIN[code], "band": C.label_of(code, mode),
                          "cluster_pct": round(100 * share_c), "overall_pct": round(100 * share_all),
                          "lift": share_c - share_all})
        feats.sort(key=lambda f: -f["lift"])
        feats = feats[:top]
        out[j] = {"label": " | ".join(f"{f['feature']}: {f['band']}" for f in feats[:3]),
                  "top_features": [{k: v for k, v in f.items() if k != "lift"} for f in feats]}
    return out


# --------------------------------------------------------------------------- association rules
# int.bit_count() only exists on Python 3.10+; fall back to a version that works on any Python 3.
_popcount = int.bit_count if hasattr(int, "bit_count") else (lambda m: bin(m).count("1"))


def transactions(df):
    """One transaction (set of 'Feature = band' items) per respondent, plus the risk item."""
    cols = [(c, NAMES[c], c.upper()) for c in FEATURES]
    arr = {c: df[c].to_numpy() for c, _, _ in cols}
    risk = df["risk_flag"].to_numpy()
    out = []
    for i in range(len(df)):
        t = {f"{nm} = {C.label_of(code, arr[c][i])}" for c, nm, code in cols}
        t.add("RISK = elevated" if risk[i] else "RISK = not elevated")
        out.append(frozenset(t))
    return out


def apriori(trans, min_count, max_len):
    """Level-wise candidate generation with the downward-closure prune. Tid-lists are Python
    ints used as bitsets, so support counting is one AND + popcount."""
    masks = {}
    for i, t in enumerate(trans):
        for it in t:
            masks[it] = masks.get(it, 0) | (1 << i)
    level = {(it,): m for it, m in masks.items() if _popcount(m) >= min_count}
    result = {k: _popcount(m) for k, m in level.items()}
    size = 2
    while level and size <= max_len:
        keys, nxt = sorted(level), {}
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                if a[:-1] != b[:-1]:
                    break
                cand = a + (b[-1],)
                if all(cand[:j] + cand[j + 1:] in level for j in range(len(cand) - 2)):
                    m = level[a] & level[b]
                    if _popcount(m) >= min_count:
                        nxt[cand] = m
        result.update({k: _popcount(m) for k, m in nxt.items()})
        level, size = nxt, size + 1
    return result


class _Node:
    __slots__ = ("item", "count", "parent", "kids")

    def __init__(self, item, parent):
        self.item, self.count, self.parent, self.kids = item, 0, parent, {}


def _build_tree(paths, min_count):
    """FP-tree + header table from (ordered-or-not item list, count) paths."""
    cnt = Counter()
    for items, n in paths:
        for i in items:
            cnt[i] += n
    freq = {i: c for i, c in cnt.items() if c >= min_count}
    rank = {i: r for r, i in enumerate(sorted(freq, key=lambda i: (-freq[i], i)))}
    root, header = _Node(None, None), {}
    for items, n in paths:
        node = root
        for i in sorted((i for i in items if i in freq), key=rank.get):
            child = node.kids.get(i)
            if child is None:
                child = node.kids[i] = _Node(i, node)
                header.setdefault(i, []).append(child)
            child.count += n
            node = child
    return header, freq


def fpgrowth(trans, min_count, max_len):
    """FP-Growth: compress transactions into an FP-tree, then mine conditional FP-trees."""
    result = {}

    def mine(header, freq, suffix):
        for item in sorted(freq, key=lambda i: (freq[i], i)):
            new = suffix + (item,)
            result[tuple(sorted(new))] = freq[item]
            if len(new) < max_len:
                base = []
                for node in header[item]:
                    path, p = [], node.parent
                    while p.item is not None:
                        path.append(p.item)
                        p = p.parent
                    if path:
                        base.append((path, node.count))
                if base:
                    h, f = _build_tree(base, min_count)
                    if f:
                        mine(h, f, new)

    h, f = _build_tree([(list(t), 1) for t in trans], min_count)
    mine(h, f, ())
    return result


def risk_rules(trans, algorithm="fpgrowth", min_support=0.03, min_confidence=0.55, min_lift=1.2,
               max_antecedent=3, k=None, limit=40):
    """Class-association rules  {A and B ...} -> RISK = elevated.
    min_count never drops below k, so no rule is ever backed by fewer than k respondents
    (this is enforced while mining, before ranking)."""
    k = C.K if k is None else k
    n = len(trans)
    min_count = max(k, math.ceil(min_support * n))
    t0 = time.perf_counter()
    miner = fpgrowth if algorithm == "fpgrowth" else apriori
    freq = miner(trans, min_count, max_antecedent + 1)
    ms = (time.perf_counter() - t0) * 1000
    target = "RISK = elevated"
    base = freq.get((target,), 0) / n if n else 0
    rules = []
    for itemset, cnt in freq.items():
        if target not in itemset or len(itemset) < 2:
            continue
        ante = tuple(i for i in itemset if i != target)
        ante_cnt = freq.get(tuple(sorted(ante)))
        if not ante_cnt or any(i.startswith("RISK") for i in ante):
            continue
        conf = cnt / ante_cnt
        lift = conf / base if base else 0
        if conf >= min_confidence and lift >= min_lift:
            doms = {NAME_DOMAIN[a.split(" = ")[0]] for a in ante}
            nb = freq.get((target,), 0)
            a_, b_, c_, d_ = cnt, ante_cnt - cnt, nb - cnt, n - ante_cnt - nb + cnt          # 2x2 table: A&B, A&notB, notA&B, notA&notB
            den = (a_ + b_) * (c_ + d_) * (a_ + c_) * (b_ + d_)
            chi2 = n * (a_ * d_ - b_ * c_) ** 2 / den if den else 0.0
            quality = {"cosine": round(cnt / math.sqrt(ante_cnt * nb), 3), "chi2": round(chi2, 1)}
            rules.append({"antecedent": sorted(ante), "consequent": target, "n": int(cnt), "quality": quality,
                          "domain": doms.pop() if len(doms) == 1 else "Mixed",
                          "support": round(cnt / n, 4), "confidence": round(conf, 3), "lift": round(lift, 2)})
    rules.sort(key=lambda r: (-r["lift"], -r["confidence"], -r["n"]))
    return {"rules": rules[:limit], "algorithm": algorithm, "runtime_ms": round(ms, 1),
            "itemsets_found": len(freq), "min_count": min_count, "total_rules": len(rules)}, freq


# --------------------------------------------------------------------------- classification
def _split_text(code, thr):
    """Plain-language answer ranges for a split 'answer code <= thr' (left) and '> thr' (right)."""
    levels = list(range(len(C.ORDER[code]))) if code in C.ORDER else [1, 2, 3, 4, 5]
    lo, hi = [v for v in levels if v <= thr], [v for v in levels if v > thr]

    def rng(vs):
        if not vs:
            return "-"
        if code in C.ORDER:
            a, b = C.label_of(code, vs[0]), C.label_of(code, vs[-1])
            return a if len(vs) == 1 else (f"{a} or {b}" if len(vs) == 2 else f"{a} through {b}")
        return f"rated {vs[0]} of 5" if len(vs) == 1 else f"rated {vs[0]}-{vs[-1]} of 5"
    return rng(lo), rng(hi)


def tree_json(clf, seed=None):
    """Nested dict of a fitted tree for drawing: question, answer ranges per branch, share elevated and size per node."""
    t = clf.tree_

    def node(i):
        counts = t.value[i][0]
        base = {"n": int(t.n_node_samples[i]), "pct": round(100 * float(counts[1]) / float(counts.sum()))}
        if t.children_left[i] == -1:
            return {"leaf": True, **base}
        f = int(t.feature[i])
        code = FEATURES[f].upper()
        left_text, right_text = _split_text(code, float(t.threshold[i]))
        return {"leaf": False, "question": NAMES[FEATURES[f]], **base, "left_text": left_text, "right_text": right_text,
                "left": node(int(t.children_left[i])), "right": node(int(t.children_right[i]))}
    return node(0)


def info_gain_ranking(df):
    """Information gain (ID3) of every question for the class, splitting on all its answers:
    Gain(A) = Info(D) - sum_j |D_j|/|D| * Info(D_j). Used as the 'which questions matter most' ranking."""
    y = df["risk_flag"].to_numpy()

    def info(v):
        p = np.bincount(v, minlength=2) / max(len(v), 1)
        p = p[p > 0]
        return float(-(p * np.log2(p)).sum())
    base = info(y)
    out = []
    for f in FEATURES:
        x = df[f].to_numpy()
        rest = sum((x == v).mean() * info(y[x == v]) for v in np.unique(x))
        out.append({"feature": NAMES[f], "domain": C.DOMAIN[f.upper()], "importance": round(base - rest, 4)})
    return sorted(out, key=lambda r: -r["importance"])


TREE_NAME = "Decision Tree (ID3, information gain)"


def classify(df, seed=0):
    """Cross-validated comparison of five classifiers on risk_flag. Predictors are the behaviour
    features only - never the WHO-5 items (they define the label: that would be leakage)."""
    X, y = df[FEATURES].to_numpy(float), df["risk_flag"].to_numpy()
    cv = StratifiedKFold(5, shuffle=True, random_state=seed)
    models = {
        # ID3's criterion (entropy / information gain); scikit-learn makes two-way splits rather than one branch per answer
        TREE_NAME: DecisionTreeClassifier(criterion="entropy", max_depth=3, min_samples_leaf=20, random_state=seed),
        "Naive Bayes": make_pipeline(FunctionTransformer(_zero_based), CategoricalNB(alpha=1.0, min_categories=MIN_CATS)),   # Laplace smoothing
        "k-NN (k=15)": make_pipeline(StandardScaler(), KNeighborsClassifier(15)),
        "Linear SVM": make_pipeline(StandardScaler(), LinearSVC(C=0.05, max_iter=5000, random_state=seed)),
        # back-propagation as in the textbook: sigmoid units, plain gradient descent with a fixed learning rate
        "Neural network (8 hidden)": make_pipeline(StandardScaler(), MLPClassifier((8,), activation="logistic", solver="sgd", momentum=0.0,
                                                                                   learning_rate_init=0.1, alpha=0.0, max_iter=300, random_state=seed)),
    }
    rows, preds = [], {}
    for name, m in models.items():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")           # the network may stop at max_iter; the cross-validated scores are what matter
            pred = cross_val_predict(m, X, y, cv=cv)
        preds[name] = pred
        rows.append({"name": name, "accuracy": accuracy_score(y, pred), "precision": precision_score(y, pred, zero_division=0),
                     "recall": recall_score(y, pred), "f1": f1_score(y, pred)})
    for r in rows:
        for k in ("accuracy", "precision", "recall", "f1"):
            r[k] = round(float(r[k]), 3)
    best = max(rows, key=lambda r: r["f1"])["name"]
    tn, fp, fn, tp = confusion_matrix(y, preds[best]).ravel()
    tree = clone(models[TREE_NAME]).fit(X, y)                   # the evaluated tree, refitted on all rows to draw it
    return {"models": rows, "active": best, "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
            "importance": info_gain_ranking(df), "importance_source": "information gain (ID3)",
            "tree_text": export_text(tree, feature_names=[NAMES[f] for f in FEATURES]), "tree": tree_json(tree),
            "elevated_share_pct": round(100 * float(y.mean()), 1)}

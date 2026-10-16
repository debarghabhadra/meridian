"""Generate a large, realistic synthetic survey (default 5,367 rows) in the same format as the Google Form export.

The earlier synthetic files were made to test the pipeline: one is pure noise, the other has planted structure
with equal-sized answer bands. This one tries to look like a real survey round from a large Indian
engineering-led university, so the mining has realistic material to work on:

Population
  * unequal school sizes (Computer Science largest), fewer 4th-years and postgraduates than 1st-years
  * mostly hostel residents; postgraduates more often off-campus; gender mix skewed male, more so in core
    engineering, with a few "Other" / "Prefer not to say" / blank (the question is optional)

Behaviour (six correlated hidden traits per student, not visible in the file)
  academic engagement, digital overuse, social connectedness, healthy routine, money pressure, emotional baseline
  * every answer has a realistic skew (most attendance is 75-90%, most CGPAs 7-9, few with 3+ backlogs, ...)
  * year effects: 1st-years have no backlogs yet and know fewer support services; 4th-years have internships,
    fewer clubs and placement stress; postgraduates study more and use social media less
  * hostel: later nights and less sleep; off-campus: more money stress; home: more support

Well-being (WHO-5, items 0-5)
  * driven by support, routine, digital overuse, money, academic pressure and emotional baseline
  * non-linear effects: very short sleep, 3+ backlogs, and "heavy phone use AND few friends" hurt more than
    the sum of their parts; item-specific links (W4 "woke up rested" follows sleep, W3 "active" follows exercise)
  * roughly 40-45% end up with a WHO-5 index below 50, in line with published student surveys

Real-survey mess (all handled by the ETL, and visible in its load report)
  * response styles: agree-to-everything bias, a few straight-liners and careless random responders
  * occasional skipped questions, inconsistent capitals/spaces, a few resubmissions with the same code,
    a few rows without consent, and a few partial submissions with WHO-5 unfinished

Usage:  python scripts/generate_realistic.py [rows] [seed]
"""
import string
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import config as C  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 5367
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 20261014
OUT = C.ROOT / "data" / f"student_wellbeing_realistic_{N}.csv"
rng = np.random.default_rng(SEED)

HEADER = pd.read_csv(C.ROOT / "data" / "student_wellbeing_synthetic_1000.csv", nrows=0).columns.tolist()
COL = {c.split(".")[0]: c for c in HEADER}

# --------------------------------------------------------------------------------------------- population
SCHOOLS = {"School of Computer Science & Engineering": 29, "School of Electronics Engineering": 12,
           "School of Electrical Engineering": 7, "School of Mechanical Engineering": 8,
           "School of Civil Engineering": 5, "School of Computer Applications": 8,
           "School of Biotechnology": 5, "School of Applied Sciences": 5, "School of Chemical Engineering": 3,
           "School of Aerospace Engineering": 2, "School of Architecture and Planning": 4, "Others": 12}
YEARS = {"1st year": 27, "2nd year": 25, "3rd year": 22, "4th year": 18, "Postgraduate": 8}
MALE_SHARE = {"School of Computer Science & Engineering": .68, "School of Electronics Engineering": .70,
              "School of Electrical Engineering": .74, "School of Mechanical Engineering": .88,
              "School of Civil Engineering": .80, "School of Computer Applications": .62,
              "School of Biotechnology": .42, "School of Applied Sciences": .48, "School of Chemical Engineering": .66,
              "School of Aerospace Engineering": .80, "School of Architecture and Planning": .45, "Others": .55}


def pick(weights, n):
    k = list(weights)
    p = np.array([weights[x] for x in k], float)
    return np.array(k, dtype=object)[rng.choice(len(k), n, p=p / p.sum())]


school = pick(SCHOOLS, N)
year = pick(YEARS, N)
pg, y1, y3, y4 = (year == "Postgraduate"), (year == "1st year"), (year == "3rd year"), (year == "4th year")

res = np.empty(N, dtype=object)
for i in range(N):
    w = {"Hostel": 70, "Home (with family)": 15, "Off-campus rented": 15}
    if y1[i]:
        w = {"Hostel": 82, "Home (with family)": 13, "Off-campus rented": 5}
    elif pg[i]:
        w = {"Hostel": 40, "Home (with family)": 18, "Off-campus rented": 42}
    elif y4[i]:
        w = {"Hostel": 58, "Home (with family)": 15, "Off-campus rented": 27}
    res[i] = pick(w, 1)[0]
hostel, home, offc = res == "Hostel", res == "Home (with family)", res == "Off-campus rented"

u = rng.random(N)
male_p = np.array([MALE_SHARE[s] for s in school])
gender = np.where(u < .04, "Prefer not to say", np.where(u < .052, "Other",
                  np.where(rng.random(N) < male_p, "Male", "Female"))).astype(object)
gender[rng.random(N) < .025] = ""                       # optional question left blank
male, female = gender == "Male", gender == "Female"

# --------------------------------------------------------------------------------------------- hidden traits
# order: academic engagement, digital overuse, social connectedness, routine, money pressure, emotional baseline
R = np.array([[1.00, -.35, .15, .30, -.10, .10],
              [-.35, 1.00, -.15, -.35, .10, -.25],
              [.15, -.15, 1.00, .30, -.10, .30],
              [.30, -.35, .30, 1.00, -.05, .20],
              [-.10, .10, -.10, -.05, 1.00, -.15],
              [.10, -.25, .30, .20, -.15, 1.00]])
A, D, S, L, F, E = rng.multivariate_normal(np.zeros(6), R, N).T
D = D + .25 * hostel - .30 * pg + .10 * y1                 # hostel life and first-year freedom; PGs a bit calmer
F = F + .45 * offc - .25 * home + .15 * pg
S = S + .30 * home - .20 * y1 + .10 * y4
A = A + .15 * pg + .10 * y4 - .10 * (school == "School of Computer Science & Engineering")
noise = lambda s=1.0: rng.normal(0, s, N)                  # noqa: E731


def cut(score, labels, shares):
    """Ordered answer bands with realistic (unequal) shares: cut the score at the matching quantiles."""
    shares = np.asarray(shares, float)
    q = np.quantile(score, np.cumsum(shares / shares.sum())[:-1])
    return np.array(labels, dtype=object)[np.searchsorted(q, score)]


def likert(score, shares=(10, 20, 33, 27, 10)):
    return cut(score, ["1", "2", "3", "4", "5"], shares)


style = rng.normal(0, .35, N)                              # agree-to-everything tendency, applies to 1-5 items
out = {"Q1": year, "Q2": school, "Q3": res, "Q4": gender}

out["Q5"] = cut(.75 * A + .05 * E - .15 * D + noise(.6) + .15 * pg, C.ORDER["Q5"], [6, 17, 32, 30, 15])
out["Q6"] = cut(.6 * A - .30 * D + .10 * hostel + .15 * y1 + noise(.7), C.ORDER["Q6"], [5, 18, 50, 27])
study = .55 * A - .20 * D + .35 * pg + .20 * y3 - .25 * y4 + noise(.8)
out["Q7"] = cut(study, C.ORDER["Q7"], [22, 38, 30, 10])
workload = .45 * A + .25 * E - .25 * F - .30 * (school == "School of Computer Science & Engineering") - .25 * y3 + noise(.8)
out["Q8"] = likert(workload + style, (9, 22, 35, 26, 8))
back = -.70 * A + .25 * D + noise(.7)
back[y1] = -9                                              # no university exams cleared yet = no backlogs
back = back + .15 * y3 + .20 * y4
out["Q9"] = cut(back, C.ORDER["Q9"], [72, 21, 7])

late = .75 * D + .25 * hostel + .10 * male - .20 * home + noise(.6)
out["Q20"] = cut(late, C.ORDER["Q20"], [12, 25, 28, 35])
sleep_s = .45 * L - .55 * late - .15 * y4 + .20 * home + noise(.7)
out["Q10"] = cut(sleep_s, C.ORDER["Q10"], [7, 24, 37, 23, 9])
out["Q11"] = cut(.80 * D + .10 * male + noise(.55), C.ORDER["Q11"], [15, 40, 30, 15])
ex = .75 * L + .25 * male - .15 * y4 + noise(.65)
out["Q12"] = cut(ex, C.ORDER["Q12"], [28, 35, 22, 15])
clubs = .45 * L + .40 * S + .25 * (year == "2nd year") + .10 * y1 - .45 * y4 - .55 * pg + noise(.7)
out["Q14"] = cut(clubs, C.ORDER["Q14"], [35, 42, 23])
friends = .70 * S + .20 * clubs - .25 * y1 - .10 * D + noise(.6)
out["Q13"] = cut(friends, C.ORDER["Q13"], [9, 46, 45])
job = .40 * F + 1.6 * y4 + 1.1 * pg + .20 * offc - .8 * y1 + noise(.9)
out["Q15"] = cut(job, C.ORDER["Q15"], [83, 17])
money = .85 * F + .15 * (out["Q15"] == "Yes") - .10 * E + noise(.5)
out["Q16"] = likert(money + .5 * style, (18, 25, 27, 19, 11))
out["Q17"] = likert(.80 * S + .20 * E + .25 * home + noise(.55) + style, (5, 12, 28, 35, 20))
knows = .30 * S + .45 * (year == "2nd year") + .65 * y3 + .80 * y4 + .55 * pg - .40 * y1 + noise(1.0)
out["Q18"] = cut(knows, C.ORDER["Q18"], [62, 38])
social = .75 * D + .20 * female - .35 * pg + .10 * y1 + noise(.6)
out["Q19"] = cut(social, C.ORDER["Q19"], [10, 27, 35, 18, 10])
for q, ld, shares in [("Q21", .70, (12, 20, 28, 25, 15)), ("Q22", .60, (20, 25, 25, 18, 12)),
                      ("Q23", .55, (15, 22, 28, 22, 13)), ("Q24", .60, (10, 18, 30, 26, 16))]:
    extra = -.20 * E if q in ("Q22", "Q23") else 0          # anxiety-flavoured items also follow mood
    out[q] = likert(ld * D + extra + noise(np.sqrt(1 - ld ** 2)) + .6 * style, shares)

# --------------------------------------------------------------------------------------------- well-being
code = lambda q: np.array([C.ORDER[q].index(v) for v in out[q]])   # noqa: E731
sleep_c, ex_c, back_c = code("Q10"), code("Q12"), code("Q9")
few_friends = code("Q13") == 0
heavy_phone = code("Q20") == 3
W = (.30 * S + .20 * L - .28 * D - .25 * F + .07 * A + .38 * E
     - .35 * (sleep_c == 0) - .12 * (sleep_c == 1)              # very short sleep hurts more than linearly
     - .30 * (back_c == 2)                                     # 3+ backlogs
     - .35 * (few_friends & heavy_phone)                        # interaction: isolated AND online late
     - .15 * y4 - .10 * y3 + .08 * home - .05 * hostel
     - .10 * (school == "School of Computer Science & Engineering")
     + noise(1.0))
W = (W - W.mean()) / W.std()
base = {"W1": 2.95, "W2": 2.55, "W3": 2.65, "W4": 2.35, "W5": 2.90}   # "calm" and "woke up rested" are rated lowest
for w in C.WHO5:
    v = base[w] + 1.15 * W + rng.normal(0, .85, N)
    if w == "W4":
        v = v + .30 * (sleep_c - 2)
    if w == "W3":
        v = v + .22 * (ex_c - 1.2)
    if w == "W5":
        v = v + .15 * (code("Q14") - 1)
    out[w] = np.clip(np.round(v), 0, 5).astype(int).astype(str)

df = pd.DataFrame({COL[k]: v for k, v in out.items()})

# --------------------------------------------------------------------------------------------- response styles and mess
likert_cols = [COL[q] for q in C.SCALE_1_5]
who_cols = [COL[w] for w in C.WHO5]
straight = rng.choice(N, int(.022 * N), replace=False)           # same answer down every grid
for i in straight:
    df.loc[i, likert_cols] = str(rng.choice([3, 3, 4, 5, 1]))
    df.loc[i, who_cols] = str(rng.choice([2, 3, 3, 4, 5]))
careless = rng.choice(np.setdiff1d(np.arange(N), straight), int(.012 * N), replace=False)
for q in C.BEHAVIOUR + C.WHO5:                                    # random clickers
    labels = C.ORDER.get(q, ["1", "2", "3", "4", "5"] if q in C.SCALE_1_5 else [str(i) for i in range(6)])
    df.loc[careless, COL[q]] = rng.choice(labels, len(careless))

skippable = [COL[q] for q in C.BEHAVIOUR]
for c in skippable:                                               # an occasional skipped question
    p = .012 if c.startswith(("Q16", "Q15", "Q5.")) else .005
    df.loc[rng.random(N) < p, c] = ""

messy = rng.random(N) < .03                                       # typed/edited exports: odd capitals and spaces
for c in [COL["Q1"], COL["Q3"], COL["Q10"], COL["Q19"]]:
    m = messy & (rng.random(N) < .5)
    df.loc[m, c] = [rng.choice([v.lower(), v.upper(), " " + v, v + "  "]) for v in df.loc[m, c]]

alphabet = np.array(list(string.ascii_uppercase.replace("O", "").replace("I", "") + "23456789"))
codes = set()
while len(codes) < N:
    codes.add("".join(rng.choice(alphabet, 6)))
df.insert(0, COL["Code"], sorted(codes, key=lambda _: rng.random()))
df.insert(0, COL["Consent"], "I agree")

# a handful of rows the cleaning step must remove, keeping the file at exactly N rows
n_dup, n_nocons, n_partial = 14, 9, 7
idx = rng.choice(N, n_dup + n_nocons + n_partial, replace=False)
dup_rows, noc_rows, part_rows = idx[:n_dup], idx[n_dup:n_dup + n_nocons], idx[n_dup + n_nocons:]
src = rng.choice(np.setdiff1d(np.arange(N), idx), n_dup, replace=False)
for d, s in zip(dup_rows, src):                                   # resubmitted the form with the same code
    df.loc[d] = df.loc[s]
    q = rng.choice(likert_cols)
    df.loc[d, q] = str(min(5, int(df.loc[d, q] or 3) + 1))
df.loc[noc_rows, COL["Consent"]] = "I do not agree"
df.loc[noc_rows, [c for c in HEADER if c not in (COL["Consent"], COL["Code"])]] = ""
df.loc[part_rows, who_cols[2:]] = ""                              # gave up before finishing WHO-5

df = df.sample(frac=1, random_state=SEED).reset_index(drop=True)[HEADER]
df.to_csv(OUT, index=False)
print(f"wrote {OUT} ({len(df)} rows; expect about {N - n_dup - n_nocons - n_partial} after cleaning)")

"""Generate a synthetic survey WITH planted structure, same schema as the uploaded file.

Why: the original synthetic file is uniform random noise (RF cross-validated AUC ~0.50,
all correlations with WHO-5 ~0), so a correct pipeline shows chance-level models and
lift ~1 rules. This file plants known relationships so the pipeline can be validated:
if the models/rules do NOT recover the planted signal, the pipeline is broken.

Planted (so you can check the dashboard against it):
  - more digital strain / late-night phone / social media  -> lower well-being
  - academic pressure (backlogs, low attendance, workload) -> lower well-being
  - social support, friends, exercise, sleep               -> higher well-being
  - small cohort effects: School of Computer Science & Engineering (-), 3rd year (-)
  - NO gender effect (so the fairness view should look balanced)

Usage:  python scripts/generate_synthetic.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import config as C  # noqa: E402

SRC = C.ROOT / "data" / "student_wellbeing_synthetic_1000.csv"
OUT = C.ROOT / "data" / "student_wellbeing_synthetic_signal.csv"
N, SEED = 1000, 42
rng = np.random.default_rng(SEED)


def band(z, labels):
    """Cut a continuous score into len(labels) equal-frequency ordered bands."""
    cuts = np.quantile(z, np.linspace(0, 1, len(labels) + 1)[1:-1])
    return np.array(labels, dtype=object)[np.searchsorted(cuts, z)]


def obs(latent, loading):
    """An observed attribute = loading * latent + independent noise."""
    return loading * latent + np.sqrt(1 - loading ** 2) * rng.normal(size=N)


src = pd.read_csv(SRC, dtype=str, keep_default_na=False, na_values=[""])
cols = {c.split(".")[0]: c for c in src.columns if c.split(".")[0] in
        ["Consent", "Code"] + [f"Q{i}" for i in range(1, 25)] + C.WHO5}
schools = sorted(src[cols["Q2"]].unique())

d, a, s, l = (rng.normal(size=N) for _ in range(4))   # digital strain, academic pressure, support, lifestyle
five = ["1", "2", "3", "4", "5"]
out = {}
out["Q1"] = rng.choice(C.ORDER["Q1"], N)
out["Q2"] = rng.choice(schools, N)
out["Q3"] = rng.choice(["Hostel", "Home (with family)", "Off-campus rented"], N)
out["Q4"] = rng.choice(["Male", "Female", "Other", "Prefer not to say"], N)

out["Q5"] = band(obs(-a, .5), C.ORDER["Q5"]);  out["Q6"] = band(obs(-a, .5), C.ORDER["Q6"])
out["Q7"] = band(rng.normal(size=N) + .2 * a, C.ORDER["Q7"])
out["Q8"] = band(obs(-a, .6), five);           out["Q9"] = band(obs(a, .6), C.ORDER["Q9"])
q20 = obs(d, .6)
out["Q20"] = band(q20, C.ORDER["Q20"])
out["Q10"] = band(.5 * l - .5 * q20 + .7 * rng.normal(size=N), C.ORDER["Q10"])
out["Q11"] = band(obs(d, .4), C.ORDER["Q11"]); out["Q12"] = band(obs(l, .6), C.ORDER["Q12"])
out["Q13"] = band(.5 * s + .4 * l + .6 * rng.normal(size=N), C.ORDER["Q13"])
out["Q14"] = band(obs(l, .5), C.ORDER["Q14"]); out["Q15"] = band(obs(a, .15), C.ORDER["Q15"])
out["Q16"] = band(.35 * a + .3 * d + .7 * rng.normal(size=N), five)
out["Q17"] = band(obs(s, .7), five);           out["Q18"] = band(obs(s, .2), C.ORDER["Q18"])
out["Q19"] = band(obs(d, .6), C.ORDER["Q19"])
for q, ld in [("Q21", .6), ("Q22", .55), ("Q23", .5), ("Q24", .55)]:
    out[q] = band(obs(d, ld), five)

z = -.50 * d - .40 * a + .40 * s + .35 * l + .8 * rng.normal(size=N)
z += np.where(out["Q2"] == "School of Computer Science & Engineering", -.25, 0)
z += np.where(out["Q1"] == "3rd year", -.20, 0)
z += np.where(out["Q3"] == "Hostel", -.10, 0)
z = (z - z.mean()) / z.std()
for w in C.WHO5:   # WHO-5 items: shared latent + item noise, clipped to 0..5
    out[w] = np.clip(np.round(2.7 + 1.1 * z + rng.normal(size=N)), 0, 5).astype(int).astype(str)

df = pd.DataFrame({cols[k]: v for k, v in out.items()})
df.insert(0, cols["Code"], [f"SYN-{i:04d}" for i in range(1, N + 1)])
df.insert(0, cols["Consent"], "I agree")
df = df[list(src.columns)]
df.to_csv(OUT, index=False)
print(f"wrote {OUT} ({len(df)} rows)")

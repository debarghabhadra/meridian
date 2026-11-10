"""Central configuration. Everything dataset-specific lives here, so swapping the
synthetic CSV for a real one means editing this file (or env vars), not the code."""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"

# ---- runtime settings (override with environment variables) -----------------
K = int(os.getenv("MERIDIAN_K", "5"))                       # k-anonymity threshold
if K < 5:
    raise ValueError("MERIDIAN_K must be at least 5 (project requirement: k-anonymity with k >= 5).")
DATA_FILE = Path(os.getenv("MERIDIAN_DATA", ROOT / "data" / "student_wellbeing_synthetic_signal.csv"))
DB_FILE = Path(os.getenv("MERIDIAN_DB", ROOT / "data" / "meridian.db"))
PROVENANCE = os.getenv("MERIDIAN_PROVENANCE", "synthetic")  # "synthetic" | "real"
ROUND_LABEL = os.getenv("MERIDIAN_ROUND", "Synthetic-R1")
JWT_SECRET = os.getenv("MERIDIAN_SECRET", "dev-only-change-me")
JWT_HOURS = 8
# ---- deployment ----
ENV = os.getenv("MERIDIAN_ENV", "development").lower()             # "production" turns on the start-up safety checks
PRODUCTION = ENV == "production"
HOST = os.getenv("MERIDIAN_HOST", "0.0.0.0" if PRODUCTION else "127.0.0.1")
PORT = int(os.getenv("PORT") or os.getenv("MERIDIAN_PORT") or 8000)   # PORT is what most hosting platforms set
SEED_DEMO_USERS = os.getenv("MERIDIAN_DEMO_USERS", "0" if PRODUCTION else "1") == "1"   # the four published demo accounts
PUBLIC_DEMO = os.getenv("MERIDIAN_PUBLIC_DEMO", "0") == "1"           # 1 = the sign-in page offers "Try the demo" (read-only, synthetic data only)
DEMO_EMAIL = "visitor@meridian.local"
ADMIN_EMAIL = os.getenv("MERIDIAN_ADMIN_EMAIL", "")                   # first admin account for a production database
ADMIN_PASSWORD = os.getenv("MERIDIAN_ADMIN_PASSWORD", "")
MINING_SCOPED = os.getenv("MERIDIAN_MINING_SCOPED", "0") == "1"  # 1 = coordinators mine only their program
FACTOR_COLLAPSE_BELOW = 400   # below this many responses, Factors merges neighbouring bands
MIN_ROWS_ML = 100        # below this, clustering / classification refuse to run
MAX_DIMS = 3             # max dimensions in one cohort breakdown
COUNT_ROUND = 5          # every group size shown to a user is rounded to a multiple of this (see privacy.py)
RATE_LIMIT_QUERIES = int(os.getenv("MERIDIAN_RATE_LIMIT", "400"))   # cohort-style queries per user per window
RATE_WINDOW_S = 600
PBKDF2_ITERS = int(os.getenv("MERIDIAN_PBKDF2", "600000"))
MIN_PASSWORD = 10


def check_production():
    """Refuse to start a production server with settings that would be unsafe on a network. Returns a list of problems."""
    problems = []
    if not PRODUCTION:
        return problems
    if JWT_SECRET == "dev-only-change-me" or len(JWT_SECRET) < 32:
        problems.append("MERIDIAN_SECRET must be set to a random string of at least 32 characters "
                        "(e.g. python -c \"import secrets; print(secrets.token_urlsafe(48))\").")
    if PBKDF2_ITERS < 200_000:
        problems.append("MERIDIAN_PBKDF2 must not be lowered below 200000 in production.")
    if ADMIN_PASSWORD and len(ADMIN_PASSWORD) < MIN_PASSWORD:
        problems.append(f"MERIDIAN_ADMIN_PASSWORD must be at least {MIN_PASSWORD} characters.")
    return problems
MAX_MISSING_COL = 0.20   # an upload is rejected if any question is more than this share blank

# ---- questionnaire schema ---------------------------------------------------
# Columns are matched by their Q/W code (e.g. "Q10."), not by the header wording,
# so rewording a question in a later survey round does not break the loader.
ORDER = {  # ordered labels; code = position in this list
    "Q1": ["1st year", "2nd year", "3rd year", "4th year", "Postgraduate"],
    "Q5": ["Below 6", "6 to 7", "7 to 8", "8 to 9", "9 or above"],
    "Q6": ["Below 60%", "60 to 75%", "75 to 90%", "Above 90%"],
    "Q7": ["Less than 5", "5 to 10", "10 to 20", "More than 20"],
    "Q9": ["0", "1 to 2", "3 or more"],
    "Q10": ["Less than 5 hours", "5 to 6 hours", "6 to 7 hours", "7 to 8 hours", "More than 8 hours"],
    "Q11": ["Less than 2 hours", "2 to 4 hours", "4 to 6 hours", "More than 6 hours"],
    "Q12": ["0 days", "1 to 2 days", "3 to 4 days", "5 or more days"],
    "Q13": ["0", "1 to 2", "3 or more"],
    "Q14": ["None", "Occasional", "Regular"],      # "None" is a real answer, not a missing value
    "Q15": ["No", "Yes"],
    "Q18": ["No", "Yes"],
    "Q19": ["Less than 1 hour", "1 to 2 hours", "2 to 4 hours", "4 to 6 hours", "More than 6 hours"],
    "Q20": ["0 nights", "1 to 2 nights", "3 to 4 nights", "5 to 7 nights"],
}
SCALE_1_5 = ["Q8", "Q16", "Q17", "Q21", "Q22", "Q23", "Q24"]   # code = the number 1..5
NOMINAL = ["Q2", "Q3", "Q4"]                                    # program, residence, gender
WHO5 = ["W1", "W2", "W3", "W4", "W5"]                           # 0..5 each
# A Google Forms export gives the WHO-5 grid as text labels; the synthetic files use numbers. Both are accepted.
WHO_LABELS = {"At no time": "0", "Some of the time": "1", "Less than half of the time": "2",
              "More than half of the time": "3", "Most of the time": "4", "All of the time": "5"}
MAX_UPLOAD_BYTES = 10_000_000
BEHAVIOUR = [f"Q{i}" for i in range(5, 25)]                     # predictors / mining features
RISK_CUTOFF = 50                                                # WHO-5 index < 50 -> "elevated"

SHORT = {
    "Q5": "CGPA", "Q6": "Attendance", "Q7": "Study hours", "Q8": "Workload manageable",
    "Q9": "Backlogs", "Q10": "Sleep", "Q11": "Screen time", "Q12": "Exercise",
    "Q13": "Close friends", "Q14": "Clubs", "Q15": "Part-time job", "Q16": "Finance stress",
    "Q17": "Support", "Q18": "Knows services", "Q19": "Social media", "Q20": "Phone after midnight",
    "Q21": "Checks phone in class", "Q22": "Anxious without phone", "Q23": "Failed to cut down",
    "Q24": "Notification disruption",
}
DOMAIN = {**{f"Q{i}": "Academic" for i in range(5, 10)},
          **{f"Q{i}": "Life" for i in range(10, 19)},
          **{f"Q{i}": "Digital" for i in range(19, 25)}}

# Dimension registry: API key -> (question code, display name)
DIMENSIONS = {
    "program": ("Q2", "Program / School"), "year": ("Q1", "Year of study"),
    "residence": ("Q3", "Residence"), "gender": ("Q4", "Gender"),
    "faculty": ("Q2", "Faculty (program group)"), "stage": ("Q1", "Stage (year group)"),
    **{SHORT[c].lower().replace(" ", "_"): (c, SHORT[c]) for c in BEHAVIOUR},
}
QUASI_IDENTIFIERS = ["program", "year", "residence", "gender"]
FILTERABLE = QUASI_IDENTIFIERS
DERIVED = ["faculty", "stage"]        # concept hierarchies: roll-ups of program and year, group-by only

# Concept hierarchies. program -> faculty is rule-based (first match wins); a value that already is a
# faculty-level name (the survey form's own groups) maps to itself, so a real survey is unchanged.
GROUP_NAMES = {"Engineering", "Science", "Commerce", "Arts", "Other"}
FACULTY_RULES = [(r"engineering", "Engineering"), (r"science|biotech", "Sciences"),
                 (r"architecture|planning", "Architecture & Planning"), (r"computer applications|computing", "Computing")]
STAGE_MAP = {"1st year": "Early years", "2nd year": "Early years", "3rd year": "Later years",
             "4th year": "Later years", "Postgraduate": "Postgraduate"}
STAGE_ORDER = ["Early years", "Later years", "Postgraduate"]


def faculty_of(program):
    if program in GROUP_NAMES:
        return program
    for pattern, name in FACULTY_RULES:
        if re.search(pattern, program, re.I):
            return name
    return program


def sql_column(key):
    """SQL column in v_response for a dimension key (identifiers come ONLY from here)."""
    code = DIMENSIONS[key][0]
    return {"program": "program", "year": "year", "residence": "residence", "gender": "gender",
            "faculty": "faculty", "stage": "stage"}.get(key, code.lower())


def label_of(code, value):
    """Decode a stored integer code into its human-readable band label."""
    if code in ORDER:
        return ORDER[code][int(value)]
    return f"{int(value)}/5"

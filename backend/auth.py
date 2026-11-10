"""Local auth: pbkdf2 passwords, HS256 JWTs, revocable tokens, per-dataset coordinator scopes, query log + rate limit."""
import hashlib
import hmac
import os
import sqlite3
import time
from collections import defaultdict

import jwt

from . import config as C

ROLES = ("admin", "welfare_lead", "academic_coordinator", "researcher")
# DEV-ONLY demo accounts, created on first run. The app nags until each password is changed.
DEMO_USERS = [
    ("admin@meridian.local", "admin123", "admin", "Admin"),
    ("welfare@meridian.local", "welfare123", "welfare_lead", "Welfare Lead"),
    ("coordinator@meridian.local", "coord123", "academic_coordinator", "Academic Coordinator"),
    ("researcher@meridian.local", "research123", "researcher", "Researcher"),
]
DEMO_PASSWORDS = {pw for _, pw, _, _ in DEMO_USERS}
_FAILS = defaultdict(list)       # email -> timestamps of recent failed logins
_QUERIES = defaultdict(list)     # email -> timestamps of recent cohort-style queries
MAX_FAILS, WINDOW_S = 5, 600
MIN_PASSWORD = C.MIN_PASSWORD


def _hash(password, salt, iters):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iters).hex()


def connect():
    return sqlite3.connect(C.DB_FILE)


def init(default_scope=None, provenance=None):
    """Create/upgrade auth tables and seed the demo users once."""
    con = connect()
    con.execute("CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, salt BLOB, pw_hash TEXT, role TEXT, name TEXT, program_scope TEXT)")
    have = {r[1] for r in con.execute("PRAGMA table_info(users)")}
    for col, ddl in (("iters", "INTEGER DEFAULT 120000"), ("token_version", "INTEGER DEFAULT 1"),
                     ("must_change", "INTEGER DEFAULT 0"), ("disabled", "INTEGER DEFAULT 0")):
        if col not in have:
            con.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
    con.execute("CREATE TABLE IF NOT EXISTS scopes (email TEXT, provenance TEXT, program TEXT, PRIMARY KEY (email, provenance))")
    con.execute("CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY, ts REAL, actor TEXT, action TEXT, detail TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS query_log (id INTEGER PRIMARY KEY, ts REAL, email TEXT, endpoint TEXT, params TEXT)")
    if not con.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        if C.SEED_DEMO_USERS:                                  # development / demo: the four published accounts (flagged until changed)
            for email, pw, role, name in DEMO_USERS:
                salt = os.urandom(16)
                con.execute("INSERT INTO users (email, salt, pw_hash, role, name, program_scope, iters, must_change) VALUES (?,?,?,?,?,?,?,1)",
                            (email, salt, _hash(pw, salt, C.PBKDF2_ITERS), role, name, default_scope if role == "academic_coordinator" else None, C.PBKDF2_ITERS))
        if C.ADMIN_EMAIL and C.ADMIN_PASSWORD:                 # production: one real admin from the environment
            salt = os.urandom(16)
            con.execute("INSERT OR REPLACE INTO users (email, salt, pw_hash, role, name, program_scope, iters, must_change) VALUES (?,?,?,?,?,?,?,0)",
                        (C.ADMIN_EMAIL.strip().lower(), salt, _hash(C.ADMIN_PASSWORD, salt, C.PBKDF2_ITERS), "admin", "Administrator", None, C.PBKDF2_ITERS))
    else:       # database from an older version: flag demo accounts whose password is still the published one
        for email, pw, _, _ in DEMO_USERS:
            row = con.execute("SELECT salt, pw_hash, iters FROM users WHERE email=?", (email,)).fetchone()
            if row and hmac.compare_digest(_hash(pw, row[0], row[2] or 120000), row[1]):
                con.execute("UPDATE users SET must_change=1 WHERE email=?", (email,))
    if C.PUBLIC_DEMO:                                          # one read-only visitor account; nobody knows its password
        if not con.execute("SELECT 1 FROM users WHERE email=?", (C.DEMO_EMAIL,)).fetchone():
            salt = os.urandom(16)
            con.execute("INSERT INTO users (email, salt, pw_hash, role, name, program_scope, iters, must_change) VALUES (?,?,?,?,?,?,?,0)",
                        (C.DEMO_EMAIL, salt, _hash(os.urandom(24).hex(), salt, C.PBKDF2_ITERS), "researcher", "Demo visitor", None, C.PBKDF2_ITERS))
    if provenance and default_scope and not con.execute("SELECT 1 FROM scopes LIMIT 1").fetchone():
        for (email, scope) in con.execute("SELECT email, program_scope FROM users WHERE role='academic_coordinator' AND program_scope IS NOT NULL").fetchall():
            con.execute("INSERT OR IGNORE INTO scopes VALUES (?,?,?)", (email, provenance, scope))
    con.commit()
    con.close()


# ------------------------------------------------------------------ scopes (coordinators)
def scope_for(email, provenance):
    con = connect()
    row = con.execute("SELECT program FROM scopes WHERE email=? AND provenance=?", (email, provenance)).fetchone()
    con.close()
    return row[0] if row else None


def ensure_scopes(provenance, programs):
    """Every coordinator needs a program that exists in the active dataset's provenance; assign the first one if not."""
    moved = []
    if not programs:
        return moved
    con = connect()
    for (email,) in con.execute("SELECT email FROM users WHERE role='academic_coordinator'").fetchall():
        row = con.execute("SELECT program FROM scopes WHERE email=? AND provenance=?", (email, provenance)).fetchone()
        if row is None or row[0] not in programs:
            con.execute("INSERT OR REPLACE INTO scopes VALUES (?,?,?)", (email, provenance, programs[0]))
            moved.append({"email": email, "provenance": provenance, "from": row[0] if row else None, "to": programs[0]})
    con.commit()
    con.close()
    return moved


# ------------------------------------------------------------------ audit + query governance
def audit(actor, action, detail=""):
    con = connect()
    con.execute("INSERT INTO audit_log (ts, actor, action, detail) VALUES (?,?,?,?)", (time.time(), actor, action, detail))
    con.commit()
    con.close()


def rate_check(email):
    now = time.time()
    _QUERIES[email] = [t for t in _QUERIES[email] if now - t < C.RATE_WINDOW_S]
    limit = C.RATE_LIMIT_QUERIES * (5 if email == C.DEMO_EMAIL else 1)     # all demo visitors share one account
    if len(_QUERIES[email]) >= limit:
        raise RuntimeError("rate")
    _QUERIES[email].append(now)


def log_query(email, endpoint, params):
    con = connect()
    con.execute("INSERT INTO query_log (ts, email, endpoint, params) VALUES (?,?,?,?)",
                (time.time(), email, endpoint, "&".join(f"{k}={v}" for k, v in sorted(params.items()) if v)[:300]))
    con.commit()
    con.close()


def query_summary():
    con = connect()
    now = time.time()
    rows = con.execute("SELECT email, COUNT(*), SUM(ts > ?), COUNT(DISTINCT endpoint || '?' || params), MAX(ts) FROM query_log "
                       "WHERE ts > ? GROUP BY email ORDER BY COUNT(*) DESC", (now - 3600, now - 86400)).fetchall()
    con.close()
    return [{"email": r[0], "last_24h": r[1], "last_hour": r[2] or 0, "distinct_queries": r[3], "last_seen": r[4]} for r in rows]


# ------------------------------------------------------------------ login / tokens / passwords
def _token(email, role, name, ver):
    return jwt.encode({"email": email, "role": role, "name": name, "ver": ver, "exp": time.time() + C.JWT_HOURS * 3600},
                      C.JWT_SECRET, algorithm="HS256")


def login(email, password):
    """Return (token, user_dict) or raise PermissionError / RuntimeError('rate')."""
    email = (email or "").strip().lower()
    now = time.time()
    _FAILS[email] = [t for t in _FAILS[email] if now - t < WINDOW_S]
    if len(_FAILS[email]) >= MAX_FAILS:
        raise RuntimeError("rate")
    con = connect()
    row = con.execute("SELECT salt, pw_hash, role, name, iters, token_version, must_change, disabled FROM users WHERE email=?", (email,)).fetchone()
    ok = row is not None and not row[7] and hmac.compare_digest(_hash(password or "", row[0], row[4] or 120000), row[1])
    if not ok:
        con.close()
        _FAILS[email].append(now)
        audit(email, "login_failed")
        raise PermissionError("bad credentials")
    if (row[4] or 120000) < C.PBKDF2_ITERS:                  # upgrade old hashes on successful login
        salt = os.urandom(16)
        con.execute("UPDATE users SET salt=?, pw_hash=?, iters=? WHERE email=?", (salt, _hash(password, salt, C.PBKDF2_ITERS), C.PBKDF2_ITERS, email))
        con.commit()
    con.close()
    _FAILS[email].clear()
    audit(email, "login")
    user = {"email": email, "role": row[2], "name": row[3], "scope": None, "must_change_password": bool(row[6])}
    return _token(email, row[2], row[3], row[5] or 1), user


_DEMO_STARTS = []


def demo_login():
    """Sign in as the shared read-only visitor (only when MERIDIAN_PUBLIC_DEMO=1). Returns (token, user_dict).
    Raises PermissionError when the demo is off / unavailable and RuntimeError('rate') when started too often."""
    if not C.PUBLIC_DEMO:
        raise PermissionError("demo off")
    now = time.time()
    _DEMO_STARTS[:] = [t for t in _DEMO_STARTS if now - t < WINDOW_S]
    if len(_DEMO_STARTS) >= 120:
        raise RuntimeError("rate")
    _DEMO_STARTS.append(now)
    con = connect()
    row = con.execute("SELECT role, name, token_version FROM users WHERE email=? AND disabled=0", (C.DEMO_EMAIL,)).fetchone()
    con.close()
    if row is None:
        raise PermissionError("demo unavailable")
    audit(C.DEMO_EMAIL, "demo_login")
    user = {"email": C.DEMO_EMAIL, "role": row[0], "name": row[1], "scope": None, "must_change_password": False, "demo": True}
    return _token(C.DEMO_EMAIL, row[0], row[1], row[2] or 1), user


def verify(auth_header):
    """Authorization header -> user dict, or None. Checks the account still exists/enabled and the token is current."""
    if not auth_header or not auth_header.lower().startswith("bearer "):
        return None
    try:
        c = jwt.decode(auth_header[7:].strip(), C.JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if c.get("role") not in ROLES:
        return None
    con = connect()
    row = con.execute("SELECT role, name, token_version, must_change, disabled FROM users WHERE email=?", (c.get("email"),)).fetchone()
    con.close()
    if row is None or row[4] or (row[2] or 1) != c.get("ver", 1) or row[0] != c["role"]:
        return None
    return {"email": c["email"], "role": row[0], "name": row[1], "scope": None, "must_change_password": bool(row[3]),
            "demo": c["email"] == C.DEMO_EMAIL}


def change_password(email, old, new):
    """Returns a fresh token (all older tokens stop working). Raises PermissionError / ValueError."""
    con = connect()
    row = con.execute("SELECT salt, pw_hash, iters, role, name, token_version FROM users WHERE email=?", (email,)).fetchone()
    if row is None or not hmac.compare_digest(_hash(old or "", row[0], row[2] or 120000), row[1]):
        con.close()
        raise PermissionError("bad credentials")
    if not isinstance(new, str) or len(new) < MIN_PASSWORD:
        con.close()
        raise ValueError(f"The new password must be at least {MIN_PASSWORD} characters")
    if new == old or new in DEMO_PASSWORDS:
        con.close()
        raise ValueError("Choose a password you have not used before and that is not one of the published demo passwords")
    salt, ver = os.urandom(16), (row[5] or 1) + 1
    con.execute("UPDATE users SET salt=?, pw_hash=?, iters=?, token_version=?, must_change=0 WHERE email=?",
                (salt, _hash(new, salt, C.PBKDF2_ITERS), C.PBKDF2_ITERS, ver, email))
    con.commit()
    con.close()
    audit(email, "password_changed")
    return _token(email, row[3], row[4], ver)


# ------------------------------------------------------------------ account administration (used by scripts/manage_users.py)
def set_user(email, password, role, name=None, scope=None):
    """Create or update an account. The password must meet the same rules as in the app. Old tokens stop working."""
    email = (email or "").strip().lower()
    if role not in ROLES:
        raise ValueError("role must be one of: " + ", ".join(ROLES))
    if "@" not in email:
        raise ValueError("email must look like an email address")
    if not isinstance(password, str) or len(password) < MIN_PASSWORD or password in DEMO_PASSWORDS:
        raise ValueError(f"password must be at least {MIN_PASSWORD} characters and not a published demo password")
    con = connect()
    row = con.execute("SELECT token_version FROM users WHERE email=?", (email,)).fetchone()
    salt, ver = os.urandom(16), ((row[0] or 1) + 1) if row else 1
    con.execute("INSERT OR REPLACE INTO users (email, salt, pw_hash, role, name, program_scope, iters, token_version, must_change, disabled) "
                "VALUES (?,?,?,?,?,?,?,?,0,0)", (email, salt, _hash(password, salt, C.PBKDF2_ITERS), role, name or email.split("@")[0],
                                                 scope if role == "academic_coordinator" else None, C.PBKDF2_ITERS, ver))
    if role == "academic_coordinator" and scope:
        for prov in ("synthetic", "real"):
            con.execute("INSERT OR REPLACE INTO scopes VALUES (?,?,?)", (email, prov, scope))
    con.commit()
    con.close()
    audit("cli", "user_set", email + " " + role)


def set_disabled(email, disabled=True):
    con = connect()
    n = con.execute("UPDATE users SET disabled=?, token_version=COALESCE(token_version, 1) + 1 WHERE email=?",
                    (int(disabled), (email or "").strip().lower())).rowcount
    con.commit()
    con.close()
    audit("cli", "user_disabled" if disabled else "user_enabled", email)
    return n == 1


def list_users():
    con = connect()
    rows = con.execute("SELECT email, role, name, program_scope, must_change, disabled FROM users ORDER BY role, email").fetchall()
    con.close()
    return [{"email": r[0], "role": r[1], "name": r[2], "scope": r[3], "demo_password": bool(r[4]), "disabled": bool(r[5])} for r in rows]

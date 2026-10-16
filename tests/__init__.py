"""Tests run against a throw-away database so they never touch data/meridian.db."""
import os
import tempfile

os.environ["MERIDIAN_DB"] = os.path.join(tempfile.mkdtemp(prefix="meridian-test-"), "test.db")
os.environ.setdefault("MERIDIAN_SECRET", "test-secret")
os.environ["MERIDIAN_PBKDF2"] = "2000"      # fast password hashing in tests

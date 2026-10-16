"""Deployment settings: production refuses unsafe configuration, accounts can be managed from the command line,
and the server sends security headers."""
import http.client
import importlib
import os
import threading
import unittest
from unittest import mock

from backend import auth, config as C, server, service as S
from tests.test_features import Base


class ProductionChecks(unittest.TestCase):
    def _config(self, **env):
        with mock.patch.dict(os.environ, env, clear=False):
            return importlib.reload(C)

    def tearDown(self):
        importlib.reload(C)                       # back to the test settings for the rest of the suite

    def test_development_has_no_checks(self):
        self.assertEqual(self._config(MERIDIAN_ENV="development").check_production(), [])

    def test_production_needs_a_real_secret(self):
        c = self._config(MERIDIAN_ENV="production", MERIDIAN_SECRET="short", MERIDIAN_PBKDF2="600000")
        self.assertTrue(any("MERIDIAN_SECRET" in p for p in c.check_production()))
        self.assertEqual(c.HOST, "0.0.0.0")
        self.assertFalse(c.SEED_DEMO_USERS)

    def test_production_with_good_settings_passes(self):
        c = self._config(MERIDIAN_ENV="production", MERIDIAN_SECRET="x" * 48, MERIDIAN_PBKDF2="600000", PORT="9123")
        self.assertEqual(c.check_production(), [])
        self.assertEqual(c.PORT, 9123)


class AccountAdmin(Base):
    def test_cli_user_can_sign_in_and_be_disabled(self):
        auth.set_user("lead2@example.org", "a-long-enough-password", "welfare_lead", "Second Lead")
        st, r = S.handle("POST", "auth/login", body={"email": "LEAD2@example.org", "password": "a-long-enough-password"})
        self.assertEqual(st, 200)
        self.assertFalse(r["user"]["must_change_password"])
        tok = "Bearer " + r["token"]
        self.assertEqual(S.handle("GET", "meta", auth_header=tok)[0], 200)
        self.assertTrue(auth.set_disabled("lead2@example.org"))
        self.assertEqual(S.handle("GET", "meta", auth_header=tok)[0], 401)          # disabling revokes live tokens

    def test_cli_rejects_weak_or_demo_passwords_and_bad_roles(self):
        for args in (("x@example.org", "short", "admin"), ("x@example.org", "welfare123", "admin"), ("x@example.org", "long-enough-pass", "boss")):
            with self.assertRaises(ValueError):
                auth.set_user(*args)


class SecurityHeaders(unittest.TestCase):
    def test_headers_on_pages_and_api(self):
        srv = server.make_server(port=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            for path in ("/", "/api/health"):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
                c.request("GET", path)
                r = c.getresponse()
                r.read()
                self.assertEqual(r.status, 200)
                self.assertIn("default-src 'self'", r.getheader("Content-Security-Policy"))
                self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
                self.assertNotIn("Python", r.getheader("Server") or "")
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()

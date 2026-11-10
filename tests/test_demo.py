"""Public demo: one-click read-only sign-in, off by default, never with real data, cannot change its own password."""
import os
import unittest
from unittest import mock

from backend import auth, config as C, service as S
from tests.test_features import Base


class PublicDemo(Base):
    def setUp(self):
        super().setUp()
        self._p = mock.patch.object(C, "PUBLIC_DEMO", True)
        self._p.start()
        auth.init()

    def tearDown(self):
        self._p.stop()
        super().tearDown()

    def test_config_reports_demo(self):
        st, r = S.handle("GET", "auth/config")
        self.assertEqual((st, r), (200, {"demo": True}))

    def test_demo_signs_in_without_credentials_and_can_read(self):
        st, r = S.handle("POST", "auth/demo", body={})
        self.assertEqual(st, 200)
        self.assertEqual(r["user"]["role"], "researcher")
        self.assertTrue(r["user"]["demo"])
        hdr = "Bearer " + r["token"]
        self.assertEqual(S.handle("GET", "overview", auth_header=hdr)[0], 200)
        self.assertEqual(S.handle("GET", "meta", auth_header=hdr)[0], 200)

    def test_demo_cannot_reach_admin_or_change_password(self):
        _, r = S.handle("POST", "auth/demo", body={})
        hdr = "Bearer " + r["token"]
        self.assertEqual(S.handle("GET", "admin/audit", auth_header=hdr)[0], 403)
        st, _ = S.handle("POST", "account/password", body={"old_password": "x", "new_password": "a-long-enough-password"}, auth_header=hdr)
        self.assertEqual(st, 403)

    def test_demo_account_password_is_not_guessable(self):
        for pw in ("", "demo", "visitor", "welfare123", "research123"):
            st, _ = S.handle("POST", "auth/login", body={"email": C.DEMO_EMAIL, "password": pw})
            self.assertEqual(st, 401)

    def test_demo_refused_when_real_data_is_loaded(self):
        with mock.patch.object(S, "_active", return_value={"provenance": "real", "rows": 10}):
            st, _ = S.handle("POST", "auth/demo", body={})
        self.assertEqual(st, 403)


class DemoOffByDefault(Base):
    def test_off_by_default(self):
        self.assertFalse(C.PUBLIC_DEMO)
        self.assertEqual(S.handle("GET", "auth/config")[1], {"demo": False})
        self.assertEqual(S.handle("POST", "auth/demo", body={})[0], 404)


if __name__ == "__main__":
    unittest.main()

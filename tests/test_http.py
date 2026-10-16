import http.client
import json
import shutil
import subprocess
import threading
import unittest
from pathlib import Path

from backend import auth, server

NODE = shutil.which("node")


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.make_server(port=0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def req(self, method, path, body=None, token=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})}
        c.request(method, path, body=raw if raw is not None else (json.dumps(body) if body is not None else None), headers=headers)
        r = c.getresponse()
        data = r.read()
        return r.status, r.getheader("Content-Type"), data

    def test_serves_dashboard_files(self):
        st, ct, body = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(b"Meridian", body)
        self.assertEqual(self.req("GET", "/app.js")[0], 200)
        self.assertIn("css", self.req("GET", "/style.css")[1])

    def test_path_traversal_blocked(self):
        for p in ("/../backend/config.py", "/%2e%2e/backend/config.py", "/..%2fbackend/config.py", "/../data/meridian.db"):
            st, _, body = self.req("GET", p)
            self.assertIn(st, (400, 404), p)
            self.assertNotIn(b"JWT_SECRET", body)

    def test_login_then_api(self):
        auth._FAILS.clear()
        st, _, body = self.req("POST", "/api/auth/login", {"email": "welfare@meridian.local", "password": "welfare123"})
        self.assertEqual(st, 200)
        token = json.loads(body)["token"]
        st, ct, body = self.req("GET", "/api/overview", token=token)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["kpis"]["responses"], 1000)
        self.assertEqual(self.req("GET", "/api/overview")[0], 401)

    def test_invalid_json_is_400(self):
        self.assertEqual(self.req("POST", "/api/auth/login", raw="{not json")[0], 400)

    @unittest.skipUnless(NODE, "node not installed")
    def test_dashboard_javascript_runs_against_live_server(self):
        auth._FAILS.clear()
        script = Path(__file__).with_name("frontend_smoke.js")
        r = subprocess.run([NODE, str(script), str(self.port)], capture_output=True, text=True, timeout=240)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("SMOKE OK", r.stdout)


if __name__ == "__main__":
    unittest.main()

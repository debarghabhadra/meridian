"""The web server (standard library only):  python -m backend.server  ->  http://127.0.0.1:8000

Serves the dashboard and forwards /api/* to service.handle(). The same server is used in development, in the
test-suite and in deployment (MERIDIAN_ENV=production, behind an HTTPS reverse proxy; see docs/DEPLOY.md)."""
import json
import logging
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import auth
from . import config as C
from . import service

STATIC = C.FRONTEND_DIR.resolve()
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                               "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
}


class Handler(BaseHTTPRequestHandler):
    timeout = 60                                  # a client that stops sending cannot hold a thread for ever
    server_version = "Meridian"
    sys_version = ""

    def _send(self, status, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/json", "application/javascript")) else ""))
        self.send_header("Content-Length", str(len(data)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        if C.PRODUCTION:
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _api(self, method):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        body = None
        if method == "POST":
            length = int(self.headers.get("Content-Length") or 0)
            if length > C.MAX_UPLOAD_BYTES + 100_000:
                return self._send(413, {"error": {"status": 413, "message": "File is too large (limit 10 MB)"}})
            raw = self.rfile.read(length)
            try:
                body = json.loads(raw) if raw else None
            except ValueError:
                return self._send(400, {"error": {"status": 400, "message": "Invalid JSON"}})
        status, payload = service.handle(method, url.path[len("/api/"):], query, body, self.headers.get("Authorization"))
        self._send(status, payload)

    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            return self._api("GET")
        target = (STATIC / ("index.html" if path in ("", "/") else path.lstrip("/"))).resolve()
        if STATIC not in target.parents and target != STATIC or not target.is_file():   # blocks ../ traversal
            return self._send(404, {"error": {"status": 404, "message": "Not found"}})
        self._send(200, target.read_bytes(), mimetypes.guess_type(target.name)[0] or "application/octet-stream")

    def do_POST(self):
        if urlparse(self.path).path.startswith("/api/"):
            return self._api("POST")
        self._send(404, {"error": {"status": 404, "message": "Not found"}})

    def log_message(self, fmt, *args):
        logging.getLogger("meridian.http").info(fmt, *args)


def make_server(host=None, port=None):
    service.init()
    srv = ThreadingHTTPServer((host or C.HOST, C.PORT if port is None else port), Handler)
    srv.daemon_threads = True
    return srv


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    problems = C.check_production()
    if problems:
        sys.exit("Refusing to start in production:\n  - " + "\n  - ".join(problems))
    port = int(sys.argv[1]) if len(sys.argv) > 1 else C.PORT
    srv = make_server(port=port)
    if C.PRODUCTION and not auth.list_users():
        sys.exit("Refusing to start in production: there is no account to sign in with. Set MERIDIAN_ADMIN_EMAIL and "
                 "MERIDIAN_ADMIN_PASSWORD (the first admin is created on start), or run: python -m scripts.manage_users add ...")
    shown = "127.0.0.1" if C.HOST in ("0.0.0.0", "") else C.HOST
    print(f"Meridian ({C.ENV}) running at http://{shown}:{port}  (Ctrl+C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

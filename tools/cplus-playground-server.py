#!/usr/bin/env python3
"""Local native runner for docs/playground.html (stdlib only)."""
import json
import os
import shutil
import subprocess
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer

COMPILER = os.environ.get(
    "CPLUS_CC",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "bin", "clang+"),
)
if not os.path.exists(COMPILER):
    COMPILER = shutil.which("clang+") or "clang+"


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_POST(self):
        if self.path != "/run":
            self.send_response(404)
            self._cors()
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        code = payload.get("code", "")
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "main.c+")
            exe = os.path.join(tmp, "main")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(code)
            comp = subprocess.run(
                [COMPILER, "-fuse-ld=lld", src, "-o", exe],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if comp.returncode != 0:
                body = {"ok": False, "stdout": "", "stderr": comp.stderr, "exit_code": comp.returncode}
            else:
                run = subprocess.run([exe], capture_output=True, text=True, timeout=3)
                body = {"ok": True, "stdout": run.stdout, "stderr": run.stderr, "exit_code": run.returncode}
        raw = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    print(f"C+ Playground Server listening on http://127.0.0.1:8765 (using {COMPILER})")
    HTTPServer(("127.0.0.1", 8765), Handler).serve_forever()

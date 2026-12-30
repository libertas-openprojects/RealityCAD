"""Serve only bundled assets and explicitly requested local assembly operations."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import mimetypes
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Lock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "src/gui/web"
FILES = ROOT / "build/gui"
MAX_UPLOAD = 64 * 1024 * 1024
cad_lock = Lock()
solver_lock = Lock()


def queue_for(path, profile):
    """Keep long solver nominations independent of STEP previews."""
    return solver_lock if (path, profile) == ("/gate", "structural") else cad_lock


class Handler(BaseHTTPRequestHandler):
    def send(self, data, mime, status=200, model=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        if model:
            self.send_header("X-Model", model)
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        port = self.server.server_port
        host = self.headers.get("Host")
        return (
            host in (f"127.0.0.1:{port}", f"localhost:{port}")
            and self.headers.get("Origin", "http://" + host) == "http://" + host
        )

    def do_GET(self):
        if not self.local():
            return self.send_error(403)
        name = urlsplit(self.path).path[1:]
        path = WEB / "index.html" if not name else WEB / "dist" / name
        if name and (name != Path(name).name or not path.is_file()):
            return self.send_error(404)
        self.send(
            path.read_bytes(),
            mimetypes.guess_type(path)[0] or "application/octet-stream",
        )

    def do_POST(self):
        if not self.local() or self.headers.get("X-RealityCAD") != "local":
            return self.send_error(403)
        url = urlsplit(self.path)
        if url.path not in ("/open", "/gate"):
            return self.send_error(404)
        from .worker import PROFILES, VARIANTS

        args = parse_qs(url.query)
        key = args.get("model", [""])[0]
        profile = args.get("profile", ["geometry"])[0]
        size = self.headers.get("Content-Length", "0")
        if not size.isdecimal() or len(size) > 9 or int(size) > MAX_UPLOAD:
            return self.send_error(413)
        if int(size):
            if url.path != "/open":
                return self.send_error(400)
            self.connection.settimeout(45)
            data = self.rfile.read(int(size))
            if len(data) != int(size) or not data.lstrip().startswith(b"ISO-10303-21;"):
                return self.send_error(400)
            key = uuid4().hex
            (FILES / (key + ".step")).write_bytes(data)
        if key == "baseline" or key in VARIANTS:
            model = key
        elif (
            len(key) == 32
            and all(c in "0123456789abcdef" for c in key)
            and (FILES / (key + ".step")).is_file()
        ):
            model = "build/gui/" + key + ".step"
        else:
            return self.send_error(404)
        if profile not in PROFILES:
            return self.send_error(400)
        if url.path == "/gate" and profile == "structural" and key != "baseline":
            return self.send_error(400)
        with (
            queue_for(url.path, profile),
            tempfile.TemporaryDirectory(dir=FILES) as work,
        ):
            dest = Path(work) / "response.gz"
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "src.gui.worker",
                    url.path[1:],
                    model,
                    profile,
                    dest,
                ],
                cwd=ROOT,
                capture_output=True,
            )
            if result.returncode:
                print(result.stderr.decode(errors="replace")[-1200:], file=sys.stderr)
                return self.send_error(422)
            self.send(dest.read_bytes(), "application/json", model=key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not (WEB / "dist/app.js").exists():
        raise SystemExit(
            "Build the UI with npm ci --prefix src/gui/web && npm run build --prefix src/gui/web"
        )
    FILES.mkdir(parents=True, exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"RealityCAD at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()

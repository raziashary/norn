"""The visualizer's HTTP server: static files plus a small JSON API over one demo store.

Local use only: it binds 127.0.0.1, checks the Host header against DNS rebinding and requires a
custom header on every POST. It holds no credentials and calls no model.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from norn_visualizer.engine import REASONS, Refused, Studio

HERE = Path(__file__).resolve().parent
WEB = HERE.parent / "web"
RESEARCH = HERE / "research.json"
DEFAULT_ROOT = HERE.parent / ".runtime"
MAX_BODY = 64 * 1024
HEADER = "X-Norn-UI"
SECURITY = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class Handler(BaseHTTPRequestHandler):
    studio: Studio
    port: int

    # -- plumbing ----------------------------------------------------------------------------

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """One short line per request, never a body or a query string."""
        sys.stderr.write(f"{self.command} {urlparse(self.path).path} {args[1] if args else ''}\n")

    def reply(self, status: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=True).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for name, value in SECURITY.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    # -- routing -----------------------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        if not self.host_ok():
            return self.reply(HTTPStatus.FORBIDDEN, {"error": "HOST_NOT_ALLOWED"})
        url = urlparse(self.path)
        try:
            if url.path.startswith("/api/"):
                return self.reply(HTTPStatus.OK, self.api_get(url.path, parse_qs(url.query)))
            return self.static(url.path)
        except Refused as error:
            return self.reply(error.status, {"error": error.code})

    def do_POST(self) -> None:  # noqa: N802
        if not self.host_ok():
            return self.reply(HTTPStatus.FORBIDDEN, {"error": "HOST_NOT_ALLOWED"})
        if self.headers.get(HEADER) != "1":
            return self.reply(HTTPStatus.FORBIDDEN, {"error": "HEADER_REQUIRED"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= MAX_BODY:
                raise Refused("BODY_TOO_LARGE", 413)
            raw = self.rfile.read(length) or b"{}"
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise Refused("INVALID_BODY")
            return self.reply(HTTPStatus.OK, self.api_post(urlparse(self.path).path, data))
        except Refused as error:
            return self.reply(error.status, {"error": error.code})
        except ValueError, UnicodeError:
            return self.reply(HTTPStatus.BAD_REQUEST, {"error": "INVALID_BODY"})

    def api_get(self, path: str, query: dict[str, list[str]]) -> object:
        studio = self.studio
        if path == "/api/state":
            return {
                "exists": studio.exists,
                "reasons": list(REASONS),
                "namespace": "synthetic/pilot/local",
                **(studio.overview() if studio.exists else {}),
            }
        if path == "/api/records":
            return {"records": studio.read_all() if studio.exists else []}
        if path == "/api/scan":
            return studio.scan((query.get("term") or [""])[0])
        if path == "/api/research":
            return json.loads(RESEARCH.read_text(encoding="utf-8"))
        raise Refused("NOT_FOUND", 404)

    def api_post(self, path: str, data: dict[str, Any]) -> object:
        studio = self.studio
        actions = {
            "/api/create": lambda: studio.create(),
            "/api/reset": lambda: studio.reset(data.get("recreate") is not False),
            "/api/write": lambda: studio.write(data),
            "/api/project": lambda: studio.run("project"),
            "/api/recall": lambda: studio.recall(data),
            "/api/deny": lambda: studio.deny(data),
            "/api/purge": lambda: studio.purge(data),
        }
        action = actions.get(path)
        if action is None:
            raise Refused("NOT_FOUND", 404)
        if path not in {"/api/create", "/api/reset"} and not studio.exists:
            raise Refused("NO_STORE", 409)
        return action()

    def static(self, path: str) -> None:
        relative = "index.html" if path in {"", "/"} else path.lstrip("/")
        target = (WEB / relative).resolve()
        if not target.is_file() or WEB.resolve() not in target.parents:
            return self.reply(HTTPStatus.NOT_FOUND, {"error": "NOT_FOUND"})
        body = target.read_bytes()
        kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header(
            "Content-Type", f"{kind}; charset=utf-8" if kind.startswith("text") else kind
        )
        self.send_header("Content-Length", str(len(body)))
        for name, value in SECURITY.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local visualizer for Norn (synthetic data only)")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="folder for the demo store")
    args = parser.parse_args(argv)
    Handler.studio = Studio(args.root)
    Handler.port = args.port
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(
        f"Norn visualizer on http://127.0.0.1:{args.port}  (demo store: {Handler.studio.root})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

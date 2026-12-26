"""One front end and one local HTTP boundary for the personal research workstation."""

import argparse
import json
import os
import re
import secrets
import sqlite3
import subprocess
import webbrowser
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

from urllib.parse import parse_qsl

from apps.desktop.store import AlreadyOpen
from apps.terminal.engine import Workstation
from nifds.connectors.fyers import SDK_HASH
from nifds.connectors.nse import default_folder
from nifds.connectors.private import MB, Unavailable
from nifds.http_utils import check_loopback_headers, parse_content_length
from nifds.transport import StudyResponse
from nifds.version import VERSION

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
ASSETS = {
    "/": HERE / "index.html",
    "/stream.html": HERE / "stream.html",
    "/stream.js": HERE / "stream.js",
    "/market.js": HERE / "market.js",
    "/vendor.js": ROOT / "runtime" / "fyers-web-1.3.0.js",
    **{"/" + n: HERE / n for n in ("terminal.css", "workspace.js", "charts.js", "mark.svg")},
    **{
        "/" + n: HERE.parent / "desktop" / n
        for n in ("app.js", "performance.js", "shared.js", "style.css")
    },
}
MIME = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}
DESK = {"state": 0, "daily": 8 * MB, "rss": 0, "archive": 25 * MB, "minutes": 128, "purge": 0}
ENDPOINTS = {
    "setup",
    "control",
    "verify-ledger",
    "study",
    "account",
    "watch",
    "prices",
    "forecast",
    "direct",
    "connect",
    "search",
    "directory",
    "quotes",
    "open-folder",
    "fyers-start",
    "fyers-snapshot",
    "fyers-login",
    "fyers-stream",
    "get-prefs",
    "save-prefs",
    "team",
}

ALLOWED_QUERY_PARAMS = {
    "universe",
    "as_of",
    "limit",
    "search",
    "cursor",
    "status",
    "kind",
    "minutes",
    "family",
    "include_analogues",
    "instrument_id",
    "from",
    "to",
    "request_id",
}

# Explicitly bounded bridge to the optional, local PostgreSQL project. No redirects or proxies.
ROUTES = {
    "GET": r"/(?:terminal/(?:state|study|protocol|history)|v2/(?:system/status|instruments|watchlists/default|models|audit/events|paper/(?:risk|orders)|market/context|(?:forecasts|research/runs)/[0-9a-f-]{36}/export))",
    "POST": r"/(?:terminal/advance|v2/(?:paper/control|research/runs(?:/[0-9a-f-]{36}/cancel)?))",
    "PUT": r"/v2/watchlists/default",
}


def team(req):
    method, path = req["method"], req["path"]
    auth = req["authorization"]
    if (
        not isinstance(path, str)
        or not isinstance(method, str)
        or method not in ROUTES
        or any(ord(c) < 32 or ord(c) == 127 or c in " \t#" for c in path)
        or path.count("?") > 1
    ):
        raise ValueError("Check the local backend token and operation.")
    base, _, query = path.partition("?")
    if query:
        for k, _ in parse_qsl(query, keep_blank_values=True):
            if k not in ALLOWED_QUERY_PARAMS:
                raise ValueError("Unsupported query parameter.")
    if not re.fullmatch(ROUTES[method], base) or not re.fullmatch(
        r"Bearer [\w~-]{10,128}", auth
    ):
        raise ValueError("Check the local backend token and operation.")
    headers = {"Authorization": auth, "Content-Type": "application/json"}
    body = None
    if method != "GET":
        if not re.fullmatch(r"[a-f0-9-]{36}", req["id"]):
            raise ValueError("Missing operation ID")
        headers["Idempotency-Key"] = req["id"]
        body = json.dumps(req["body"], allow_nan=False).encode()
    with closing(HTTPConnection("127.0.0.1", 8000, timeout=26)) as http:
        http.request(method, path, body, headers)
        res = http.getresponse()
        if res.headers.get_content_type() not in {"application/json", "application/problem+json"}:
            raise OSError
        raw = res.read(16 * MB + 1)
        if len(raw) > 16 * MB:
            raise ValueError("Shared response too large")
        return res.status, json.loads(raw)


def serve(engine, port=0):
    key = secrets.token_urlsafe(32)
    launch = secrets.token_hex(12)
    slots = BoundedSemaphore(10)
    uploads = BoundedSemaphore(2)

    class Handler(BaseHTTPRequestHandler):
        timeout = 20

        def log_message(self, *args):
            pass

        def reply(self, status, content, mime="application/json"):
            extra = {}
            if isinstance(content, StudyResponse):
                content, extra = content.respond(self.headers.get("Accept-Encoding"))
            body = (
                content
                if isinstance(content, bytes)
                else json.dumps(content, allow_nan=False, separators=(",", ":")).encode()
            )
            self.send_response(status)
            policy = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            if self.path == "/stream.html":
                policy = f"default-src 'none'; script-src http://{host}; connect-src https://*.fyers.in wss://socket.fyers.in; frame-ancestors http://{host}; base-uri 'none'; form-action 'none'"
            for k, v in {
                "Content-Type": mime + "; charset=utf-8",
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": policy,
                "X-Launch": launch,
                **extra,
            }.items():
                self.send_header(k, v)
            try:
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True

        def do_GET(self):
            path = "/" if self.path == "/?shared" else self.path
            if path not in ASSETS or self.headers.get_all("Host") != [host]:
                return self.reply(404, {})
            asset = ASSETS[path]
            if path == "/vendor.js" and not asset.is_file():
                return self.reply(404, {})
            data = asset.read_bytes()
            if path == "/vendor.js" and sha256(data).hexdigest() != SDK_HASH:
                return self.reply(503, {})
            if path == "/":
                data = data.replace(b"__LAUNCH__", launch.encode())
            self.reply(200, data, MIME[asset.suffix])

        def do_POST(self):
            secret = self.headers.get("X-Session", "")
            if (
                not check_loopback_headers(self.headers, host, require_origin=True)
                or not secret.isascii()
                or not secrets.compare_digest(key, secret)
            ):
                return self.reply(403, dict(error="Open the private URL printed in the launcher."))
            op = self.path.removeprefix("/api/")
            if not self.path.startswith("/api/") or op not in ENDPOINTS and op not in DESK:
                return self.reply(404, dict(error="Unknown operation."))
            gate = uploads if op in ("daily", "archive") else slots
            if not gate.acquire(False):
                return self.reply(429, dict(error="Busy. Wait a moment and retry."))
            try:
                limit = DESK.get(
                    op, 65536 if op in ("team", "fyers-login", "save-prefs") else 4096
                )
                try:
                    size = parse_content_length(self.headers, limit)
                except ValueError:
                    return self.reply(413, dict(error="Check file size and upload format."))
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError("Incomplete upload.")
                if op in DESK:
                    return self.reply(200, engine.run_desk(op, raw))
                req = json.loads(raw)
                if not isinstance(req, dict):
                    raise ValueError("Invalid request")
                if op == "team":
                    return self.reply(*team(req))
                return self.reply(200, engine.run(op, req))
            except (AlreadyOpen, Unavailable) as exc:
                return self.reply(409, dict(error=str(exc)[:250]))
            except (KeyError, TypeError, UnicodeError, RecursionError, json.JSONDecodeError):
                return self.reply(400, dict(error="Check the input and try again."))
            except ValueError as exc:
                return self.reply(422, dict(error=str(exc)[:200]))
            except (OSError, sqlite3.Error):
                error = (
                    "Start the optional backend with Start-Backend.cmd and check port 8000."
                    if op == "team"
                    else "Check folder permissions, data files and the local account."
                )
                return self.reply(503, dict(error=error))
            except Exception:
                return self.reply(
                    503,
                    dict(
                        error="Could not verify the operation. Check the data source and refresh."
                    ),
                )
            finally:
                gate.release()

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    host = f"127.0.0.1:{server.server_port}"
    server.address = "http://" + host + "/#" + key
    return server


def open_window(address):
    if os.name == "nt":
        for var in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(var):
                edge = Path(os.environ[var]) / "Microsoft/Edge/Application/msedge.exe"
                if edge.is_file():
                    try:
                        subprocess.Popen([str(edge), "--app=" + address, "--window-size=1470,960"])  # noqa: S603
                        return
                    except OSError:
                        pass
    webbrowser.open(address)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--folder", type=Path, default=default_folder())
    p.add_argument("--demo", action="store_true")
    p.add_argument("--nse-direct", action="store_true")
    p.add_argument("--nse", action="store_true")
    p.add_argument("--shared", action="store_true")
    p.add_argument("--profile", type=Path)
    args = p.parse_args()
    base = args.profile or (
        Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CyberInvestors"
        if os.name == "nt"
        else Path.home() / ".cyberinvestors"
    )
    legacy_paper = ROOT / "artifacts/desktop/account.sqlite3"
    paper = (
        args.profile / "desktop/account.sqlite3"
        if args.profile
        else legacy_paper
        if legacy_paper.is_file()
        else base / "desktop/account.sqlite3"
    )
    local = (
        args.nse or (args.folder / "feed.csv").is_file() or (args.folder / "history.csv").is_file()
    )
    with (
        closing(
            Workstation(
                base,
                args.folder,
                paper,
                "direct" if args.nse_direct else "folder" if local and not args.demo else "demo",
            )
        ) as engine,
        serve(engine) as server,
    ):
        print(f"CyberInvestors {VERSION} | Private workstation | " + engine.describe()["feed"])
        print(
            "Keep this window open. Press Ctrl+C to stop. Use this private link to reopen the app."
        )
        if args.shared:
            server.address = server.address.replace("/#", "/?shared#")
        print(server.address, flush=True)
        if not args.no_browser:
            open_window(server.address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

"""Local one-user workbench. Launch with python -m apps.desktop."""

import argparse
import json
import secrets
import sqlite3
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

from apps.desktop.store import AlreadyOpen, Store, exclusive_session
from nifds.domain.paper import COSTS, backtest
from nifds.http_utils import check_loopback_headers, parse_content_length
from nifds.research.context import portable_context
from nifds.research.replay import parse, synthetic_csv
from nifds.research.study import study
from nifds.transport import StudyResponse

HERE = Path(__file__).parent
ROOT = HERE.parents[1]


@contextmanager
def serve(path, port=0):
    with exclusive_session(path), build_server(path, port) as server:
        yield server


def prepare_study():
    data = study()
    data["scanner"] = portable_context(parse(synthetic_csv()), data["events"], data["dates"])
    data["tests"] = {
        key: {cost: backtest(data, key, cost) for cost in COSTS} for key in data["runs"]
    }
    return data


def build_server(path, port):
    data = prepare_study()
    store = Store(path, data)
    study_response = StudyResponse(data)
    slots = BoundedSemaphore(10)
    launch = secrets.token_hex(12)
    csrf = secrets.token_hex(32)
    files = {
        "/": (
            "text/html; charset=utf-8",
            (HERE / "index.html")
            .read_text("utf8")
            .replace("__KEY__", csrf)
            .replace("__LAUNCH__", launch)
            .encode(),
        ),
        "/performance.js": (
            "text/javascript; charset=utf-8",
            (HERE / "performance.js").read_bytes(),
        ),
        "/app.js": ("text/javascript; charset=utf-8", (HERE / "app.js").read_bytes()),
        "/style.css": ("text/css", (HERE / "style.css").read_bytes()),
    }

    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def log_message(self, *args):
            pass

        def respond(self, status, content, mime="application/json", headers=None):
            body = (
                content
                if isinstance(content, bytes)
                else json.dumps(content, allow_nan=False).encode()
            )
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
            )
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            try:
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True

        def do_GET(self):
            if self.headers.get_all("Host") != [host]:
                return self.respond(403, {})
            if self.path == "/study":
                body, headers = study_response.respond(self.headers.get("Accept-Encoding"))
                return self.respond(200, body, headers=headers)
            if self.path in ("/account", "/verify-ledger"):
                try:
                    value = store.get() if self.path == "/account" else store.verify()
                    return self.respond(200, value, headers={"X-Launch": launch})
                except (sqlite3.Error, ValueError):
                    return self.respond(
                        409,
                        {
                            "error": "Account check failed. Stop the simulator and review the last verified backup."
                        },
                    )
            if self.path not in files:
                return self.respond(404, {})
            mime, body = files[self.path]
            self.respond(200, body, mime)

        def do_POST(self):
            if (
                self.path != "/control"
                or not check_loopback_headers(self.headers, host, require_origin=True)
                or not self.headers.get("X-Session", "").isascii()
                or not secrets.compare_digest(self.headers.get("X-Session", ""), csrf)
                or self.headers.get_content_type() != "application/json"
            ):
                return self.respond(403, {"error": "Reload the local terminal."})
            if not slots.acquire(False):
                return self.respond(429, {"error": "Busy. Wait a moment and retry."})
            try:
                length = parse_content_length(self.headers, 2048, allow_zero=False)
                request = json.loads(self.rfile.read(length))
                if not isinstance(request, dict):
                    raise ValueError("Invalid action")
                self.respond(200, store.act(request))
            except sqlite3.Error:
                return self.respond(
                    503, {"error": "Account unavailable. Check the storage folder and disk space."}
                )
            except (ValueError, TypeError) as exc:
                self.respond(409, {"error": str(exc)})
            finally:
                slots.release()

    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    host = f"127.0.0.1:{http.server_port}"
    return http


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    folder = ROOT / "artifacts" / "desktop"
    folder.mkdir(parents=True, exist_ok=True)
    print("Preparing synthetic sessions and models...", flush=True)
    try:
        with serve(folder / "account.sqlite3", args.port) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"CYBERINVESTORS   {url}   Press Ctrl+C to stop.", flush=True)
            if not args.no_browser:
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    except AlreadyOpen as error:
        parser.exit(1, f"{error}\n")
    except (sqlite3.Error, ValueError) as error:
        parser.exit(
            1,
            f"Account or study verification failed. {error}\nKeep this folder intact and review a verified backup before retrying.\n",
        )

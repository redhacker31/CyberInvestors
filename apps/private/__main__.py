"""Private market desk. One random loopback port and one capability per launch."""

import argparse
import getpass
import json
import os
import secrets
import sys
import webbrowser
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore, Lock, Thread

from apps.desktop.store import AlreadyOpen
from apps.private.service import Desk
from nifds.connectors.private import MB, Upstox
from nifds.http_utils import check_loopback_headers, parse_content_length

HERE = Path(__file__).resolve().parent


def serve(desk):
    uploads = BoundedSemaphore(2)
    key = secrets.token_urlsafe(32)
    paths = {
        "/": ("text/html", "index.html"),
        "/desk.js": ("text/javascript", "desk.js"),
        "/desk.css": ("text/css", "desk.css"),
    }
    files = {k: (mime, (HERE / file).read_bytes()) for k, (mime, file) in paths.items()}

    class Server(ThreadingHTTPServer):
        simulator = None
        lock = Lock()
        closing = False

        def open_demo(self):
            from apps.desktop.__main__ import serve as demo

            # Enter and leave the lifetime SQLite lock in the same thread.
            def run(ready):
                try:
                    with demo(desk.root / "simulator.sqlite3") as simulator:
                        with self.lock:
                            if self.closing:
                                raise ValueError("Desk is closing")
                            self.simulator = simulator
                        ready.set_result(simulator)
                        simulator.serve_forever()
                except Exception as error:
                    if ready.done():
                        raise
                    ready.set_exception(error)

            with self.lock:
                if self.closing:
                    raise ValueError("Desk is closing")
                if (
                    not hasattr(self, "future")
                    or not self.demo_thread.is_alive()
                    or (self.future.done() and self.future.exception())
                ):
                    self.future = Future()
                    self.demo_thread = Thread(target=run, args=(self.future,), daemon=True)
                    self.demo_thread.start()
                future = self.future
            simulator = future.result(timeout=90)
            return {"address": f"http://127.0.0.1:{simulator.server_port}/"}

        def server_close(self):
            with self.lock:
                self.closing = True
                simulator = self.simulator
            if simulator:
                simulator.shutdown()
            if hasattr(self, "demo_thread"):
                self.demo_thread.join(timeout=6)
            desk.close()
            super().server_close()

    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def log_message(self, *args):
            pass

        def reply(self, status, content, mime="application/json"):
            body = (
                content
                if isinstance(content, bytes)
                else json.dumps(content, allow_nan=False).encode()
            )
            self.send_response(status)
            for name, value in {
                "Content-Type": mime + "; charset=utf-8",
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }.items():
                self.send_header(name, value)
            try:
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True

        def do_GET(self):
            if self.headers.get_all("Host") != [host]:
                return self.reply(403, {})
            if self.path not in files:
                return self.reply(404, {})
            mime, body = files[self.path]
            self.reply(200, body, mime)

        def do_POST(self):
            token = self.headers.get("X-Desk", "")
            if (
                not check_loopback_headers(self.headers, host, require_origin=True)
                or not token.isascii()
                or not secrets.compare_digest(token, key)
            ):
                return self.reply(403, {"error": "Reopen the private address printed at startup."})
            limits = {
                "/archive": 25 * MB,
                "/daily": 8 * MB,
                "/minutes": 128,
                "/state": 0,
                "/rss": 0,
                "/purge": 0,
                "/simulator": 0,
            }
            if self.path not in limits:
                return self.reply(404, {"error": "Unknown desk operation."})
            upload = self.path in ("/archive", "/daily")
            if upload and not uploads.acquire(False):
                return self.reply(429, {"error": "Wait for an upload to finish."})
            try:
                try:
                    size = parse_content_length(self.headers, limits[self.path])
                except ValueError:
                    return self.reply(413, {"error": "Upload exceeds this operation’s size limit."})
                if self.path == "/simulator":
                    return self.reply(200, http.open_demo())
                if self.path != "/state":
                    body = self.rfile.read(size)
                    if len(body) != size:
                        raise ValueError("Incomplete upload")
                    desk.action(self.path[1:], body)
                return self.reply(200, desk.snapshot())
            except AlreadyOpen as error:
                return self.reply(409, {"error": str(error)})
            except (UnicodeError, json.JSONDecodeError):
                return self.reply(422, {"error": "Use a UTF-8 CSV with a valid header."})
            except ValueError as error:
                return self.reply(422, {"error": str(error)[:140] or "Select a valid operation."})
            except TimeoutError:
                return self.reply(504, {"error": "Timed out. Check the console and retry."})
            except Exception:
                return self.reply(
                    422, {"error": "Check the report format, archive integrity and folder access."}
                )
            finally:
                if upload:
                    uploads.release()

    http = Server(("127.0.0.1", 0), Handler)
    host = f"127.0.0.1:{http.server_port}"
    http.address = "http://" + host + "/#" + key
    return http


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--upstox", action="store_true")
    args = p.parse_args()
    provider = None
    if args.upstox:
        if not sys.stdin.isatty():
            p.exit(1, "Start in an interactive terminal to keep the Analytics Token hidden.\n")
        print(
            "Personal use only. Confirm market data, local analysis and news access in your account."
        )
        if input("Enter YES to enable these permissions for this session: ").strip() != "YES":
            raise SystemExit("Provider disabled.")
        keys = input("NSE equity keys separated by commas (example NSE_EQ|INE040H01021): ")
        try:
            provider = Upstox(
                getpass.getpass("Read-only Upstox Analytics Token (hidden): ").strip(),
                [k.strip() for k in keys.split(",")],
            )
        except ValueError as exc:
            p.exit(1, f"{exc}\n")
    base = (
        Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CyberInvestors"
        if os.name == "nt"
        else Path.home() / ".cyberinvestors"
    )
    desk = Desk(base / "private", provider)
    # Keep no extra reference to the token after a user clears the desk.
    del provider
    with serve(desk) as http:
        print(
            "Private local session. Keep this address private. Ctrl+C stops the server.", flush=True
        )
        print(http.address, flush=True)
        desk.start()
        if not args.no_browser:
            webbrowser.open(http.address)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            desk.stop.set()


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("Cancelled.")

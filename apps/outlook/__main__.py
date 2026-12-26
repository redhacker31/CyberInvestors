"""Launch a private, local-only NSE research view. Tokens stay in the console process."""

import argparse
import json
import secrets
import sqlite3
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

from apps.outlook.connect import connect, directory_check, forget
from apps.outlook.demo import EXAMPLES, Demo
from apps.outlook.service import INDEX, Board, regular
from nifds.connectors.nse import Source, default_folder
from nifds.connectors.private import Unavailable
from nifds.connectors.stream import LiveQuotes
from nifds.http_utils import check_loopback_headers, parse_content_length
from nifds.version import canonical_provider


def serve(source):
    board = Board(source)
    nse = getattr(source, "nse", False)
    quotes = None if source.demo else source if nse else LiveQuotes(source)

    class Server(ThreadingHTTPServer):
        def server_close(self):
            if quotes:
                quotes.close()
            super().server_close()

    secret = secrets.token_urlsafe(32)
    limit = BoundedSemaphore(6)
    root = Path(__file__).parent
    assets = {
        "/": ("text/html", root / "index.html"),
        "/board.js": ("text/javascript", root / "board.js"),
        "/screen.css": ("text/css", root / "screen.css"),
    }

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *args):
            pass

        def reply(self, status, obj, mime="application/json"):
            raw = obj if isinstance(obj, bytes) else json.dumps(obj, allow_nan=False).encode()
            self.send_response(status)
            for name, value in {
                "Content-Type": mime + "; charset=utf-8",
                "Content-Length": str(len(raw)),
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }.items():
                self.send_header(name, value)
            try:
                self.end_headers()
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True

        def do_GET(self):
            if self.headers.get_all("Host") != [host] or self.path not in assets:
                return self.reply(404, {})
            mime, path = assets[self.path]
            self.reply(200, path.read_bytes(), mime)

        def do_POST(self):
            capability = self.headers.get("X-Session", "")
            if (
                not check_loopback_headers(self.headers, host, require_origin=True)
                or not capability.isascii()
                or not secrets.compare_digest(capability, secret)
            ):
                return self.reply(
                    403, {"error": "Use the full local address printed by the launcher."}
                )
            if not limit.acquire(False):
                return self.reply(429, {"error": "Busy. Try again in a moment."})
            try:
                size = parse_content_length(self.headers, 512, allow_zero=False)
                req = json.loads(self.rfile.read(size))
                if not isinstance(req, dict):
                    return self.reply(400, {"error": "Expected a JSON object."})
                if self.path == "/setup":
                    result = dict(
                        demo=source.demo,
                        indices=INDEX,
                        examples=EXAMPLES if source.demo else {},
                        nse=nse,
                        feed=source.label if nse else "",
                    )
                elif source.stopped:
                    raise Unavailable(
                        "Provider access stopped. Check permissions and limits, then restart."
                    )
                elif (
                    self.path in ("/search", "/directory")
                    and isinstance(req.get("query"), str)
                    and 0 < len(req["query"].strip()) <= 50
                ):
                    lookup = (
                        source.directory
                        if self.path == "/directory" and not source.demo
                        else source.search
                    )
                    result = dict(matches=lookup(req["query"].strip()))
                elif self.path == "/quotes" and quotes:
                    market = source.recent_status()
                    result = quotes.view(req["keys"], regular(market, source.clock()))
                    result["market"] = market
                    if market is None:
                        result["state"] = "checking"
                elif self.path == "/forecast":
                    result = board.query(req["key"])
                else:
                    return self.reply(400, {"error": "Check the symbol or instrument key."})
                return self.reply(200, result)
            except Unavailable as error:
                return self.reply(422, {"error": str(error), "stopped": source.stopped})
            except (ConnectionError, TimeoutError):
                return
            except Exception:
                return self.reply(
                    422,
                    {"error": "Could not validate the response. Retry or check the data source."},
                )
            finally:
                limit.release()

    server = Server(("127.0.0.1", 0), Handler)
    host = f"127.0.0.1:{server.server_port}"
    server.address = "http://" + host + "/#" + secret
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--journal", action="store_true", help="Save research estimates to this local profile"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--live", action="store_true", help="Optional Upstox connection")
    group.add_argument("--nse", action="store_true", help="Watch local NSE data")
    group.add_argument("--nse-sftp", action="store_true", help="Download NSE CM01 snapshots")
    parser.add_argument("--folder", type=Path, default=default_folder())
    parser.add_argument("--server", type=int, choices=(1, 2), default=1)
    group.add_argument("--forget", action="store_true")
    group.add_argument("--check-network", action="store_true")
    args = parser.parse_args()
    if args.check_network:
        try:
            directory_check()
        except Exception:
            parser.exit(
                1, "Could not verify the Upstox directory. Check network and proxy settings.\n"
            )
        return
    if args.forget:
        forget()
        return
    if args.live and not sys.stdin.isatty():
        parser.exit(1, "Use an interactive console for the hidden token prompt.\n")
    if args.nse or args.nse_sftp:
        user = None
        if args.nse_sftp:
            print("Requires an NSE CM01 subscription, registered IP and configured OpenSSH key.")
            print("Do not enter passwords, tokens or key contents.")
            user = input("NSE SFTP username (Enter to cancel): ").strip()
            if not user:
                return
        try:
            source = Source(args.folder, user, args.server)
        except Unavailable as exc:
            parser.exit(1, str(exc) + "\n")
        except (OSError, sqlite3.Error):
            parser.exit(1, "Cannot open the local NSE folder. Check write permissions.\n")
        print(f"NSE data folder: {source.root}")
        print("See docs/NSE.md for the CSV layout and required history.")
    else:
        source = connect() if args.live else Demo()
    if source is None:
        return
    if args.journal and not source.demo:
        from apps.outlook.journal import Journal

        source.journal = Journal(
            args.folder, canonical_provider(getattr(source, "label", "Upstox"))
        )
        print("Local forecast journal enabled.")
    with serve(source) as http:
        if args.nse or args.nse_sftp:
            source.start()
            print(source.label)
        else:
            print(
                "Upstox / live quotes and completed-minute estimates"
                if args.live
                else "OFFLINE / synthetic demonstration"
            )
        print(http.address, flush=True)
        if not args.no_browser:
            webbrowser.open(http.address)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("Cancelled.")

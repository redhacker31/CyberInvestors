"""Local services used by the unified workstation. Market and paper state stay separate."""

import json
import os
import sqlite3
import sys
from concurrent.futures import Future
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from threading import Event, Lock, RLock, Thread

from apps.desktop.__main__ import prepare_study
from apps.desktop.store import Store, exclusive_session
from apps.outlook.connect import connect
from apps.outlook.demo import EXAMPLES, Demo
from apps.outlook.journal import Journal
from apps.outlook.service import Board, regular
from apps.private.service import Desk
from nifds.connectors.fyers import Fyers, SignIn
from nifds.connectors.nse import Source
from nifds.connectors.nse_public import PublicNSE
from nifds.connectors.outlook import DAY, INDEX, identity
from nifds.connectors.private import Unavailable, Upstox
from nifds.connectors.stream import LiveQuotes
from nifds.transport import StudyResponse
from nifds.version import PROVIDER_IDS

LABELS = {
    "direct": "NSE Direct",
    "fyers": "FYERS Standard",
    "demo": "Demo feed",
    "folder": "NSE folder",
    "sftp": "NSE CM01",
    "upstox": "Upstox",
}
SAMPLES = {
    **INDEX,
    "DEMO|RELIANCE": "RELIANCE",
    "DEMO|TCS": "TCS",
    "DEMO|HDFCBANK": "HDFCBANK",
    "DEMO|INFY": "INFY",
    "DEMO|SBIN": "SBIN",
    **EXAMPLES,
}
LEVELS = dict(
    zip(
        SAMPLES,
        (24816.75, 52682.4, 1420.8, 3924.15, 918.45, 1570.45, 832.15, 643, 855),
        strict=True,
    )
)


class Preview(Demo):
    """Rebase deterministic fictional prices to useful scales. Never read a market feed."""

    examples = SAMPLES
    at = Demo.at.replace(hour=14, minute=45)

    def search(self, q):
        term = q.upper().replace(" ", "")
        return [
            dict(key=k, symbol=v, name="Synthetic example")
            for k, v in SAMPLES.items()
            if term in v.replace(" ", "") or (term == "NIFTYBANK" and v == "BANK NIFTY")
        ]

    @staticmethod
    @lru_cache(maxsize=12)
    def scale(key):
        return LEVELS[key] / Demo().historical(key, Demo.at.date() - DAY, True)[-1][1]

    def historical(self, key, end, daily):
        scale = self.scale(key)
        return [(d, round(v * scale, 2)) for d, v in super().historical(key, end, daily)]

    def current(self, key):
        scale = self.scale(key)
        demo = Demo()
        demo.at = self.at
        return [(d, round(v * scale, 2)) for d, v in demo.current(key)]


class Replay:
    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        self.stop = Event()
        self.future = None
        self.thread = None

    def start(self, ready):
        try:
            self.path.parent.mkdir(exist_ok=True, parents=True)
            with exclusive_session(self.path):
                data = prepare_study()
                ready.set_result((Store(self.path, data), StudyResponse(data)))
                self.stop.wait()
        except Exception as error:
            if not ready.done():
                ready.set_exception(error)

    def query(self, kind, req):
        with self.lock:
            if self.future is None or self.future.done() and self.future.exception():
                self.future = Future()
                self.thread = Thread(target=self.start, args=(self.future,), daemon=True)
                self.thread.start()
            future = self.future
        store, study = future.result(timeout=90)
        if kind == "study":
            return study
        if kind == "account":
            return store.get()
        if kind == "verify-ledger":
            return store.verify()
        if kind == "control":
            return store.act(req)
        raise ValueError("Unknown paper action")

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(4)


class Workstation:
    def __init__(self, profile, folder, account, mode="demo"):
        self.profile = Path(profile)
        self.folder = Path(folder)
        self.profile.mkdir(exist_ok=True, parents=True)
        self.cache = self.profile / "workstation.sqlite3"
        self.lock = RLock()
        self.generation = 0
        self.connecting = False
        self.closed = False
        self.message = ""
        self.pending = None
        self.source = self.stream = None
        self.desk = Desk(self.profile / "private")
        self._desk_refs = {}
        self.replay = Replay(account)
        with closing(sqlite3.connect(self.cache, timeout=5)) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS settings (mode TEXT PRIMARY KEY, watch TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS prefs (name TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
        self.activate(
            mode,
            PublicNSE()
            if mode == "direct"
            else Preview()
            if mode == "demo"
            else Source(self.folder),
        )
        self.desk.start()

    def run_desk(self, op, raw):
        with self.lock:
            desk = self.desk
            self._desk_refs[id(desk)] = self._desk_refs.get(id(desk), 0) + 1
        try:
            if op != "state":
                desk.action(op, raw)
            return desk.snapshot()
        finally:
            to_close = None
            with self.lock:
                remaining = self._desk_refs.get(id(desk), 1) - 1
                if remaining <= 0:
                    self._desk_refs.pop(id(desk), None)
                    if desk is not self.desk:
                        to_close = desk
                else:
                    self._desk_refs[id(desk)] = remaining
            if to_close is not None:
                to_close.close()

    def get_prefs(self):
        with self.lock, closing(sqlite3.connect(self.cache, timeout=5)) as db:
            rows = db.execute("SELECT name, value FROM prefs").fetchall()
        out = {}
        for name, value in rows:
            try:
                out[name] = json.loads(value)
            except ValueError:
                continue
        return out

    def save_prefs(self, req):
        allowed = {"chart", "alerts"}
        updates = {k: v for k, v in req.items() if k in allowed}
        if "chart" in updates:
            chart = updates["chart"]
            if not isinstance(chart, dict):
                raise ValueError("Invalid chart preferences.")
            clean = {}
            if chart.get("step") in (0, 1, 2, 5, 15):
                clean["step"] = chart["step"]
            for flag in ("area", "fast", "slow", "bands", "vwap", "rsi"):
                if isinstance(chart.get(flag), bool):
                    clean[flag] = chart[flag]
            updates["chart"] = clean
        if "alerts" in updates:
            alerts = updates["alerts"]
            if not isinstance(alerts, list) or len(alerts) > 40:
                raise ValueError("Store up to 40 price alerts.")
            clean_alerts = []
            for item in alerts:
                if (
                    not isinstance(item, dict)
                    or not isinstance(item.get("key"), str)
                    or not isinstance(item.get("symbol"), str)
                    or item.get("dir") not in ("above", "below")
                    or type(item.get("price")) not in (int, float)
                    or not 0 < item["price"] < 1e9
                ):
                    raise ValueError("Invalid price alert entry.")
                clean_alerts.append(
                    dict(
                        id=str(item.get("id", ""))[:40],
                        key=item["key"][:40],
                        symbol=item["symbol"][:30],
                        dir=item["dir"],
                        price=float(item["price"]),
                        triggered=bool(item.get("triggered", False)),
                    )
                )
            updates["alerts"] = clean_alerts
        with self.lock, closing(sqlite3.connect(self.cache, timeout=5)) as db, db:
            for name, value in updates.items():
                db.execute(
                    "INSERT OR REPLACE INTO prefs VALUES (?,?)",
                    (name, json.dumps(value, allow_nan=False)),
                )
        return self.get_prefs()

    def close(self):
        with self.lock:
            self.closed = True
            if self.stream:
                self.stream.close()
        self.desk.close()
        self.replay.close()

    def validate(self, key):
        if not isinstance(key, str):
            raise ValueError("Choose a symbol.")
        if self.mode == "demo":
            if key not in SAMPLES:
                raise ValueError("Choose a demo symbol.")
        elif self.mode == "upstox":
            identity(key)
        else:
            self.source.identity(key)
        return key

    def activate(self, mode, source, journal=False, private=None):
        with self.lock:
            if self.closed:
                return
            self.pending = None
            source.terminal = True
            if journal:
                source.journal = Journal(self.folder, PROVIDER_IDS[mode])
            if self.stream:
                self.stream.close()
            if mode in ("sftp", "folder"):
                source.start()
            self.mode = mode
            self.source = source
            self.board = None if mode == "direct" else Board(source)
            self.stream = (
                None if source.demo else LiveQuotes(source) if mode == "upstox" else source
            )
            old_desk = None
            if self.desk.provider is not None or private:
                old = self.desk
                self.desk = Desk(self.profile / "private", private)
                self.desk.start()
                if not self._desk_refs.get(id(old)):
                    old_desk = old
            self.generation += 1
            self.message = ""
            self.journal = journal
            with closing(sqlite3.connect(self.cache, timeout=5)) as db:
                row = db.execute("SELECT watch FROM settings WHERE mode=?", (mode,)).fetchone()
            defaults = list(SAMPLES)[2:6] if mode == "demo" else []
            self.watch = json.loads(row[0]) if row else defaults
            self.labels = dict(SAMPLES if source.demo else INDEX)
            if mode == "upstox" and row:
                self.labels.update({k: k.partition("|")[2] for k in self.watch})
        if old_desk is not None:
            old_desk.close()

    def describe(self):
        return dict(
            mode=self.mode,
            feed=LABELS[self.mode],
            generation=self.generation,
            journal=self.journal,
            watch=[dict(key=k, symbol=self.symbol(k)) for k in [*INDEX, *self.watch]],
            folder=str(self.folder),
            message=self.message,
            connecting=self.connecting,
            demo=self.source.demo,
            private_quotes=bool(self.desk.provider),
            market=self.source.recent_status() if self.mode == "upstox" else self.source.market(),
        )

    def symbol(self, k):
        return self.labels.get(k, k.partition("|")[2])

    def login(self, journal, keys):
        try:
            source = connect()
            if not source:
                raise ValueError
            private = Upstox(source._token, keys) if keys else None
            self.activate("upstox", source, journal, private)
        except (Exception, SystemExit):
            with self.lock:
                self.message = (
                    "Upstox connection cancelled or unavailable. Check the local console."
                )
        finally:
            with self.lock:
                self.connecting = False

    def change(self, req):
        if self.connecting:
            raise ValueError("Finish the hidden prompt in the console first.")
        mode = req.get("mode")
        journal = req.get("journal") is True and mode not in ("demo", "direct")
        if mode == "upstox":
            if not sys.stdin.isatty():
                raise ValueError(
                    "Start the software from the Windows launcher for interactive login."
                )
            keys = [s.strip() for s in str(req.get("keys", "")).split(",") if s.strip()]
            if len(keys) > 20 or any(not identity(k).startswith("NSE_EQ|") for k in keys):
                raise ValueError("Provide up to 20 NSE equity instrument keys.")
            self.message = ""
            self.connecting = True
            Thread(target=self.login, args=(journal, keys), daemon=True).start()
        elif mode == "direct":
            self.activate(mode, PublicNSE())
        elif mode in ("sftp", "folder", "demo"):
            user = str(req.get("username", "")).strip() if mode == "sftp" else None
            if mode == "sftp" and not user:
                raise ValueError("Enter the username assigned to you by NSE.")
            source = (
                Preview() if mode == "demo" else Source(self.folder, user, req.get("server", 1))
            )
            self.activate(mode, source, journal)
        else:
            raise ValueError("Unknown data source.")
        return self.describe()

    def list_prices(self):
        rows = []
        src = self.source
        at = src.clock()
        for key in [*INDEX, *self.watch]:
            row = dict(symbol=self.symbol(key), key=key, trend=[])
            rows.append(row)
            if self.mode in ("upstox", "fyers"):
                if self.mode == "fyers":
                    row.update(src.snapshots.get(key, {}))
                continue
            try:
                today = src.current(key)
                completed = at.time().isoformat() >= "15:35"
                end = at.date() if completed else at.date() - DAY
                days = src.historical(key, end, True)
                fresh = bool(
                    today
                    and regular(src.market(), at)
                    and 0 <= (at - today[-1][0]).total_seconds() < 75
                )
                history = today if fresh else days
                if not history:
                    continue
                price = history[-1][1]
                previous = (
                    days[-1][1]
                    if fresh and days
                    else days[-2][1]
                    if not fresh and len(days) > 1
                    else None
                )
                row.update(
                    last=price,
                    asof=history[-1][0].isoformat(),
                    fresh=fresh,
                    prev=previous,
                    trend=[p for _, p in history[-90:]],
                )
            except (Unavailable, ValueError, sqlite3.Error):
                row["error"] = "Check history"
        return dict(items=rows)

    def sign_in(self, req):
        with self.lock:
            if self.connecting or req.get("generation") != self.generation:
                raise ValueError("Check the active connection and try again.")
            pending = self.pending
            self.pending = None
            self.connecting = True
        provider = None
        try:
            client = req["client"].strip()
            if req.get("redirect"):
                if not pending or pending.client != client:
                    raise ValueError("Start a new sign-in with this app ID.")
                token = pending.exchange(req["secret"].strip(), req["redirect"].strip())
            else:
                token = req.get("token", "").strip()
            provider = Fyers(client, token)
            provider.check()
            with self.lock:
                if self.closed or req["generation"] != self.generation:
                    raise ValueError("Connection changed. Try again.")
                self.activate("fyers", provider, req.get("journal") is True)
                summary = self.describe()
        finally:
            with self.lock:
                self.connecting = False
                if provider and provider is not self.source:
                    provider.close()
        return summary

    def run(self, kind, req):
        if kind == "fyers-login":
            return self.sign_in(req)

        if kind in ("account", "study", "verify-ledger", "control"):
            return self.replay.query(kind, req)
        if kind == "get-prefs":
            return self.get_prefs()
        if kind == "save-prefs":
            return self.save_prefs(req)
        with self.lock:
            if kind == "setup":
                return self.describe()
            if kind == "open-folder":
                self.folder.mkdir(parents=True, exist_ok=True)
                if os.name == "nt":
                    os.startfile(self.folder)  # noqa: S606 - fixed local profile directory
                return dict(folder=str(self.folder))
            if req.get("generation") != self.generation:
                raise ValueError("The active feed changed. Refresh the workspace.")
            if kind == "fyers-start":
                self.pending = SignIn(req["client"].strip())
                return dict(link=self.pending.link())
            if kind == "fyers-stream":
                if self.mode != "fyers" or self.source.stopped:
                    raise ValueError("Sign in to FYERS before opening a data stream.")
                return dict(access=self.source.auth)
            if kind == "connect":
                return self.change(req)
            if kind == "watch":
                key = self.validate(req["key"])
                if key in INDEX:
                    raise ValueError("The two indices stay pinned.")
                watch = [k for k in self.watch if k != key]
                if req.get("add") is True:
                    if len(watch) >= 10:
                        raise ValueError("Remove a symbol first. Your list holds ten equities.")
                    watch.append(key)
                with closing(sqlite3.connect(self.cache, timeout=5)) as db, db:
                    db.execute(
                        "INSERT OR REPLACE INTO settings VALUES (?,?)",
                        (self.mode, json.dumps(watch)),
                    )
                self.watch = watch
                return self.describe()
            if kind == "prices":
                if self.mode != "direct":
                    return self.list_prices()
                watched = [*INDEX, *self.watch]
            source, board, stream = self.source, self.board, self.stream
            if kind in ("forecast", "direct"):
                if (kind == "direct") != (self.mode == "direct"):
                    raise ValueError("NSE Direct uses separate fixed estimates. Check Connections.")
                key = self.validate(req["key"])
            if kind == "fyers-snapshot":
                if self.mode != "fyers":
                    raise ValueError("Sign in to FYERS first.")
                watched = list(self.watch)
            generation = self.generation
        if kind == "direct":
            response = source.describe(key)
        elif kind == "prices":
            response = source.watchlist(watched)
        elif kind == "fyers-snapshot":
            source.check(watched)
            response = dict(total=len(source.snapshots))
        elif kind == "forecast":
            if isinstance(source, Fyers):
                if source.stopped:
                    raise Unavailable(source.issue or "FYERS sign-in required.")
                source.refresh(key)
            response = board.query(key)
        elif kind in ("search", "directory"):
            q = str(req.get("query", "")).strip()
            if not 1 <= len(q) <= 50:
                raise ValueError("Enter a symbol or company name.")
            lookup = source.directory if kind == "directory" and not source.demo else source.search
            matches = lookup(q)
            with self.lock:
                if generation == self.generation:
                    self.labels.update({r["key"]: r["symbol"] for r in matches})
            response = dict(matches=matches)
        elif kind == "quotes":
            if isinstance(source, PublicNSE):
                return dict(state="NSE Direct | Delayed", ticks={})
            if isinstance(source, Fyers):
                return dict(state="Browser data socket", ticks={})
            if not stream:
                return dict(state="demo", ticks={})
            keys = req["keys"]
            if type(keys) is not list or not 1 <= len(keys) <= 3:
                raise ValueError("Invalid list")
            market = source.recent_status()
            response = stream.view(keys, regular(market, source.clock())) | dict(market=market)
        else:
            raise ValueError("Unknown operation")
        if generation != self.generation:
            raise ValueError("The active feed changed. Refresh the workspace.")
        return response

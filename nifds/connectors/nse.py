"""Local NSE board. Direct CM01 snapshots or a user-supplied live CSV export."""

import csv
import math
import os
import sqlite3
from datetime import date, datetime, time
from pathlib import Path
from threading import Event, RLock, Thread

from nifds.connectors.holidays import TradingCalendar
from nifds.connectors.nse_cm import SYMBOL, TOKENS, Snapshots
from nifds.connectors.nse_sftp import Downloader
from nifds.connectors.outlook import DAY, INDEX
from nifds.connectors.private import IST, Unavailable
from nifds.research.direction import DailySeries

ALIASES = {"NIFTY": TOKENS[0], "NIFTY50": TOKENS[0], "BANKNIFTY": TOKENS[4], "NIFTYBANK": TOKENS[4]}
FIELDS = ["symbol", "interval", "timestamp", "close"]
BAD_FILE = "Check the CSV header, dates, positive prices and duplicate rows. See docs/NSE.md."


def default_folder():
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CyberInvestors" / "NSE"


def clock_ist():
    return datetime.now(IST)


def instrument(text):
    symbol = text.upper().strip()
    alias = symbol.replace(" ", "")
    if alias in ALIASES:
        return ALIASES[alias]
    if not SYMBOL.fullmatch(symbol):
        raise Unavailable("Check the NSE symbol.")
    return "NSE|" + symbol


def parse_csv(path, now, history):
    if path.stat().st_size > (128 if history else 16) * 1024**2:
        raise Unavailable("CSV exceeds the file size limit.")
    prices = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        lines = csv.reader(f, strict=True)
        if next(lines, None) != FIELDS:
            raise Unavailable(BAD_FILE)
        for symbol, kind, stamp, value in lines:
            key, price = instrument(symbol), float(value)
            if not math.isfinite(price) or not 0.0001 <= price <= 1e9:
                raise Unavailable(BAD_FILE)
            if kind == "1d" and history:
                t = date.fromisoformat(stamp)
                if t > now.date() or (t == now.date() and now.time() < time(15, 35)):
                    raise Unavailable(BAD_FILE)
            elif kind == "1m" or (kind == "tick" and not history):
                t = datetime.fromisoformat(stamp)
                if not t.tzinfo or t > now:
                    raise Unavailable(BAD_FILE)
                t = t.astimezone(IST)
                if kind == "1m" and (
                    t.second or t.microsecond or not time(9, 16) <= t.time() <= time(15, 30)
                ):
                    raise Unavailable(BAD_FILE)
                if kind == "tick" and not time(9, 15) <= t.time() < time(15, 30):
                    raise Unavailable(BAD_FILE)
            else:
                raise Unavailable(BAD_FILE)
            if prices.setdefault((key, kind), {}).setdefault(t, price) != price:
                raise Unavailable(BAD_FILE)
    return prices


class CSVFile:
    def __init__(self, path, history):
        self.path, self.history = path, history
        self.version = None
        self.prices = {}
        self.issue = ""
        self.latest = None
        self.day = None
        self.session = {}

    def refresh(self, now):
        try:
            try:
                stat = self.path.stat()
                signature = stat.st_mtime_ns, stat.st_size, stat.st_ino
            except FileNotFoundError:
                signature = None
            if self.day != now.date():
                self.day = now.date()
                self.session = {}
                self.version = None
                self.prices, self.latest = {}, None
            if self.version == signature and not self.issue:
                return
            prices = parse_csv(self.path, now, self.history) if signature else {}
            if not self.history:
                # Accept exporters which replace the file with just the latest bar.
                # Never merge half a file or mutate a previously accepted candle.
                updated = self.session.copy() if signature else {}
                for pair, bars in prices.items():
                    if pair[1] != "1m":
                        continue
                    combined = updated.get(pair, {}).copy()
                    for t, p in bars.items():
                        if t.date() == self.day and combined.setdefault(t, p) != p:
                            raise Unavailable(BAD_FILE)
                    if combined:
                        updated[pair] = combined
                self.session = updated
                prices = {k: v for k, v in prices.items() if k[1] == "tick"} | updated
            self.prices = prices
            self.latest = max(
                (max(p) for (_, kind), p in prices.items() if kind != "1d"), default=None
            )
            self.version = signature
            self.issue = ""
        except (csv.Error, OSError, OverflowError, ValueError):
            self.prices, self.latest, self.version = {}, None, None
            self.issue = f"{self.path.name} rejected. " + BAD_FILE


def actions(path):
    """Manual, verified price discontinuities. A ratio of one records a genuine large move."""
    if not path.exists():
        return {}
    if path.stat().st_size > 1024**2:
        raise Unavailable("Oversized actions.csv")
    values = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.reader(f, strict=True)
        if next(rows, None) != ["symbol", "ex_date", "new_shares_per_old"]:
            raise Unavailable("Check actions.csv header")
        for code, ex_date, ratio in rows:
            d = date.fromisoformat(ex_date)
            ratio = float(ratio)
            group = values.setdefault(instrument(code), {})
            if not 0.001 <= ratio <= 1000 or d in group:
                raise Unavailable("Invalid ratio or duplicate action")
            group[d] = ratio
    return values


def adjusted(rows, changes, end):
    events = sorted((d, r) for d, r in changes.items() if d <= end)
    result = []
    for d, p in rows:
        factor = math.prod(r for ex, r in events if ex > d)
        if not math.isfinite(factor) or not 1e-9 < factor < 1e9:
            raise Unavailable("Check action factors")
        result.append((d, p / factor))
    return DailySeries(result, [d for d, _ in events])


class Source:
    nse = True
    demo = False
    stopped = False

    def __init__(self, root, user=None, server=1, clock=clock_ist):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        cache = self.root / "SFTP" if user is not None else self.root
        cache.mkdir(parents=True, exist_ok=True)
        self.link = Downloader(cache, user, clock, server) if user is not None else None
        self.label = "NSE CM01 · SFTP" if self.link else "NSE · Local feed"
        self.history = CSVFile(self.root / "history.csv", True)
        self.feed = CSVFile(self.root / "feed.csv", False)
        self.snapshots = Snapshots(cache)
        self.lock = RLock()
        self.stop = Event()
        self.worker = Thread(target=self.watch, daemon=True)
        self.calendar = TradingCalendar(self.root / "holidays.csv")
        self.error = ""
        self.action_version = None
        self.changes = {}
        self.action_error = ""
        self.refresh()

    def start(self):
        if self.link:
            self.link.thread.start()
        self.worker.start()

    def close(self):
        self.stop.set()
        if self.link:
            self.link.close()
        if self.worker.is_alive():
            self.worker.join(3)

    def refresh(self):
        with self.lock:
            now = self.clock()
            self.calendar.load()
            self.history.refresh(now)
            path = self.root / "actions.csv"
            try:
                try:
                    stat = path.stat()
                    stamp = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
                except FileNotFoundError:
                    stamp = None
                if self.action_error or stamp != self.action_version:
                    self.changes = actions(path)
                    self.action_version = stamp
                    self.action_error = ""
            except (OSError, ValueError, csv.Error):
                self.action_error = "Check actions.csv dates, header and split ratios."
            if not self.link:
                self.feed.refresh(now)
            try:
                self.snapshots.refresh(now)
                self.error = ""
            except (sqlite3.Error, OSError):
                self.error = "Check the NSE folder and available disk space."

    def watch(self):
        while not self.stop.wait(1):
            self.refresh()

    @property
    def revision(self):
        with self.lock:
            return self.history.version, self.action_version, self.action_error

    def identity(self, key):
        if not isinstance(key, str) or (
            key not in INDEX and (not key.startswith("NSE|") or not SYMBOL.fullmatch(key[4:]))
        ):
            raise Unavailable("Choose a feed symbol.")
        return key

    def search(self, q):
        query = q.upper().strip().replace(" ", "")
        names = dict.fromkeys(INDEX, "NSE index")
        with self.lock:
            for dataset in (self.history, self.feed):
                names.update({k: "CSV instrument" for k, _ in dataset.prices if k not in INDEX})
            names.update(self.snapshots.listings)
        found = []
        for k, name in names.items():
            symbol = INDEX.get(k, k[4:])
            if k == ALIASES.get(query) or query in (symbol + name).upper().replace(" ", ""):
                found.append(dict(key=k, symbol=symbol, name=name))
        return sorted(found, key=lambda x: (x["symbol"].replace(" ", "") != query, x["symbol"]))[
            :20
        ]

    directory = search

    def market(self):
        now = self.clock()
        if not self.calendar.is_trading_day(now.date()) or not time(9, 15) <= now.time() < time(
            15, 30
        ):
            return "NORMAL_CLOSE"
        with self.lock:
            stamps = (self.snapshots.latest, self.feed.latest)
        if any(t and 0 <= (now - t).total_seconds() < 75 for t in stamps):
            return "NORMAL_OPEN"
        return "WAITING_FOR_FEED"

    recent_status = market

    def minutes(self, key, start, end):
        with self.lock:
            bars = self.snapshots.read(key, start, end)
            today = self.clock().date()
            for data in (self.history, self.feed):
                for t, p in data.prices.get((key, "1m"), {}).items():
                    if data.history and t.date() >= today:
                        continue
                    if start <= t.date() <= end and bars.setdefault(t, p) != p:
                        raise Unavailable("Conflicting CM01 or CSV closes.")
        return sorted(bars.items())

    def historical(self, key, end, daily):
        if daily:
            with self.lock:
                bars = self.history.prices.get((key, "1d"), {})
                if self.action_error:
                    raise Unavailable(self.action_error)
                raw = sorted((d, p) for d, p in bars.items() if d <= end)[-1250:]
                changes = dict(self.changes.get(key, {}))
            return adjusted(raw, changes, self.clock().date())
        return self.minutes(key, end - 27 * DAY, end)

    def current(self, key):
        now = self.clock()
        return [(t, p) for t, p in self.minutes(key, now.date(), now.date()) if t <= now]

    def view(self, keys, opened):
        if not isinstance(keys, list) or not 1 <= len(keys) <= 3:
            raise Unavailable("Select up to three instruments.")
        now = self.clock()
        ticks = {}
        with self.lock:
            for key in keys:
                self.identity(key)
                trades = self.feed.prices.get((key, "tick"), {})
                if not opened or not trades:
                    continue
                t = max(trades)
                age = (now - t).total_seconds()
                if 0 <= age < 10:
                    ticks[key] = dict(
                        price=trades[t],
                        at=t.isoformat(),
                        stamp="trade",
                        expires=10 - age,
                        change=None,
                    )
            notices = [
                self.link.info if self.link else "",
                self.error,
                self.snapshots.issue,
                self.feed.issue,
                self.history.issue,
                self.action_error,
                self.calendar.issue,
            ]
            snap_latest = self.snapshots.latest
            feed_latest = self.feed.latest
            history_prices = self.history.prices
            history_issue = self.history.issue
        if not self.link and not (snap_latest or feed_latest):
            notices.append("Waiting for feed.csv or CM01 files in the NSE folder.")
        last = max((t for t in (snap_latest, feed_latest) if t), default=None)
        if last and not opened:
            notices.append(f"Latest feed update across symbols was {last:%d %b %H:%M:%S} IST.")
        if not history_prices and not history_issue:
            notices.append("Add history.csv for daily forecasts and minute backfill.")
        if history_prices:
            counts = {
                kind: sum(len(p) for (_, k), p in history_prices.items() if k == kind)
                for kind in ("1m", "1d")
            }
            notices.append(
                f"History loaded · {counts['1m']:,} minute bars and {counts['1d']:,} daily closes."
            )
        if not any(notices):
            notices.append(
                "Watching for fresh prices." if opened else "Waiting for regular-session data."
            )
        return dict(
            state="snapshot"
            if opened
            else "closed"
            if self.market() == "NORMAL_CLOSE"
            else "waiting",
            ticks=ticks,
            info=" ".join(x for x in notices if x),
        )

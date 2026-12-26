"""NSE Data & Analytics CM01 snapshot format 1.36. Read-only, one-minute series."""

import gzip
import re
import sqlite3
import struct
import zlib
from contextlib import closing
from datetime import datetime, time, timedelta

from nifds.connectors.outlook import DAY
from nifds.connectors.private import IST, Unavailable

EPOCH = datetime(1970, 1, 1, tzinfo=IST)
MONTHS = (
    "January February March April May June July August September October November December".split()
)
SNAPSHOT = re.compile(r"[1-9][0-9]{0,4}\.(mkt|ind)\.gz")
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,24}")
TOKENS = {0: "NSE_INDEX|Nifty 50", 4: "NSE_INDEX|Nifty Bank"}
LIMIT = 16 * 1024 * 1024
HEADER = struct.Struct("<hiH")


def folder(d):
    return f"{MONTHS[d.month - 1]}{d.day:02d}{d.year:04d}"


def masters(day):
    return [f"CM01/SECURITY/{folder(day - i * DAY)}/Securities.dat" for i in range(1, 8)]


def packets(raw):
    pos = 0
    if not raw or len(raw) > LIMIT:
        raise Unavailable("Empty or oversized NSE file.")
    while pos < len(raw):
        if len(raw) - pos < HEADER.size:
            raise Unavailable("Incomplete NSE header.")
        code, seconds, length = HEADER.unpack_from(raw, pos)
        if length <= HEADER.size or pos + length > len(raw):
            raise Unavailable("Invalid NSE packet length.")
        yield code, EPOCH + timedelta(seconds=seconds), raw[pos + HEADER.size : pos + length]
        pos += length


def securities(raw):
    mapping = {}
    listings = {}
    for code, _, body in packets(raw):
        if code != 7 or len(body) != 133:
            raise Unavailable("Check the version of Securities.dat.")
        token, symbol, series = struct.unpack_from("<i10s2s", body)
        if series != b"EQ":
            continue
        symbol = symbol.rstrip(b" \0").decode("ascii").upper()
        if token <= 0 or not SYMBOL.fullmatch(symbol) or symbol.startswith("NSETEST"):
            continue
        key = "NSE|" + symbol
        if token in mapping or key in listings:
            raise Unavailable("Ambiguous NSE security master.")
        mapping[token] = key
        listings[key] = body[62:87].rstrip(b" \0").decode("ascii", errors="replace") or symbol
    if not mapping:
        raise Unavailable("No EQ symbols in Securities.dat.")
    return mapping, listings


def decode(raw, indices, mapping, day, now):
    """Use the logging minute as an approximate interval end, never as a trade time."""
    rows = {}
    for code, stamp, body in packets(raw):
        if code == 3 and not indices:
            continue
        if (code, len(body)) != ((8, 44) if indices else (5, 100)):
            raise Unavailable("Unsupported CM01 packet. Expected snapshot format 1.36.")
        if stamp.date() != day or stamp > now:
            raise Unavailable("Check the CM01 date and the PC clock.")
        end = stamp.replace(second=0)
        if not time(9, 16) <= end.time() <= time(15, 30):
            continue
        token = struct.unpack_from("<i", body)[0]
        key = (TOKENS if indices else mapping).get(token)
        if not key:
            continue
        if indices:
            high, low, opening, price = struct.unpack_from("<iiii", body, 24)
        else:
            high, low, opening, price, volume = struct.unpack_from("<iiiiq", body, 60)
            if volume <= 0:
                continue
        if not price:
            continue
        if not 0 < low <= min(opening, price) <= max(opening, price) <= high or key in rows:
            raise Unavailable("Conflicting or invalid NSE interval.")
        rows[key] = (key, end.isoformat(), price)
    return rows.values()


def read_file(path, compressed):
    if path.stat().st_size > LIMIT:
        raise Unavailable("Oversized NSE file.")
    with (gzip.open if compressed else open)(path, "rb") as f:
        return f.read(LIMIT + 1)


class Snapshots:
    """Durable minute cache. Only import completed documents from today's folder."""

    def __init__(self, root):
        self.root = root
        self.db = root / "minutes.sqlite3"
        self.master = None
        self.mapping = {}
        self.listings = {}
        self.issue = ""
        self.latest = None
        self.day = None
        self.rejected = {}
        with closing(sqlite3.connect(self.db, timeout=3)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS prices (
                instrument TEXT, stamp TEXT, paise INTEGER,
                PRIMARY KEY(instrument,stamp)
            ) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS imported (
                day TEXT, name TEXT, PRIMARY KEY(day,name)
            ) WITHOUT ROWID;
            """)

    def refresh(self, now):
        day = now.date()
        root = self.root / "CM01/DATA" / folder(day)
        self.issue = ""
        if self.day != day:
            self.day = day
            self.master = self.latest = None
            self.mapping, self.listings = {}, {}
            self.rejected.clear()
            with closing(sqlite3.connect(self.db, timeout=3)) as db, db:
                since = (day - 28 * DAY).isoformat()
                db.execute("DELETE FROM prices WHERE stamp < ?", (since,))
                db.execute("DELETE FROM imported WHERE day < ?", (since,))
                last = db.execute(
                    "SELECT MAX(stamp) FROM prices WHERE stamp >= ?", (day.isoformat(),)
                ).fetchone()[0]
                self.latest = datetime.fromisoformat(last) if last else None
        for path in masters(day):
            file = self.root / path
            if file.is_file():
                if self.master != file:
                    self.mapping, self.listings = {}, {}
                    try:
                        self.mapping, self.listings = securities(read_file(file, False))
                        self.master = file
                    except (ValueError, OSError):
                        self.issue = "Cannot read the previous session’s Securities.dat."
                break
        if not root.is_dir():
            return
        with closing(sqlite3.connect(self.db, timeout=3)) as db:
            done = {
                r[0]
                for r in db.execute("SELECT name FROM imported WHERE day=?", (day.isoformat(),))
            }
            files = [p for p in root.iterdir() if SNAPSHOT.fullmatch(p.name) and p.name not in done]
            present = {p.name for p in files}
            self.rejected = {k: v for k, v in self.rejected.items() if k in present}
            files.sort(key=lambda p: int(p.name.split(".")[0]), reverse=True)
            for p in files:
                indices = p.name.endswith(".ind.gz")
                if not indices and not self.mapping:
                    self.issue = (
                        "Stocks need a recent prior EOD Securities.dat. Indices work independently."
                    )
                    continue
                try:
                    stat = p.stat()
                    sig = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
                except OSError:
                    continue
                prev_bad = self.rejected.get(p.name)
                if prev_bad and prev_bad[0] == sig:
                    self.issue = prev_bad[1]
                    continue
                try:
                    rows = decode(read_file(p, True), indices, self.mapping, day, now)
                    with db:
                        # Replays must not rewrite a previously captured minute.
                        db.executemany("INSERT INTO prices VALUES(?,?,?)", rows)
                        db.execute("INSERT INTO imported VALUES (?,?)", (day.isoformat(), p.name))
                    self.rejected.pop(p.name, None)
                    if rows:
                        stamp = datetime.fromisoformat(max(row[1] for row in rows))
                        self.latest = max(stamp, self.latest or stamp)
                except (ValueError, OSError, EOFError, zlib.error, sqlite3.IntegrityError):
                    msg = "Skipped a damaged, conflicting or incorrectly dated CM01 file."
                    self.rejected[p.name] = (sig, msg)
                    self.issue = msg

    def read(self, key, start, end):
        with closing(sqlite3.connect(self.db, timeout=3)) as db:
            rows = db.execute(
                "SELECT stamp, paise FROM prices WHERE instrument=? AND stamp>=? AND stamp<? ORDER BY stamp",
                (key, start.isoformat(), (end + DAY).isoformat()),
            )
            return {datetime.fromisoformat(t): p / 100 for t, p in rows}

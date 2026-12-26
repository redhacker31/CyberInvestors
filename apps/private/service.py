"""Private single-user desktop state. Non-archive feeds expire in memory."""

import csv
import io
import json
import os
import re
import tempfile
import time
from collections import deque
from datetime import date, timedelta
from pathlib import Path
from threading import Event, RLock, Thread
from zipfile import ZipFile

from nifds.connectors.private import (
    ARCHIVE,
    ARCHIVE_SHA,
    ET_URL,
    IST,
    MB,
    Unavailable,
    digest,
    fetch,
    now,
    number,
    rss,
    timestamp,
)
from nifds.research.archive import minute_study, study_archive
from nifds.research.assurance import facts
from nifds.research.replay import fingerprint


def import_daily(raw):
    if not 0 < len(raw) <= 8 * MB:
        raise ValueError("Choose a nonempty NSE report of at most 8 MiB.")
    if raw.startswith(b"PK"):
        with ZipFile(io.BytesIO(raw)) as z:
            entries = z.infolist()
            if len(entries) > 12 or any(i.flag_bits & 1 for i in entries):
                raise ValueError("Use an unencrypted single-report ZIP")
            files = [i for i in entries if not i.is_dir() and i.filename.lower().endswith(".csv")]
            if len(files) != 1 or files[0].file_size > 8 * MB:
                raise ValueError("Provide one CSV under 8 MiB")
            with z.open(files[0]) as stream:
                raw = stream.read(8 * MB + 1)
            if len(raw) > 8 * MB or len(raw) != files[0].file_size:
                raise ValueError("Report exceeds 8 MiB or is truncated")
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    rows.fieldnames = [s.strip() for s in rows.fieldnames or []]
    if len(set(rows.fieldnames)) != len(rows.fieldnames):
        raise ValueError("Duplicate column")
    modern = "TradDt" in rows.fieldnames
    fields = (
        ("TradDt", "TckrSymb", "SctySrs", "OpnPric", "HghPric", "LwPric", "ClsPric", "TtlTradgVol")
        if modern
        else (
            "DATE1",
            "SYMBOL",
            "SERIES",
            "OPEN_PRICE",
            "HIGH_PRICE",
            "LOW_PRICE",
            "CLOSE_PRICE",
            "TTL_TRD_QNTY",
        )
    )
    if (
        not set(fields) <= set(rows.fieldnames)
        or len(rows.fieldnames) > 80
        or any(not k or len(k) > 80 for k in rows.fieldnames)
    ):
        raise ValueError("Missing daily report columns. Use the NSE equity report format.")
    values = {}
    days = set()
    for row in rows:
        if None in row or any(x is None or len(x) > 1024 for x in row.values()):
            raise ValueError("Invalid column count or oversized field")
        d, symbol, series, o, h, lo, c, v = (row[k].strip() for k in fields)
        if series != "EQ":
            continue
        if not all(
            re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", n) for n in (o, h, lo, c)
        ) or not re.fullmatch("[0-9]+", v):
            raise ValueError("Use decimal prices and whole-share volume")
        try:
            if modern:
                day = date.fromisoformat(d)
            else:
                dd, mm, yyyy = d.split("-")
                day = date(
                    int(yyyy),
                    "jan feb mar apr may jun jul aug sep oct nov dec".split().index(mm.lower()) + 1,
                    int(dd),
                )
        except (ValueError, OverflowError) as exc:
            raise ValueError("Invalid NSE report date") from exc
        if (
            day > now().astimezone(IST).date()
            or not symbol
            or symbol in values
            or len(values) >= 10000
        ):
            raise ValueError("Invalid date or identity")
        days.add(day)
        o, h, lo, c = (number(float(n)) for n in (o, h, lo, c))
        if not lo <= min(o, c) <= max(o, c) <= h or not 0 <= int(v) < 2**53:
            raise ValueError("Invalid market row")
        values[symbol] = dict(
            symbol=symbol,
            name=row.get("FinInstrmNm", ""),
            isin=row.get("ISIN", ""),
            close=c,
            move=c / o - 1,
            volume=int(v),
        )
    if len(days) != 1 or not values:
        raise ValueError("One trading day required")
    return dict(
        day=next(iter(days)).isoformat(),
        securities=sorted(values.values(), key=lambda x: -x["volume"]),
    )


def freshness(records, clock, received, session, checked):
    if not timedelta(0) <= clock - checked <= timedelta(seconds=15) or not timedelta(
        0
    ) <= clock - received <= timedelta(seconds=15):
        return "HEARTBEAT LOST", []
    if session != "NORMAL_OPEN":
        return "SESSION CLOSED OR RESTRICTED", []
    live = []
    for row in records:
        age = (clock - timestamp(row["at"])).total_seconds()
        last = (clock - timestamp(row["trade"])).total_seconds()
        if 0 <= age <= 10 and 0 <= last <= 10:
            live.append(row)
    return ("FRESH" if len(live) == len(records) and live else "PARTIAL" if live else "STALE"), live


class Desk:
    def __init__(self, folder, provider=None):
        self.root = Path(folder)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.cache = self.root / "archive-22A.zip"
        self.provider = provider
        self.lock = RLock()
        self.stop = Event()
        self.status = {
            "archive": "READY TO LOAD" if self.cache.exists() else "NOT LOADED",
            "rss": "OFF",
            "quotes": "CONNECTING" if provider else "NO ACCOUNT",
            "company": "WAITING" if provider else "NO ACCOUNT",
            "minutes": "NOT STARTED",
        }
        self.state = {}
        self.busy = set()
        self.blocked = set()
        self.incidents = deque(maxlen=20)
        self.rss_enabled = False
        self.version = 0
        self.revision = 1
        self._rss_reset = False
        self._rss_wake = Event()
        self.log_lock = RLock()
        self._log_secured = False
        self.aliases = {}
        self.threads = set()
        self.timers = {}
        self.rss_generation = 0

    def _bump(self):
        # Caller holds self.lock.
        self.revision += 1

    def record(self, event, **fields):
        try:
            with self.log_lock:
                path = self.root / "evidence.jsonl"
                created = not path.exists()
                if not created and path.stat().st_size >= 2 * MB:
                    os.replace(path, path.with_suffix(".jsonl.1"))
                    created = True
                with path.open("a", encoding="utf-8") as f:
                    f.write(
                        json.dumps(
                            dict(event=event, at=now().isoformat(), **fields), allow_nan=False
                        )
                        + "\n"
                    )
                if created and not self._log_secured:
                    try:
                        from deploy.secure_file import restrict

                        restrict(path)
                    except (OSError, ValueError, Exception):
                        pass
                    self._log_secured = True
        except OSError:
            with self.lock:
                self.incidents.appendleft(
                    [
                        now().isoformat(),
                        "evidence",
                        "Cannot write the log. Check disk space and folder permissions.",
                    ]
                )
                self._bump()

    def launch(self, target):
        def execute():
            try:
                target()
            finally:
                with self.lock:
                    self.threads.discard(thread)

        with self.lock:
            thread = Thread(target=execute, daemon=True)
            self.threads.add(thread)
            thread.start()

    def close(self):
        self.stop.set()
        self._rss_wake.set()
        deadline = time.monotonic() + 4
        with self.lock:
            workers = list(self.threads)
        for worker in workers:
            worker.join(max(0, deadline - time.monotonic()))

    def dispatch(self, topic, fn):
        with self.lock:
            if topic in self.busy or topic in self.blocked or self.stop.is_set():
                return False
            if topic in {"quotes", "company", "minutes"} and not self.provider:
                return False
            self.busy.add(topic)
            self.status[topic] = "WORKING"
            self._bump()
            generation = self.rss_generation
            version = self.version

        def run():
            try:
                data = fn()
                with self.lock:
                    if (
                        version == self.version
                        and (topic != "rss" or generation == self.rss_generation)
                        and topic not in self.blocked
                        and not self.stop.is_set()
                    ):
                        self.state[topic] = data
                        self.timers[topic] = time.monotonic()
                        if topic == "quotes":
                            self.aliases.update(
                                {
                                    r["symbol"]: r["key"]
                                    for r in data.get("items", [])
                                    if r.get("symbol")
                                }
                            )
                        self.status[topic] = "OK"
                        self._bump()
            except Exception as exc:
                with self.lock:
                    if (
                        version == self.version
                        and topic not in self.blocked
                        and (topic != "rss" or generation == self.rss_generation)
                    ):
                        self.state.pop(topic, None)
                        msg = (
                            str(exc)
                            if isinstance(exc, Unavailable)
                            else "Unavailable or invalid response"
                        )
                        if topic in {"quotes", "company", "minutes"} and (
                            getattr(exc, "fenced", False)
                        ):
                            # A refusal applies to the credential. Fence every in-flight response.
                            self.blocked.update(("quotes", "company", "minutes"))
                            self.provider = None
                            for feed in ("quotes", "company", "minutes"):
                                self.state.pop(feed, None)
                                self.status[feed] = msg
                        self.status[topic] = msg
                        self.incidents.appendleft([now().isoformat(), topic, msg])
                        self._bump()
                self.record("UNAVAILABLE", topic=topic, reason=type(exc).__name__)
            finally:
                with self.lock:
                    self.busy.discard(topic)
                    self._bump()

        self.launch(run)
        return True

    def archive(self, provided=None):
        if provided is not None:
            raw = provided
        elif self.cache.exists():
            if self.cache.stat().st_size > 25 * MB:
                raise Unavailable("Archive too large. Clear the local cache.")
            raw = self.cache.read_bytes()
        else:
            raw, _ = fetch(ARCHIVE, limit=25 * MB)
        if digest(raw) != ARCHIVE_SHA:
            raise Unavailable(
                "Archive checksum mismatch. Clear cache and verify the pinned release."
            )
        self.record("REPRODUCTION_STARTED", dataset=ARCHIVE_SHA, protocol="22A")
        result = study_archive(raw)
        if provided is not None or not self.cache.exists():
            handle = tempfile.NamedTemporaryFile(
                dir=self.root, prefix="archive-22A-", suffix=".part", delete=False
            )
            temp = Path(handle.name)
            try:
                with handle as out:
                    out.write(raw)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(temp, self.cache)
            finally:
                temp.unlink(missing_ok=True)
        self.record(
            "RETIRED_REPRODUCTION",
            trial=result["trial"],
            model=result["model_hash"],
            split=result["manifest"]["split_hash"],
            cases=result["final"]["case_hash"],
            approved=False,
        )
        return result

    def purge(self):
        with self.lock:
            if "archive" in self.busy or "minutes" in self.busy:
                raise ValueError("Wait for the research job to finish before clearing data.")
            self.version += 1
            existed = self.cache.exists()
            self.cache.unlink(missing_ok=True)
            for part in self.root.glob("archive-22A*.part"):
                part.unlink(missing_ok=True)
            self.aliases.clear()
            self.timers.clear()
            self.state.clear()
            self.status.update(
                archive="NOT LOADED",
                minutes="NOT STARTED",
                rss="PAUSED",
                quotes="PAUSED",
                company="PAUSED",
            )
            self.blocked.update(["rss", "quotes", "company", "minutes"])
            self.provider = None
            self.rss_enabled = False
            self._bump()
        self.record("CACHE_REMOVED", had_archive=existed)

    def load_day(self, raw):
        with self.lock:
            version = self.version
        data = import_daily(raw)
        with self.lock:
            if version != self.version:
                raise ValueError("Cleared while importing")
            self.state["daily"] = data | dict(received=now().isoformat(), sha=digest(raw))
            self._bump()
        self.record("DAILY_IMPORT", sha=digest(raw), day=data["day"], count=len(data["securities"]))

    def headlines(self):
        raw, at = fetch(ET_URL)
        return dict(items=rss(raw, at), received=at.isoformat())

    def _get_provider(self):
        with self.lock:
            source = self.provider
        if source is None:
            raise Unavailable("Provider unavailable.")
        return source

    def quote_load(self):
        source = self._get_provider()
        status, checked = source.session()
        if status != "NORMAL_OPEN":
            return dict(
                items=[], session=status, checked=checked.isoformat(), received=checked.isoformat()
            )
        rows, stamp, sha = source.quotes()
        return dict(
            items=rows,
            session=status,
            received=stamp.isoformat(),
            checked=checked.isoformat(),
            sha=sha,
        )

    def companies(self):
        source = self._get_provider()
        items, at = source.news()
        with self.lock:
            aliases = dict(self.aliases)
            old = {(r["key"], r["link"]): r for r in self.state.get("company", {}).get("items", [])}
        for row in items:
            prior = old.get((row["key"], row["link"]))
            row["hash"] = fingerprint([row["title"], row["published"]])
            if prior and prior["hash"] == row["hash"]:
                row["received"] = prior["received"]
            row["revision"] = (
                1 if not prior else prior["revision"] + int(prior["hash"] != row["hash"])
            )
            row["facts"] = facts(row["title"], aliases)
            if row["facts"]["issuer"] != row["key"]:
                row["facts"] = None
        return dict(
            items=items, received=at.isoformat(), truncated=getattr(source, "truncated", False)
        )

    def minutes(self, key=None):
        source = self._get_provider()
        end = now().astimezone(IST).date() - timedelta(days=1)
        key = key or source.keys[0]
        if key not in source.keys:
            raise ValueError("Unknown study instrument")
        rows, excluded, at, sha = source.history(key, end - timedelta(days=20), end)
        self.record(
            "MINUTE_STUDY", sha=sha, received=at.isoformat(), excluded=excluded, rows=len(rows)
        )
        try:
            result = minute_study(key, rows)
        except ValueError as error:
            raise Unavailable(
                "Study needs six complete sessions and all three training classes."
            ) from error
        return result | dict(received=at.isoformat(), sha=sha, excluded=excluded)

    def start(self):
        def loop():
            next_at = {}
            while not self.stop.is_set():
                self.expire_content(now())
                with self.lock:
                    rss_on = self.rss_enabled
                    has_provider = self.provider is not None
                    if self._rss_reset:
                        next_at.pop("rss", None)
                        self._rss_reset = False
                jobs = [("rss", self.headlines, 300)] if rss_on else []
                if has_provider:
                    jobs.extend([("quotes", self.quote_load, 6), ("company", self.companies, 180)])
                for key, job, interval in jobs:
                    if time.monotonic() >= next_at.get(key, 0) and self.dispatch(key, job):
                        next_at[key] = time.monotonic() + interval
                self._rss_wake.wait(0.5)
                self._rss_wake.clear()

        self.launch(loop)

    def action(self, kind, raw=b""):
        if kind == "purge":
            self.purge()
        elif kind == "rss":
            with self.lock:
                if self.rss_enabled:
                    self.rss_enabled = False
                    self.rss_generation += 1
                    self.state.pop("rss", None)
                    self.status["rss"] = "OFF"
                    self._bump()
                    return
                if "rss" in self.blocked:
                    raise ValueError("Feed unavailable")
                self.rss_enabled = True
                self.status["rss"] = "CONNECTING"
                self._rss_reset = True
                self._rss_wake.set()
                self._bump()
        elif kind == "daily":
            self.load_day(raw)
        elif kind == "archive" and self.dispatch("archive", lambda: self.archive(raw or None)):
            pass
        elif kind == "minutes":
            with self.lock:
                source = self.provider
            if source is None:
                raise ValueError("Request unavailable or already in progress")
            key = raw.decode("ascii") if raw else source.keys[0]
            if key not in source.keys or not self.dispatch("minutes", lambda: self.minutes(key)):
                raise ValueError("Select an available instrument and wait for any running study.")
        else:
            raise ValueError("Request unavailable or already in progress")

    def expire_content(self, clock):
        pending = []
        with self.lock:
            for feed, ttl in (("rss", 600), ("company", 360), ("quotes", 15)):
                entry = self.state.get(feed)
                if entry and (
                    time.monotonic() - self.timers.get(feed, time.monotonic()) > ttl
                    or not 0 <= (clock - timestamp(entry["received"])).total_seconds() <= ttl
                ):
                    self.state.pop(feed)
                    self.status[feed] = "HEARTBEAT LOST" if feed == "quotes" else "STALE"
                    self._bump()
                    pending.append((feed, ttl, len(entry.get("items", []))))
        for feed, ttl, count in pending:
            self.record("CONTENT_EXPIRED", source=feed, ttl_seconds=ttl, items=count)

    def snapshot(self):
        clock = now()
        self.expire_content(clock)
        with self.lock:
            data = dict(self.state)
            states = dict(self.status)
            if q := data.get("quotes"):
                states["quotes"], visible = freshness(
                    q["items"],
                    clock,
                    timestamp(q["received"]),
                    q["session"],
                    timestamp(q["checked"]),
                )
                if states["quotes"] == "FRESH" and len(visible) < len(
                    getattr(self.provider, "keys", [])
                ):
                    states["quotes"] = "PARTIAL"
                data["quotes"] = q | dict(items=visible)
            return dict(
                revision=self.revision,
                status=states,
                data=data,
                provider=self.provider is not None,
                keys=list(getattr(self.provider, "keys", [])),
                rss_enabled=self.rss_enabled,
                minutes_allowed=self.provider is not None and "minutes" not in self.blocked,
                incidents=list(self.incidents),
                busy=sorted(self.busy),
                clock=clock.isoformat(),
            )

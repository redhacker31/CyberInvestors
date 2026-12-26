"""Short-lived, per-instrument historical models. Only closed prices may become origins."""

import sqlite3
from collections import OrderedDict
from datetime import time
from hashlib import sha256
from threading import Lock

from apps.outlook.demo import EXAMPLES
from nifds.connectors.outlook import DAY, INDEX, identity
from nifds.connectors.private import Unavailable
from nifds.research.direction import (
    INTRADAY,
    MONTHS,
    VERSION,
    day_cases,
    forecast,
    minute_cases,
    validate,
)

MAX_AGE = 75


def regular(market, t):
    return market == "NORMAL_OPEN" and time(9, 15) <= t.time() < time(15, 30)


def missing(horizons, unit, reason):
    return [dict(h=h, unit=unit, reason=reason) for h in horizons]


def train(bars, daily):
    cases = day_cases(bars) if daily else minute_cases(bars)
    return {h: (values, validate(values, daily)) for h, values in cases.items()}


class Instrument:
    def __init__(self, key):
        self.key = key
        self.lock = Lock()
        self.history = {}
        self.last = None
        self.asof = None
        self.issued = {}
        self.revision = None
        self.journal_backfill = None

    def model(self, source, end, daily, now):
        record = self.history.get(daily)
        expected = bool(daily and end == now.date() and record and record[2][-1][0] < end)
        if (
            record
            and end == record[0]
            and 0 <= (now - record[1]).total_seconds() < (60 if expected else 1800)
        ):
            return record[2:]
        series = source.historical(self.key, end, daily)
        if not series:
            raise Unavailable("No history for this instrument.")
        prepared = train(series, daily)
        digest = sha256(repr(series).encode()).hexdigest()
        self.history[daily] = (end, now, series, prepared, digest)
        return series, prepared, digest

    def issue(self, model, prices, daily, digest, mode, source, observed=None):
        # Freeze the first estimate for each reference. Do not retrospectively
        # substitute a corrected candle into an already displayed forecast.
        reference = observed or prices[-1][0]
        ref = (daily, mode, reference)
        fingerprint = sha256(repr(prices[-61:] if daily else prices[-15:]).encode()).hexdigest()
        if ref in self.issued:
            previous, rows = self.issued[ref]
            if previous != fingerprint:
                raise Unavailable("The provider revised a reference price. Waiting for a new bar.")
            return rows
        rows = []
        for h, (cases, metrics) in model.items():
            row = forecast(cases, prices, h, daily, metrics)
            if "signal" in row:
                row.update(
                    source=mode,
                    issued=source.clock().isoformat(),
                    asof=reference.isoformat(),
                    basis=digest,
                    origin_hash=fingerprint,
                    version=VERSION,
                )
            rows.append(row)
        if any("signal" in row for row in rows):
            self.issued[ref] = fingerprint, rows
        return rows

    def read(self, source):
        initial = source.clock()
        revision = getattr(source, "revision", None)
        if self.revision != revision:
            self.revision = revision
            self.history.clear()
            self.last = None
        if (
            self.last
            and 0 <= (initial - self.asof).total_seconds() < 10
            and self.last["ttl"] > (initial - self.asof).total_seconds()
        ):
            return dict(self.last, ttl=self.last["ttl"] - (initial - self.asof).total_seconds())
        day = initial.date()
        if self.asof and self.asof.date() != day:
            self.issued.clear()
            self.history.clear()
            self.journal_backfill = None
        status = source.market()
        opened = regular(status, initial)
        end = day if initial.time() >= time(15, 35) and not opened else day - DAY
        notes = []
        models = {}
        for daily in (True, False) if opened else (True,):
            try:
                models[daily] = self.model(source, end if daily else day - DAY, daily, initial)
            except Unavailable as e:
                if source.stopped:
                    raise
                notes.append(str(e))
            except (ValueError, KeyError, TypeError, IndexError, OverflowError):
                if source.stopped:
                    raise
                notes.append(
                    ("Daily" if daily else "Minute") + " history unavailable or inconsistent."
                )
        current = []
        if opened:
            try:
                current = source.current(self.key)
            except Unavailable as e:
                if source.stopped:
                    raise
                notes.append(str(e))
            except (ValueError, KeyError, TypeError, IndexError, OverflowError):
                if source.stopped:
                    raise
                notes.append("Could not verify the current minute feed.")
        now = source.clock()
        if now.date() != day or opened != regular(status, now) or source.stopped:
            raise Unavailable("Session changed during refresh. Retry.")
        fresh = bool(
            opened
            and current
            and current[-1][0].date() == day
            and 0 <= (now - current[-1][0]).total_seconds() < MAX_AGE
        )
        daily_prices = models.get(True, ([],))[0]
        rows = []
        if status == "WAITING_FOR_FEED":
            msg = "Waiting for a fresh NSE update."
        elif not opened:
            msg = "Intraday forecasts pause outside regular NSE trading."
        elif not fresh:
            msg = "Waiting for a fresh completed one-minute candle."
        elif False not in models:
            msg = "Minute training history is unavailable."
        elif (day - models[False][0][-1][0].date()).days > 7:
            msg = "Minute training history is too old."
        else:
            msg = ""
        if msg:
            rows += missing(INTRADAY, "min", msg)
        else:
            rows += self.issue(models[False][1], current, False, models[False][2], "minute", source)
        if not daily_prices or (day - daily_prices[-1][0]).days > 7:
            rows += missing(MONTHS, "mo", "No sufficiently recent daily history.")
        else:
            base = daily_prices + ([(day, current[-1][1])] if fresh else [])
            # Intraday monthly estimates use today's latest completed minute as a provisional close.
            rows += self.issue(
                models[True][1],
                base,
                True,
                models[True][2],
                "provisional" if fresh else "close",
                source,
                current[-1][0] if fresh else None,
            )
            if not fresh:
                notes.append("Monthly estimates use the dated daily close shown here.")
        done = source.clock()
        if done.date() != day or regular(status, done) != opened or source.stopped:
            raise Unavailable("Session changed during calculation.")
        ttl = 120 if status == "NORMAL_CLOSE" else 40
        if fresh:
            ttl = min(
                ttl,
                MAX_AGE - (done - current[-1][0]).total_seconds(),
                (done.replace(hour=15, minute=30, second=0, microsecond=0) - done).total_seconds(),
            )
            if ttl <= 0:
                raise Unavailable("Minute expired. Waiting for a new bar.")
        basis = current if fresh else daily_prices
        recent = basis[-90:]
        if not fresh and recent and (day - recent[-1][0]).days > 7:
            recent = []
        scores = None
        if getattr(source, "journal", None):
            try:
                if False in models:
                    previous = models[False][0]
                elif getattr(source, "nse", False):
                    # Avoid refetching 28 days of 1-minute history on every closed-session poll.
                    if self.journal_backfill and self.journal_backfill[0] == day:
                        previous = self.journal_backfill[1]
                    else:
                        previous = source.historical(self.key, day - DAY, False)
                        self.journal_backfill = (day, previous)
                else:
                    previous = []
                today = current or (
                    source.current(self.key) if getattr(source, "nse", False) else []
                )
                scores = source.journal.process(
                    self.key, rows, previous + today, daily_prices, done
                )
                notes.append("Local journal enabled. Scores exclude exact probability ties.")
            except sqlite3.Error:
                notes.append("Journal unavailable. Check folder permissions and disk space.")
            except ValueError as exc:
                raise Unavailable("Journal inputs changed. Wait for a new reference.") from exc
        skew = getattr(source, "clock_skew", None)
        if skew is not None and abs(skew) > 5:
            notes.append(f"PC clock differs from provider time by {skew:+.1f} s. Sync Windows time.")
        self.asof = done
        self.last = dict(
            key=self.key,
            version=VERSION,
            demo=source.demo,
            market=status,
            provider=getattr(source, "label", "Demo" if source.demo else "Upstox"),
            fresh=fresh,
            open=opened,
            checked=done.isoformat(),
            ttl=ttl,
            notes=notes,
            rows=rows,
            journal=scores,
            clock_skew=skew,
            chart=[[t.isoformat(), p] for t, p in recent],
        )
        if getattr(source, "terminal", False):
            self.last["minutes"] = [[t.isoformat(), p] for t, p in current[-375:]] if fresh else []
            self.last["daily"] = [[t.isoformat(), p] for t, p in daily_prices[-250:]]
            get_ohlc = getattr(source, "get_ohlc", None)
            if callable(get_ohlc):
                daily_ohlc = get_ohlc(self.key, True)
                minute_ohlc = get_ohlc(self.key, False) if fresh else []
                if daily_ohlc:
                    self.last["daily_ohlc"] = daily_ohlc
                if minute_ohlc:
                    self.last["minute_ohlc"] = minute_ohlc
        return self.last


class Board:
    def __init__(self, source):
        self.source = source
        self.active = OrderedDict()
        self.lock = Lock()

    def query(self, key):
        if self.source.stopped:
            raise Unavailable("Access stopped. Check the token or rate limit and restart.")
        if self.source.demo:
            if key not in INDEX and key not in getattr(self.source, "examples", EXAMPLES):
                raise Unavailable("Use a demo instrument.")
        elif getattr(self.source, "nse", False):
            self.source.identity(key)
        else:
            identity(key)
        with self.lock:
            if key not in self.active:
                if len(self.active) >= 6:
                    candidate = next(
                        (
                            k
                            for k, r in self.active.items()
                            if k not in INDEX and not r.lock.locked()
                        ),
                        None,
                    )
                    if candidate is None:
                        raise Unavailable("Too many active instruments. Wait for refresh.")
                    del self.active[candidate]
                self.active[key] = Instrument(key)
            instrument = self.active[key]
            self.active.move_to_end(key)
            if not instrument.lock.acquire(blocking=False):
                raise Unavailable("Already refreshing this instrument. Retry shortly.")
        try:
            return instrument.read(self.source)
        finally:
            instrument.lock.release()

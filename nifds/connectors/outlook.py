"""Read-only NSE instrument lookup, market status and closed bars for one private desktop."""

import gzip
import io
import json
import re
import time
from collections import OrderedDict, deque
from datetime import timedelta
from threading import Lock
from urllib.parse import quote, urlencode

from nifds.connectors.private import (
    IST,
    KEY,
    MB,
    NSE_LIST,
    UP,
    Unavailable,
    candle_rows,
    fetch,
    now,
    number,
    timestamp,
    unpack,
)

INDEX = {"NSE_INDEX|Nifty 50": "NIFTY 50", "NSE_INDEX|Nifty Bank": "BANK NIFTY"}
DAY = timedelta(days=1)


def identity(key):
    if not isinstance(key, str) or not (key in INDEX or KEY.fullmatch(key)):
        raise Unavailable("Choose an NSE equity, NIFTY 50 or BANK NIFTY.")
    return key


def daily_ohlcv(raw, start, end):
    prices = {}
    vols = {}
    for entry in unpack(raw)["data"]["candles"]:
        stamp, o, h, lo, c, *rest = entry
        vol = rest[0] if rest else 0
        d = timestamp(stamp).astimezone(IST).date()
        if not start <= d <= end or not number(lo) <= min(number(o), number(c)) <= max(
            o, c
        ) <= number(h):
            raise Unavailable("Invalid daily candle.")
        item = (o, h, lo, c)
        if prices.setdefault(d, item) != item:
            raise Unavailable("Conflicting daily revisions.")
        vols[d] = vol if type(vol) in (int, float) and vol >= 0 else 0
    return [(d, *prices[d], vols[d]) for d in sorted(prices)]


def daily_rows(raw, start, end):
    return [(d, c) for d, _o, _h, _lo, c, _v in daily_ohlcv(raw, start, end)]


def minutes_ohlcv(raw, received, begin, end):
    rows, _ = candle_rows(raw, received)
    result = [(timestamp(row[0]).astimezone(IST), row[1], row[2], row[3], row[4], row[5]) for row in rows]
    if not all(begin <= stamp.date() <= end for stamp, *_ in result):
        raise Unavailable("Minute date mismatch.")
    return result


def minutes(raw, received, begin, end):
    return [(stamp, c) for stamp, _o, _h, _lo, c, _v in minutes_ohlcv(raw, received, begin, end)]


class Provider:
    demo = False

    def __init__(self, token):
        if not re.fullmatch(r"[A-Za-z0-9_.~+/=-]{8,8192}", token):
            raise Unavailable("Check the Analytics Token in the console.")
        self._token = token
        self._guard = Lock()
        self._recent = deque()
        self.stopped = False
        self._list_lock = Lock()
        self._listing = None
        self._status_lock = Lock()
        self._status = None
        self.daily_ohlc = OrderedDict()
        self.minute_ohlc = OrderedDict()

    @staticmethod
    def _remember(cache, key, value, limit=16):
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > limit:
            cache.popitem(last=False)

    def get_ohlc(self, key, daily):
        with self._guard:
            rows = (self.daily_ohlc if daily else self.minute_ohlc).get(key, [])
            return [[t.isoformat(), c, o, h, lo, v] for t, o, h, lo, c, v in rows]

    def clock(self):
        return now().astimezone(IST)

    def _read(self, path):
        with self._guard:
            if self.stopped:
                raise Unavailable(
                    "Provider access stopped. Restart after checking permissions and limits."
                )
            tick = time.monotonic()
            while self._recent and tick - self._recent[0] >= 1800:
                self._recent.popleft()
            if len(self._recent) >= 1200 or (
                len(self._recent) >= 12 and tick - self._recent[-12] < 1
            ):
                raise Unavailable("Local request budget reached. Pause before retrying.")
            self._recent.append(tick)
        try:
            result = fetch(UP + path, self._token, limit=4 * MB)
        except Unavailable as exc:
            if str(exc).startswith(("Access denied", "Rate limited")):
                self.stopped = True
            raise
        if self.stopped:
            raise Unavailable("Provider access stopped.")
        return result

    def directory(self, query):
        """Optional in-memory lookup without sending an Analytics Token to the file host."""
        with self._list_lock:
            today = self.clock().date()
            if not self._listing or self._listing[0] != today:
                self._listing = (today, load_directory())
        q = query.strip().upper()
        if not q:
            return []
        selected = [r for r in self._listing[1] if any(q in v.upper() for v in r.values())]
        return sorted(selected, key=lambda r: r["symbol"].upper() != q)[:30]

    def search(self, query):
        q = query.upper().strip()
        if q.replace(" ", "") in ("NIFTY", "NIFTY50"):
            return [dict(key=next(iter(INDEX)), symbol="NIFTY 50", name="NSE index")]
        if q.replace(" ", "") in ("BANKNIFTY", "NIFTYBANK"):
            return [dict(key="NSE_INDEX|Nifty Bank", symbol="BANK NIFTY", name="NSE index")]
        if re.fullmatch(r"IN[A-Z0-9]{9}[0-9]", q):
            q = "NSE_EQ|" + q
        if KEY.fullmatch(q):
            return [
                dict(
                    key=q,
                    symbol=q.split("|")[1],
                    name="Direct equity key. Confirm ISIN before use.",
                )
            ]
        if not re.fullmatch(r"[A-Z0-9 &.()_+'-]{1,50}", q):
            raise Unavailable("Enter an NSE trading symbol or ISIN.")
        raw, _ = self._read(
            "/v2/instruments/search?"
            + urlencode(dict(query=q, exchanges="NSE", segments="EQ", records=30))
        )
        data = json.loads(raw)
        if data.get("status") != "success" or not isinstance(data.get("data"), list):
            raise Unavailable("Search unavailable. Try entering an ISIN.")
        return sorted(self._equities(data["data"]), key=lambda r: r["symbol"].upper() != q)[:30]

    @staticmethod
    def _equities(data):
        matches = {}
        for r in data:
            key = r.get("instrument_key", "")
            if (
                r.get("segment") != "NSE_EQ"
                or r.get("exchange") != "NSE"
                or not KEY.fullmatch(key)
                or r.get("isin", key[7:]) != key[7:]
            ):
                continue
            symbol = str(r["trading_symbol"])[:50]
            matches[key] = dict(key=key, symbol=symbol, name=str(r.get("name") or symbol)[:100])
        return list(matches.values())

    def market(self):
        with self._status_lock:
            t = self.clock()
            if (
                self._status
                and 0 <= (t - self._status[0]).total_seconds() < 12
                and not self.stopped
            ):
                return self._status[1]
            raw, received = self._read("/v2/market/status/NSE")
            data = unpack(raw)["data"]
            if data.get("exchange") != "NSE" or not re.fullmatch("[A-Z_]{2,50}", data["status"]):
                raise Unavailable("Unable to verify the exchange session.")
            status = data["status"]
            if status == "NORMAL_OPEN":
                stamp = timestamp(data["last_updated"]).astimezone(IST)
                if stamp.date() != received.astimezone(IST).date() or stamp > received + timedelta(
                    seconds=5
                ):
                    raise Unavailable("Exchange timestamp is inconsistent. Check the PC clock.")
            self._status = (received, status)
            return status

    def recent_status(self):
        snapshot = self._status
        if (
            not snapshot
            or self.stopped
            or not 0 <= (self.clock() - snapshot[0]).total_seconds() < 32
        ):
            return None
        return snapshot[1]

    def historical(self, key, end, daily):
        unit = "days" if daily else "minutes"
        begin = end - timedelta(days=1825 if daily else 27)
        path = f"/v3/historical-candle/{quote(identity(key), safe='')}/{unit}/1/{end}/{begin}"
        raw, at = self._read(path)
        if end > at.astimezone(IST).date():
            raise Unavailable("Future history request.")
        if daily:
            rows = daily_ohlcv(raw, begin, end)
            with self._guard:
                self._remember(self.daily_ohlc, key, rows[-250:], 12)
            return [(d, c) for d, _o, _h, _lo, c, _v in rows]
        return minutes(raw, at, begin, end)

    def current(self, key):
        raw, at = self._read(
            "/v3/historical-candle/intraday/" + quote(identity(key), safe="") + "/minutes/1"
        )
        d = at.astimezone(IST).date()
        ohlc = minutes_ohlcv(raw, at, d, d)
        bars = [(t, c) for t, _o, _h, _lo, c, _v in ohlc]
        cut = at.astimezone(IST).replace(second=0, microsecond=0)
        if bars and bars[-1][0] >= cut:
            with self._guard:
                self._remember(self.minute_ohlc, key, ohlc[-375:], 12)
            return bars
        # Intraday history may lag. Only use the provider's previous closed
        # 1-minute quote, never the unfinished live candle or an undated LTP.
        quote_raw, received = self._read(
            "/v3/market-quote/ohlc?" + urlencode(dict(instrument_key=key, interval="I1"))
        )
        rows = list(unpack(quote_raw)["data"].values())
        if len(rows) != 1 or rows[0].get("instrument_token") != key:
            raise Unavailable("Quote identity mismatch.")
        prev = rows[0].get("prev_ohlc")
        if not prev:
            with self._guard:
                self._remember(self.minute_ohlc, key, ohlc[-375:], 12)
            return bars
        entry = [prev[f] for f in ("ts", "open", "high", "low", "close")] + [
            prev.get("volume") or 0
        ]
        payload = json.dumps({"status": "success", "data": {"candles": [entry]}}).encode()
        patch_ohlc = minutes_ohlcv(payload, received, d, d)
        patch = [(t, c) for t, _o, _h, _lo, c, _v in patch_ohlc]
        if patch and bars and patch[0][0] > bars[-1][0] + timedelta(minutes=1):
            raise Unavailable("Missing intermediate minutes. Waiting for history.")
        if patch and (not bars or patch[0][0] > bars[-1][0]):
            bars.extend(patch)
            ohlc.extend(patch_ohlc)
        elif patch and bars[-1][0] == patch[0][0] and patch[0][1] != bars[-1][1]:
            raise Unavailable("Conflicting price feeds.")
        with self._guard:
            self._remember(self.minute_ohlc, key, ohlc[-375:], 12)
        return bars


def load_directory():
    raw, _ = fetch(NSE_LIST, limit=16 * MB)
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            content = stream.read(96 * MB + 1)
    except (gzip.BadGzipFile, EOFError, OSError) as e:
        raise Unavailable("Incomplete directory. Retry symbol search.") from e
    if len(content) > 96 * MB:
        raise Unavailable("Directory too large. Use symbol search or ISIN.")
    listing = json.loads(content)
    if not isinstance(listing, list):
        raise Unavailable("Invalid instrument list.")
    if not set(INDEX).issubset({r.get("instrument_key") for r in listing}):
        raise Unavailable("Could not verify both NSE index identifiers in the listing.")
    items = Provider._equities(listing)
    if not items:
        raise Unavailable("No NSE equity instruments found.")
    return items

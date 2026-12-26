"""Read-only NSE MCP client for personal, informational displays. Only fixed informational calculations."""

import http.client
import json
import ssl
import time
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import date, datetime, timedelta
from datetime import time as wall
from itertools import count
from threading import Lock, RLock
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from nifds.connectors.holidays import holiday_reason, is_trading_day
from nifds.connectors.nse import ALIASES, clock_ist
from nifds.connectors.nse_cm import SYMBOL
from nifds.connectors.outlook import INDEX
from nifds.connectors.private import IST, MB, Unavailable, number
from nifds.http_utils import describe_network_error, parse_server_skew
from nifds.research.public_outlook import Track, in_session
from nifds.version import USER_AGENT, VERSION

_DEFAULT_BUILD_OPENER = build_opener
_SSL_CONTEXT = ssl.create_default_context()

BASE = "https://mcp.nseindia.in/"
MARKET = BASE + "cmmkt/mcp"
HISTORY = BASE + "bhavcopy/cm/mcp"
PROTOCOL = "2025-03-26"
NAMES = dict(zip(INDEX, ("NIFTY 50", "NIFTY BANK"), strict=True))
ALLOWED = {
    MARKET: {"cm_get_stock_quote", "cm_get_index_quote"},
    HISTORY: {"get_stock_history", "get_index_history", "search_symbols"},
}
BAD = "NSE returned incomplete or inconsistent data."
OFFLINE = "NSE did not respond. Check your internet connection and try Refresh."
LIMIT = "NSE is limiting requests. Please wait before refreshing."
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def decode(raw, event_stream=False):
    try:
        if event_stream:
            raw = next(line[5:].strip() for line in raw.splitlines() if line.startswith(b"data:"))
        reply = json.loads(raw)
        if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0":
            raise ValueError
        return reply
    except (ValueError, StopIteration, RecursionError):
        raise Unavailable(BAD) from None


class Endpoint:
    def __init__(self, url):
        if url not in ALLOWED:
            raise ValueError("Unsupported NSE endpoint")
        self.url = url
        parts = urlsplit(url)
        self._host = parts.netloc
        self._path = parts.path
        self.lock = RLock()
        self._pool = []
        self.version = None
        self.session = None
        self.retry = 0
        self.clock_skew = None
        self.ids = count(1)

    def close(self):
        with self.lock:
            conns, self._pool = self._pool, []
        for conn in conns:
            try:
                conn.close()
            except OSError:
                pass

    def _pooled_post(self, payload, headers):
        """Reuse TLS keep-alive connections for fixed NSE HTTPS paths without following redirects."""
        conn = None
        with self.lock:
            if self._pool:
                conn = self._pool.pop()
        for attempt in range(2):
            reused = conn is not None
            try:
                if conn is None:
                    conn = http.client.HTTPSConnection(
                        self._host, 443, timeout=12, context=_SSL_CONTEXT
                    )
                conn.request("POST", self._path, body=payload, headers=headers)
                response = conn.getresponse()
                status = response.status
                resp_headers = response.headers
                if status >= 400:
                    response.read(4096)
                    self._return_conn(conn)
                    conn = None
                    raise HTTPError(self.url, status, response.reason or "", resp_headers, None)
                if 300 <= status < 400:
                    response.read(4096)
                    self._return_conn(conn)
                    conn = None
                    raise Unavailable(OFFLINE)
                body = response.read(2 * MB + 1)
                self._return_conn(conn)
                conn = None
                return body, resp_headers
            except (http.client.HTTPException, OSError):
                if conn is not None:
                    try:
                        conn.close()
                    except OSError:
                        pass
                    conn = None
                if reused and attempt == 0:
                    continue
                raise

    def _return_conn(self, conn):
        if conn is None:
            return
        with self.lock:
            if len(self._pool) < 4:
                self._pool.append(conn)
                return
        try:
            conn.close()
        except OSError:
            pass

    def send(self, method, params=None, *, _state=None):
        with self.lock:
            version, session = _state if _state is not None else (self.version, self.session)
        headers = {
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if version:
            headers["MCP-Protocol-Version"] = version
        if session:
            headers["Mcp-Session-Id"] = session
        msg = dict(jsonrpc="2.0", method=method)
        if params is not None:
            msg.update(id=next(self.ids), params=params)
        payload = json.dumps(msg).encode()
        resp_headers = None
        try:
            if build_opener is _DEFAULT_BUILD_OPENER:
                raw, resp_headers = self._pooled_post(payload, headers)
            else:
                req = Request(self.url, data=payload, headers=headers)  # noqa: S310 - two fixed HTTPS paths
                with build_opener(NoRedirect).open(req, timeout=12) as response:
                    resp_headers = response.headers
                    if params is None:
                        return {}
                    raw = response.read(2 * MB + 1)
            skew = parse_server_skew(resp_headers)
            if skew is not None:
                with self.lock:
                    self.clock_skew = skew
            if params is None:
                return {}
            if method == "initialize":
                new_session = resp_headers.get("Mcp-Session-Id") if resp_headers else None
                if new_session and not (
                    len(new_session) <= 512 and new_session.isascii() and new_session.isprintable()
                ):
                    raise Unavailable(BAD)
                with self.lock:
                    self.session = new_session
            events = (
                resp_headers is not None
                and resp_headers.get_content_type() == "text/event-stream"
            )
            if len(raw) > 2 * MB:
                raise Unavailable(BAD)
        except HTTPError as exc:
            with exc:
                if exc.code == 429:
                    retry = exc.headers.get("Retry-After", "60") if exc.headers else "60"
                    with self.lock:
                        self.retry = time.monotonic() + max(
                            60, min(3600, int(retry) if retry.isdigit() and len(retry) < 6 else 60)
                        )
                    raise Unavailable(LIMIT) from None
                if exc.code == 404:
                    with self.lock:
                        self.version = self.session = None
                    err = Unavailable(f"NSE service unavailable (HTTP {exc.code}). Retry later.")
                    err.session_expired = True
                    raise err from None
                raise Unavailable(
                    f"NSE service unavailable (HTTP {exc.code}). Retry later."
                ) from None
        except (http.client.HTTPException, OSError, TimeoutError) as exc:
            raise Unavailable(describe_network_error(exc, "NSE")) from None
        reply = decode(raw, events)
        if reply.get("id") != msg["id"] or not isinstance(reply.get("result"), dict):
            raise Unavailable(BAD)
        return reply["result"]

    def _ensure_session(self):
        with self.lock:
            if self.retry > time.monotonic():
                raise Unavailable(LIMIT)
            if not self.version:
                start = self.send(
                    "initialize",
                    dict(
                        protocolVersion=PROTOCOL,
                        capabilities={},
                        clientInfo=dict(name="CyberInvestors", version=VERSION),
                    ),
                    _state=(None, None),
                )
                if start.get("protocolVersion") not in {PROTOCOL, "2025-06-18", "2025-11-25"}:
                    raise Unavailable(BAD)
                self.version = start["protocolVersion"]
                try:
                    self.send("notifications/initialized", _state=(self.version, self.session))
                except Exception:
                    self.version = self.session = None
                    raise
            return self.version, self.session

    def call(self, name, **arguments):
        if name not in ALLOWED[self.url]:
            raise ValueError("Unsupported market operation")
        for attempt in range(2):
            state = self._ensure_session()
            with self.lock:
                if self.retry > time.monotonic():
                    raise Unavailable(LIMIT)
            try:
                out = self.send("tools/call", dict(name=name, arguments=arguments), _state=state)
                break
            except Unavailable as exc:
                if attempt == 0 and getattr(exc, "session_expired", False):
                    continue
                raise
        if out.get("isError"):
            raise Unavailable("NSE has no matching data. Check the symbol or retry later.")
        doc = out.get("structuredContent")
        if not isinstance(doc, dict):
            try:
                doc = json.loads(out["content"][0]["text"])
            except (ValueError, KeyError, IndexError, TypeError, RecursionError):
                raise Unavailable(BAD) from None
        if not isinstance(doc, dict) or doc.get("error"):
            raise Unavailable("NSE could not find that instrument.")
        return doc


def identity(key):
    if isinstance(key, str) and key in NAMES:
        return NAMES[key]
    if isinstance(key, str) and key.startswith("NSE|") and SYMBOL.fullmatch(key[4:]):
        return key[4:]
    raise Unavailable("Choose an NSE equity, Nifty 50 or Bank Nifty.")


def stamp(text, now):
    # NSE stocks use ISO dates, indices use English month names. Neither uses the PC locale.
    try:
        value = str(text).strip()
        if value[2:3] == "-" and value[6:7] == "-":
            m = MONTHS.index(value[3:6].upper()) + 1
            value = f"{value[7:11]}-{m:02d}-{value[:2]}" + value[11:]
        if len(value) < 16 or value[10] not in " T":
            raise ValueError
        t = datetime.fromisoformat(value)
        t = t.astimezone(IST) if t.tzinfo else t.replace(tzinfo=IST)
        if t > now + timedelta(seconds=5) or t.year < 2000:
            raise ValueError
        return t
    except (ValueError, OverflowError):
        raise Unavailable("Unverified exchange time. Check your PC clock.") from None


def session(now):
    return is_trading_day(now.date()) and in_session(now)


def timing(at, now):
    if at.date() != now.date():
        return "Previous session"
    if not session(now):
        return "Session ended" if now.time() >= wall(15, 30) else "Outside session"
    return "Delayed" if (now - at).total_seconds() <= 300 else "Stale"


def valid_price(value):
    return number(value) if type(value) in (int, float) and value > 0 else None


def quote(key, doc, now):
    index = key in INDEX
    item = doc["index" if index else "stock"]
    if index:
        if item["indexName"].upper() != identity(key):
            raise Unavailable(BAD)
        at = stamp(item.get("timeVal") or doc.get("nseTimestamp"), now)
        price = number(item["last"])
        previous = valid_price(item.get("previousClose"))
        fields = ["open", "high", "low", "yearHigh", "yearLow"]
    else:
        if item["symbol"] != identity(key) or item.get("series") != "EQ":
            raise Unavailable("No matching NSE EQ quote.")
        at = stamp(item["latestTimestamp"], now)
        price = number(item["lastTradedPrice"])
        previous = valid_price(item.get("preClosePrice"))
        fields = ["openPrice", "highPrice", "lowPrice", "fiftyTwoWeekHigh", "fiftyTwoWeekLow"]
    op, hi, lo, yrhi, yrlo = [valid_price(item.get(f)) for f in fields]
    if hi and lo and hi < lo:
        raise Unavailable(BAD)
    return dict(
        key=key,
        symbol=INDEX.get(key, identity(key)),
        asof=at.isoformat(),
        last=price,
        prev=previous,
        opening=op,
        high=hi,
        low=lo,
        yearHigh=yrhi,
        yearLow=yrlo,
        volume=valid_price(item.get("volume")),
        received=now.isoformat(),
    )


def candles(key, doc, now):
    index = key in INDEX
    name = identity(key)
    if doc["index" if index else "symbol"].upper() != name or not isinstance(doc["data"], list):
        raise Unavailable(BAD)
    result = {}
    for row in doc["data"]:
        if row["indexName" if index else "symbol"].upper() != name:
            raise Unavailable(BAD)
        if not index and row.get("series") != "EQ":
            continue
        d = date.fromisoformat(row["date"])
        if d > now.date():
            raise Unavailable(BAD)
        if d == now.date() and now.time() < wall(15, 35):
            continue
        o, h, lo, c = [number(row[f]) for f in ("open", "high", "low", "close")]
        if not lo <= min(o, c) <= max(o, c) <= h:
            raise Unavailable(BAD)
        bar = [d.isoformat(), c, o, h, lo]
        if result.setdefault(d, bar) != bar:
            raise Unavailable(BAD)
    if not result:
        raise Unavailable("No completed daily candles available.")
    return [result[d] for d in sorted(result)[-100:]]


class PublicNSE:
    """Short-lived display cache. No raw market data is written to disk."""

    demo = False
    label = "NSE Direct"

    def __init__(self, clock=clock_ist):
        self.clock = clock
        self.cm = Endpoint(MARKET)
        self.hist = Endpoint(HISTORY)
        self.lock = Lock()
        self.tracks = OrderedDict()
        self.cache = OrderedDict()
        self.active = {}
        self.stopped = False
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="nse-display")

    def close(self):
        with self.lock:
            self.stopped = True
            self.cache.clear()
            self.tracks.clear()
        self.cm.close()
        self.hist.close()
        self.pool.shutdown(wait=False, cancel_futures=True)

    identity = staticmethod(identity)

    def market(self):
        return "DELAYED_QUOTES" if session(self.clock()) else "OUTSIDE_REGULAR_HOURS"

    def read(self, kind, key, seconds, fn):
        ref = (kind, key)
        with self.lock:
            if self.stopped:
                raise Unavailable("NSE Direct disconnected.")
            value = self.cache.get(ref)
            if value and time.monotonic() < value[0]:
                if value[2]:
                    raise Unavailable(value[2])
                return value[1]
            owner = ref not in self.active
            job = self.active.setdefault(ref, Future())
        if owner:
            try:
                data = fn()
                result = (time.monotonic() + seconds, data, None)
            except (
                Unavailable,
                KeyError,
                IndexError,
                TypeError,
                ValueError,
                OverflowError,
                AttributeError,
                OSError,
            ) as e:
                result = (
                    time.monotonic() + 20,
                    None,
                    str(e) if isinstance(e, Unavailable) else BAD,
                )
            except Exception:
                result = (time.monotonic() + 20, None, OFFLINE)
            with self.lock:
                if not self.stopped:
                    self.cache[ref] = result
                    self.cache.move_to_end(ref)
                    while len(self.cache) > 48:
                        self.cache.popitem(last=False)
                self.active.pop(ref, None)
            job.set_result(result)
        _, data, error = job.result(timeout=38)
        if error:
            raise Unavailable(error)
        if self.stopped:
            raise Unavailable("NSE Direct disconnected.")
        return data

    def track(self, key):
        # Caller holds the connector lock. Never share samples across instruments.
        if self.stopped:
            raise Unavailable("NSE Direct disconnected.")
        item = self.tracks.setdefault(key, Track())
        self.tracks.move_to_end(key)
        while len(self.tracks) > 24:
            self.tracks.popitem(last=False)
        return item

    def latest(self, key):
        symbol = identity(key)

        def fetch():
            if key in INDEX:
                response = self.cm.call("cm_get_index_quote", indexName=symbol)
            else:
                response = self.cm.call("cm_get_stock_quote", symbol=symbol)
            return quote(key, response, self.clock())

        value = self.read("quote", key, 45, fetch)
        at = datetime.fromisoformat(value["asof"])
        now = self.clock()
        with self.lock:
            self.track(key).observe(at, value["last"], now)
        return value | dict(status=timing(at, now))

    def history(self, key):
        symbol = identity(key)

        def fetch():
            opts = dict(months=3, endDate="today")
            if key in INDEX:
                response = self.hist.call("get_index_history", indexName=symbol, **opts)
            else:
                response = self.hist.call("get_stock_history", symbol=symbol, **opts)
            return candles(key, response, self.clock())

        return self.read("history", key, 900, fetch)

    def describe(self, key):
        identity(key)
        tasks = [self.pool.submit(fn, key) for fn in (self.latest, self.history)]
        wait(tasks, timeout=36)
        values = [None, []]
        notes = []
        for i, task in enumerate(tasks):
            try:
                values[i] = task.result(timeout=0)
            except Unavailable as exc:
                notes.append(str(exc))
            except (TimeoutError, RuntimeError):
                notes.append(OFFLINE)
        now = self.clock()
        if values[0]:
            values[0]["status"] = timing(datetime.fromisoformat(values[0]["asof"]), now)
        skew = self.cm.clock_skew if self.cm.clock_skew is not None else self.hist.clock_skew
        holiday = holiday_reason(now.date())
        if skew is not None and abs(skew) > 5:
            notes.append(
                f"PC clock differs from NSE server time by {skew:+.1f} s. Sync Windows time."
            )
        with self.lock:
            outlook = self.track(key).view(values[0], values[1], now)
        return dict(
            key=key,
            provider=self.label,
            outlook=outlook,
            public=True,
            demo=False,
            checked=now.isoformat(),
            quote=values[0],
            daily=values[1],
            minutes=[],
            rows=[],
            notes=list(dict.fromkeys(notes)),
            clock_skew=skew,
            holiday=holiday,
            ttl=0,
        )

    def watchlist(self, keys):
        jobs = {k: self.pool.submit(self.latest, k) for k in keys}
        wait(jobs.values(), timeout=34)
        rows = []
        for key, task in jobs.items():
            item = dict(key=key, symbol=INDEX.get(key, identity(key)), trend=[])
            try:
                item.update(task.result(timeout=0))
            except (Unavailable, TimeoutError, RuntimeError):
                item["status"] = "Unavailable"
            with self.lock:
                bars = self.cache.get(("history", key))
                if bars and bars[1] and time.monotonic() < bars[0]:
                    item["trend"] = [b[1] for b in bars[1]]
            rows.append(item)
        return dict(items=rows)

    def search(self, q):
        query = " ".join(q.upper().split()).removeprefix("NSE:").removesuffix("-EQ")
        if not query:
            return []
        if not all(c.isascii() and (c.isalnum() or c in "&._- ") for c in query):
            raise Unavailable("Enter an NSE symbol such as SBIN.")
        alias = query.replace(" ", "")
        found = {
            k: dict(symbol=v, key=k, name="NSE index")
            for k, v in INDEX.items()
            if alias in v.replace(" ", "")
            or alias in NAMES[k].replace(" ", "")
            or ALIASES.get(alias) == k
        }
        if alias in ALIASES:
            return list(found.values())
        exact = SYMBOL.fullmatch(query)
        if exact:
            found["NSE|" + query] = dict(
                key="NSE|" + query, symbol=query, name="Look up exact EQ symbol"
            )

        def fetch():
            result = self.hist.call("search_symbols", query=query)
            return result.get("results", [])

        try:
            for row in self.read("search", query, 900, fetch)[:30]:
                s = str(row.get("symbol", ""))
                if SYMBOL.fullmatch(s):
                    found["NSE|" + s] = dict(key="NSE|" + s, symbol=s, name="NSE equity")
        except (Unavailable, AttributeError, TypeError):
            if not found:
                raise Unavailable("NSE search unavailable. Enter the exact stock symbol.") from None
        return sorted(
            found.values(),
            key=lambda v: (
                v["name"] == "Look up exact EQ symbol",
                v["symbol"] != query,
            ),
        )[:30]

    directory = search

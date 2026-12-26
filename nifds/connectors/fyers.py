"""Personal FYERS Standard data access. No trading endpoints or stored credentials."""

import csv
import io
import json
import re
import secrets
import time
from collections import OrderedDict, deque
from datetime import datetime, timedelta
from datetime import time as wall
from hashlib import sha256
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from nifds.connectors.holidays import is_trading_day
from nifds.connectors.nse import clock_ist
from nifds.connectors.nse_cm import SYMBOL
from nifds.connectors.outlook import DAY, INDEX
from nifds.connectors.private import IST, MB, Unavailable, number
from nifds.http_utils import describe_network_error, parse_server_skew
from nifds.version import USER_AGENT

SDK_HASH = "d90da22625c7c42334462d4d9c921c35d1667c8ce051be786a1ddd5169c8d135"
API = "https://api-t1.fyers.in"
MASTER = "https://public.fyers.in/sym_details/NSE_CM.csv"
RETURN = "https://trade.fyers.in/api-login/redirect-uri/index.html"
LOGIN = API + "/api/v3/generate-authcode"
VALIDATE = API + "/api/v3/validate-authcode"
HISTORY = API + "/data/history"
QUOTES = API + "/data/quotes"
SYMBOLS = dict(zip(INDEX, ("NSE:NIFTY50-INDEX", "NSE:NIFTYBANK-INDEX"), strict=True))
AUTH_ERROR = "FYERS session rejected or expired. Sign in again under Connections."
THROTTLE = "FYERS data limit reached. Requests paused. Wait before reconnecting."
BAD = "Invalid FYERS response. Check the data source."
MINUTE = timedelta(minutes=1)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def request(url, params=None, auth=None, *, on_headers=None):
    """Only the explicitly selected data endpoints receive an Authorization header."""
    if url not in (VALIDATE, MASTER, QUOTES, HISTORY) or bool(auth) != (url in (QUOTES, HISTORY)):
        raise ValueError("Unsupported data request.")
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    body = None
    if auth:
        headers["Authorization"] = auth
        url += "?" + urlencode(params)
    elif url == VALIDATE:
        body = json.dumps(params).encode()
        headers["Content-Type"] = "application/json"
    else:
        headers["Accept"] = "text/csv,*/*"
    try:
        req = Request(url, data=body, headers=headers)  # noqa: S310 - fixed HTTPS allowlist above
        with build_opener(NoRedirect).open(req, timeout=10) as response:
            if on_headers is not None:
                on_headers(response.headers)
            raw = response.read(8 * MB + 1)
            if len(raw) > 8 * MB:
                raise Unavailable(BAD)
    except HTTPError as e:
        with e:
            if e.code == 429:
                raise Unavailable(THROTTLE) from None
            if e.code in (401, 403) and auth:
                raise Unavailable(AUTH_ERROR) from None
            raise Unavailable(
                f"FYERS request refused (HTTP {e.code}). Check app permissions and connectivity."
            ) from None
    except (OSError, ValueError) as e:
        raise Unavailable(describe_network_error(e, "FYERS")) from None
    if url == MASTER:
        return raw
    try:
        doc = json.loads(raw)
        if not isinstance(doc, dict):
            raise ValueError
    except (ValueError, UnicodeError):
        raise Unavailable(BAD) from None
    if doc.get("s") == "no_data" and url.startswith(HISTORY + "?"):
        return {"candles": []}
    if str(doc.get("code")) in ("-429", "429"):
        raise Unavailable(THROTTLE)
    if str(doc.get("code")) in ("-8", "-15", "-16", "-17"):
        raise Unavailable(AUTH_ERROR)
    if doc.get("s") != "ok":
        raise Unavailable("FYERS did not accept this request. Check permission, login and symbol.")
    return doc


def app_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9]{4,48}-[0-9]{3}", value):
        raise ValueError("Enter your full FYERS app ID including its numeric suffix.")
    return value


class SignIn:
    def __init__(self, client):
        self.client = app_id(client)
        self.state = secrets.token_hex(24)
        self.deadline = time.monotonic() + 600

    def link(self):
        return (
            LOGIN
            + "?"
            + urlencode(
                dict(
                    client_id=self.client,
                    redirect_uri=RETURN,
                    response_type="code",
                    state=self.state,
                )
            )
        )

    def exchange(self, secret, redirect):
        if time.monotonic() >= self.deadline:
            raise ValueError("Sign-in expired. Start again.")
        url = urlsplit(redirect)
        if url._replace(query="", fragment="").geturl() != RETURN:
            raise ValueError("Paste the complete FYERS return URL from this sign-in.")
        args = parse_qs(url.query, max_num_fields=20)
        if args.get("state") != [self.state] or len(args.get("auth_code", [])) != 1:
            raise ValueError(
                "Sign-in does not match. Start again and use the newest FYERS return URL."
            )
        if not 4 <= len(secret) <= 256:
            raise ValueError("Check the FYERS app secret.")
        self.deadline = 0
        digest = sha256((self.client + ":" + secret).encode()).hexdigest()
        doc = request(
            VALIDATE,
            dict(grant_type="authorization_code", appIdHash=digest, code=args["auth_code"][0]),
        )
        return doc.get("access_token", "")


def ticker(key):
    if key in SYMBOLS:
        return SYMBOLS[key]
    if isinstance(key, str) and key.startswith("NSE|") and SYMBOL.fullmatch(key[4:]):
        return "NSE:" + key[4:] + "-EQ"
    raise Unavailable("Choose an NSE equity, Nifty 50 or Bank Nifty.")


def catalog(raw):
    listings = {}
    indices = set()
    for row in csv.reader(io.StringIO(raw.decode("utf-8-sig"))):
        if len(row) < 10:
            continue
        symbol = row[9].strip()
        if symbol in SYMBOLS.values():
            indices.add(symbol)
        if symbol.startswith("NSE:") and symbol.endswith("-EQ") and SYMBOL.fullmatch(symbol[4:-3]):
            name = symbol[4:-3]
            listings[name] = row[1].strip()[:100]
    if len(indices) != 2 or not listings:
        raise Unavailable("FYERS directory incomplete.")
    return listings


def bars_ohlcv(doc, first, last, daily, now):
    result = {}
    rows = doc.get("candles")
    if not isinstance(rows, list) or len(rows) > 41000:
        raise Unavailable(BAD)
    for row in rows:
        if not isinstance(row, list) or len(row) < 6 or type(row[0]) is not int:
            raise Unavailable(BAD)
        epoch, o, h, low, c, vol = row[:6]
        if not 0 < epoch < 4102444800:
            raise Unavailable(BAD)
        stamp = datetime.fromtimestamp(epoch, IST)
        if not first <= stamp.date() <= last or stamp.second:
            raise Unavailable(BAD)
        if daily:
            at = stamp.date()
            if at > now.date() or (at == now.date() and now.time() < wall(15, 35)):
                continue
        else:
            at = stamp + MINUTE
            if not wall(9, 15) <= stamp.time() < wall(15, 30) or at > now:
                continue
        if (
            not number(low) <= min(number(o), number(c)) <= max(o, c) <= number(h)
            or type(vol) not in (int, float)
            or not 0 <= vol < 10**16
        ):
            raise Unavailable(BAD)
        entry = tuple(row[1:6])
        if result.setdefault(at, entry) != entry:
            raise Unavailable("Conflicting FYERS candles.")
    return [(k, *result[k]) for k in sorted(result)]


def bars(doc, first, last, daily, now):
    return [(k, c) for k, _o, _h, _lo, c, _v in bars_ohlcv(doc, first, last, daily, now)]


def regular(now):
    return is_trading_day(now.date()) and wall(9, 15) <= now.time() < wall(15, 30)


class Fyers:
    demo = False
    nse = True
    label = "FYERS Standard"

    def __init__(self, client, token, clock=clock_ist):
        client = app_id(client)
        token = token.removeprefix(client + ":")
        if not re.fullmatch(r"[A-Za-z0-9_.~+/=-]{16,8192}", token):
            raise Unavailable(AUTH_ERROR)
        self.auth = client + ":" + token
        self.clock = clock
        self.stopped = False
        self.issue = ""
        self.clock_skew = None
        self.lock = Lock()
        self._list_lock = Lock()
        self.calls = deque()
        self.next_call = 0.0
        self.listing = None
        self._listing_retry = 0.0
        self.minute = OrderedDict()
        self.daily_ohlc = OrderedDict()
        self.minute_ohlc = OrderedDict()
        self.latest = None
        self.snapshots = {}

    def _capture_headers(self, headers):
        skew = parse_server_skew(headers)
        if skew is not None:
            with self.lock:
                self.clock_skew = skew

    def read(self, url, **query):
        # Pace callers without holding self.lock during sleep or blocking HTTP I/O.
        while True:
            with self.lock:
                if self.stopped:
                    raise Unavailable(self.issue or AUTH_ERROR)
                now_mono = time.monotonic()
                wait_for = self.next_call - now_mono
                if wait_for <= 0:
                    while self.calls and now_mono - self.calls[0] >= 86400:
                        self.calls.popleft()
                    if len(self.calls) >= 4400 or (
                        len(self.calls) >= 38 and now_mono - self.calls[-38] < 60
                    ):
                        raise Unavailable(
                            "Local FYERS request budget reached. Wait before refreshing."
                        )
                    self.calls.append(now_mono)
                    self.next_call = now_mono + 0.45
                    auth = self.auth
                    break
            time.sleep(wait_for)
        try:
            try:
                return request(url, query, auth, on_headers=self._capture_headers)
            except TypeError:
                # Compatible with test stubs accepting (url, query, auth) only.
                return request(url, query, auth)
        except Unavailable as e:
            if str(e) in (AUTH_ERROR, THROTTLE):
                with self.lock:
                    self.issue = str(e)
                self.close()
            raise

    def check(self, keys=()):
        requested = {ticker(key): key for key in [*INDEX, *keys]}
        data = self.read(QUOTES, symbols=",".join(requested))
        snapshots = {}
        received = self.clock().isoformat()
        for item in data.get("d", []):
            if isinstance(item, dict) and item.get("s") == "ok" and item.get("n") in requested:
                v = item["v"]
                key = requested[item["n"]]
                price = number(v["lp"])
                prev = v.get("prev_close_price")
                snapshots[key] = dict(
                    last=price,
                    asof=received,
                    snapshot=True,
                    prev=prev if type(prev) in (float, int) and 0 < prev < 1e10 else None,
                )
        if not set(snapshots).intersection(INDEX):
            raise Unavailable("No valid FYERS index quotes. Check market data access.")
        with self.lock:
            if not self.stopped:
                self.snapshots = snapshots

    def close(self):
        with self.lock:
            self.stopped = True
            self.auth = ""
            self.minute.clear()
            self.daily_ohlc.clear()
            self.minute_ohlc.clear()
            self.snapshots.clear()

    def identity(self, key):
        ticker(key)
        return key

    def search(self, q):
        q = q.strip().upper().removeprefix("NSE:").removesuffix("-EQ")
        with self._list_lock:
            if self.listing is None or (not self.listing and time.monotonic() >= self._listing_retry):
                try:
                    self.listing = catalog(request(MASTER))
                    self._listing_retry = 0.0
                except (Unavailable, ValueError, csv.Error):
                    self.listing = {}
                    self._listing_retry = time.monotonic() + 60
            equities = self.listing
        matches = [
            dict(key=k, symbol=v, name="NSE index")
            for k, v in INDEX.items()
            if q.replace(" ", "") in v.replace(" ", "") or q in SYMBOLS[k]
        ]
        if not equities and SYMBOL.fullmatch(q):
            equities = {q: "Exact symbol · directory unavailable"}
        for s in sorted(equities, key=lambda s: (s != q, not s.startswith(q), s)):
            if q in s or q in equities[s].upper():
                matches.append(dict(key="NSE|" + s, symbol=s, name=equities[s]))
            if len(matches) >= 30:
                break
        return matches

    directory = search

    def market(self):
        now = self.clock()
        with self.lock:
            stopped = self.stopped
            latest = self.latest
        if stopped:
            return "ACCESS_STOPPED"
        if not regular(now):
            return "NORMAL_CLOSE"
        if latest and 0 <= (now - latest).total_seconds() < 75:
            return "NORMAL_OPEN"
        return "WAITING_FOR_FEED"

    recent_status = market

    def history(self, key, first, last, daily, now, *, ohlcv=False):
        params = dict(
            symbol=ticker(key),
            resolution="D" if daily else "1",
            date_format="1",
            range_from=first.isoformat(),
            range_to=last.isoformat(),
            cont_flag="1",
        )
        if not daily and first == last == now.date():
            cutoff = now.replace(second=0, microsecond=0) - MINUTE
            if cutoff.time() < wall(9, 15):
                return []
            start = now.replace(hour=9, minute=15, second=0, microsecond=0)
            params.update(
                date_format="0", range_from=int(start.timestamp()), range_to=int(cutoff.timestamp())
            )
        rows = bars_ohlcv(self.read(HISTORY, **params), first, last, daily, now)
        return rows if ohlcv else [(k, c) for k, _o, _h, _lo, c, _v in rows]

    @staticmethod
    def _remember(cache, key, value, limit=16):
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > limit:
            cache.popitem(last=False)

    def historical(self, key, end, daily):
        now = self.clock()
        if end > now.date():
            raise Unavailable(BAD)
        if not daily:
            rows = self.history(key, end - 27 * DAY, end, False, now, ohlcv=True)
            with self.lock:
                self._remember(self.minute_ohlc, (key, "hist"), rows[-375:], 12)
            return [(k, c) for k, _o, _h, _lo, c, _v in rows]
        first = end - 1819 * DAY
        prices = []
        while first <= end:
            last = min(end, first + 363 * DAY)
            prices.extend(self.history(key, first, last, True, now, ohlcv=True))
            first = last + DAY
        with self.lock:
            self._remember(self.daily_ohlc, key, prices[-250:], 12)
        return [(k, c) for k, _o, _h, _lo, c, _v in prices]

    def get_ohlc(self, key, daily):
        with self.lock:
            if daily:
                rows = self.daily_ohlc.get(key, [])
                return [[d.isoformat(), c, o, h, lo, v] for d, o, h, lo, c, v in rows]
            rows = self.minute_ohlc.get(key, [])
            return [[t.isoformat(), c, o, h, lo, v] for t, o, h, lo, c, v in rows]

    def refresh(self, key):
        now = self.clock()
        with self.lock:
            if not regular(now) or self.stopped:
                return
            slot = now.replace(second=0, microsecond=0)
            cached = self.minute.get(key)
            if (
                cached
                and slot == cached[0]
                and (cached[1] and cached[1][-1][0] == slot or (now - cached[2]).total_seconds() < 15)
            ):
                self.minute.move_to_end(key)
                return
        ohlc = self.history(key, now.date(), now.date(), False, now, ohlcv=True)
        rows = [(k, c) for k, _o, _h, _lo, c, _v in ohlc]
        with self.lock:
            if self.stopped:
                return
            self._remember(self.minute, key, (slot, rows, now), 16)
            self._remember(self.minute_ohlc, key, ohlc[-375:], 16)
            if rows:
                self.latest = max(self.latest or rows[-1][0], rows[-1][0])

    def current(self, key):
        now = self.clock()
        with self.lock:
            cached = self.minute.get(key)
            return list(cached[1]) if cached and cached[0].date() == now.date() else []

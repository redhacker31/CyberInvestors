"""Bounded read-only HTTPS adapters. No order, account or arbitrary URL capability."""

import hashlib
import json
import math
import random
import re
import ssl
import time
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from xml.etree import ElementTree as ET

from nifds.http_utils import describe_network_error, parse_server_skew
from nifds.version import USER_AGENT

LAST_CLOCK_SKEW = None

ET_URL = "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"
ARCHIVE = "https://www.kaggle.com/api/v1/datasets/download/rohanrao/nifty50-stock-market-data"
ARCHIVE_SHA = "d7b57b118e0c7702a46bbfce5446cdd5cc970d3615f42d29d968c90420e46df3"
UP = "https://api.upstox.com"
NSE_LIST = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
IST = timezone(timedelta(hours=5, minutes=30))
KEY = re.compile(r"NSE_EQ\|IN[A-Z0-9]{9}[0-9]")
MB = 1024 * 1024


def now():
    return datetime.now(UTC)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class Unavailable(ValueError):
    def __init__(self, message="", *, fenced=False):
        super().__init__(message)
        self.fenced = fenced or message in {
            "Access denied. Check provider access and token.",
            "Rate limited. Polling stopped.",
        }


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if (
            not req.has_header("Authorization")
            and urlsplit(req.full_url).netloc == "assets.upstox.com"
            and dest.scheme == "https"
            and dest.netloc in {"assets.upstox.com", "assets.upstox.com:443"}
        ):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        if (
            req.has_header("Authorization")
            or dest.scheme != "https"
            or dest.netloc.removesuffix(":443")
            not in {"www.kaggle.com", "kaggle.com", "api.kaggle.com", "storage.googleapis.com"}
            or urlsplit(req.full_url).netloc
            not in {"www.kaggle.com", "kaggle.com", "api.kaggle.com"}
        ):
            raise Unavailable("Provider redirect refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, token=None, limit=2 * MB):
    if not token and url not in (ET_URL, ARCHIVE, NSE_LIST):
        raise Unavailable("Invalid destination")
    if token and (urlsplit(url).netloc != "api.upstox.com" or not url.startswith(UP + "/")):
        raise Unavailable("Invalid destination")
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json" if token else "*/*",
    }
    if token:
        if not re.fullmatch(r"[A-Za-z0-9_.~+/=-]{8,8192}", token):
            raise Unavailable("Check your local token")
        headers["Authorization"] = "Bearer " + token
    opener = build_opener(HTTPSHandler(context=ssl.create_default_context()), Redirect())
    realtime = token and ("/market-quote/" in url or "/market/status/" in url)
    last_error = None
    for attempt in range(1 if realtime else 3):
        try:
            with opener.open(
                Request(url, headers=headers),  # noqa: S310
                timeout=45 if url == ARCHIVE else 5 if realtime else 8,
            ) as response:
                skew = parse_server_skew(response.headers)
                if skew is not None:
                    global LAST_CLOCK_SKEW
                    LAST_CLOCK_SKEW = skew
                raw = response.read(limit + 1)
                stamp = now()
                if len(raw) > limit or not raw:
                    raise Unavailable("Unexpected response size")
                return raw, stamp
        except HTTPError as error:
            error.close()
            if error.code in (401, 403):
                raise Unavailable(
                    "Access denied. Check provider access and token.", fenced=True
                ) from None
            if error.code == 429:
                raise Unavailable("Rate limited. Polling stopped.", fenced=True) from None
            if error.code not in (500, 502, 503, 504):
                raise Unavailable("Provider rejected request") from None
            last_error = error
        except (URLError, OSError) as error:
            last_error = error
        if not realtime and attempt < 2:
            time.sleep(2**attempt + random.random())  # noqa: S311
    if last_error and not isinstance(last_error, HTTPError):
        raise Unavailable(describe_network_error(last_error, "Feed"))
    raise Unavailable("Feed unavailable. Check your connection.")


def link(value, hosts):
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 2048
        or re.search(r"[\s\\\x00-\x1f]", value)
    ):
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme == "https" and parts.netloc in hosts:
        return value
    return None


def rss(raw, received):
    # For a private RSS reader only. No article bodies, local storage or model training.
    if len(raw) > 2 * MB or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise Unavailable("Unsupported RSS declaration")
    root = ET.fromstring(raw.decode("utf-8-sig"))  # noqa: S314
    items = {}
    for item in root.findall("channel/item"):
        href = link((item.findtext("link") or "").strip(), {"economictimes.indiatimes.com"})
        heading = (item.findtext("title") or "").strip()
        try:
            at = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError, OverflowError):
            continue
        if not href or not 0 < len(heading) <= 600 or at.tzinfo is None or at > received:
            continue
        items[href] = dict(title=heading, link=href, published=at.astimezone(UTC).isoformat())
    if not items:
        raise Unavailable("No valid dated RSS items")
    return sorted(items.values(), key=lambda r: r["published"], reverse=True)[:150]


def check_key(key):
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise Unavailable("Use an NSE equity instrument key")
    return key


def number(n):
    if type(n) not in (float, int) or not math.isfinite(n) or not 0 < n < 10**10:
        raise Unavailable("Invalid price")
    return n


def timestamp(t):
    if str(t).isdigit() and len(str(t)) == 13:
        return datetime.fromtimestamp(int(t) / 1000, UTC)
    at = datetime.fromisoformat(t)
    if at.tzinfo is None:
        raise Unavailable("Timezone missing")
    return at.astimezone(UTC)


def unpack(raw):
    doc = json.loads(raw)
    if doc["status"] != "success" or type(doc["data"]) is not dict:
        raise Unavailable("Unsuccessful provider response")
    return doc


def depth(side):
    for level in side:
        qty = level["quantity"]
        if type(qty) is not int or qty < 0:
            raise Unavailable("Invalid depth")
        if qty:
            return [number(level["price"]), qty]
    return None


def quotes(doc, keys, received, skew_ms=250):
    out = {}
    seen = set()
    for row in doc["data"].values():
        key = check_key(row["instrument_token"])
        if key not in keys or key in seen:
            raise Unavailable("Unexpected quote identity")
        seen.add(key)
        try:
            out[key] = quote_row(row, key, received, skew_ms)
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
    if not out:
        raise Unavailable("No usable quotes")
    return list(out.values())


def quote_row(row, key, received, skew_ms):
    stamp = timestamp(row["timestamp"])
    trade = timestamp(row["last_trade_time"])
    bid, ask = depth(row["depth"]["buy"]), depth(row["depth"]["sell"])
    if max(stamp, trade) > received + timedelta(milliseconds=max(0, min(skew_ms, 1000))) or (
        bid and ask and bid[0] > ask[0]
    ):
        raise Unavailable("Crossed or future quote")
    return dict(
        key=key,
        symbol=str(row["symbol"])[:50],
        last=number(row["last_price"]),
        at=stamp.isoformat(),
        trade=trade.isoformat(),
        bid=bid,
        ask=ask,
    )


def candle_rows(raw, received):
    result = {}
    excluded = 0
    for entry in unpack(raw)["data"]["candles"]:
        stamp, o, h, lo, c, vol, *_ = entry
        start = timestamp(stamp)
        if start.second or start.microsecond:
            raise Unavailable("Unaligned minute")
        if (
            not 225 <= start.hour * 60 + start.minute < 600
            or start + timedelta(minutes=1) > received
        ):
            excluded += 1
            continue
        if (
            type(vol) is not int
            or vol < 0
            or not number(lo) <= min(number(o), number(c)) <= max(o, c) <= number(h)
        ):
            raise Unavailable("Invalid candle")
        key = (start + timedelta(minutes=1)).isoformat()
        value = [key, o, h, lo, c, vol]
        if result.setdefault(key, value) != value:
            raise Unavailable("Conflicting candle revisions")
    return [result[k] for k in sorted(result)], excluded


def company_news(doc, keys, received):
    items = []
    for key, articles in doc["data"].items():
        if key not in keys:
            raise Unavailable("Unexpected news identity")
        for row in articles:
            stamp = timestamp(row["published_time"])
            href = link(row["article_link"], {"upstox.com", "www.upstox.com"})
            title = row["heading"]
            if href and stamp <= received and isinstance(title, str) and 0 < len(title) <= 600:
                items.append(dict(key=key, published=stamp.isoformat(), title=title, link=href))
    return items


class Upstox:
    def __init__(self, token, keys):
        self.keys = list(dict.fromkeys(check_key(k) for k in keys))
        if not 1 <= len(self.keys) <= 20 or not token:
            raise Unavailable("Provide local credentials and 1 to 20 unique NSE equity keys")
        if not re.fullmatch(r"[A-Za-z0-9_.~+/=-]{8,8192}", token):
            raise Unavailable("Check your local Analytics Token")
        self.token = token

    def get(self, path):
        return fetch(UP + path, self.token)

    def quotes(self):
        raw, at = self.get(
            "/v2/market-quote/quotes?" + urlencode(dict(instrument_key=",".join(self.keys)))
        )
        return quotes(unpack(raw), self.keys, at), at, digest(raw)

    def news(self):
        self.truncated = False
        titles = {}
        for page in range(1, 6):
            raw, at = self.get(
                "/v2/news?"
                + urlencode(
                    dict(
                        category="instrument_keys",
                        instrument_keys=",".join(self.keys),
                        page_number=page,
                        page_size=100,
                    )
                )
            )
            doc = unpack(raw)
            for row in company_news(doc, self.keys, at):
                titles.setdefault((row["key"], row["link"]), row | dict(received=at.isoformat()))
            info = doc["metadata"]["page"]
            if (
                info.get("page_number", page) != page
                or type(info["total_pages"]) is not int
                or info["total_pages"] < 0
            ):
                raise Unavailable("Invalid news pagination")
            if info["total_pages"] <= page:
                return sorted(titles.values(), key=lambda r: r["published"], reverse=True), at
        self.truncated = True
        return sorted(titles.values(), key=lambda r: r["published"], reverse=True), at

    def history(self, key, begin=None, end=None):
        if key not in self.keys:
            raise Unavailable("Unknown key")
        part = quote(key, safe="") + "/minutes/1"
        if (begin is None) != (end is None):
            raise Unavailable("Both history dates are required")
        if begin is not None:
            if end >= now().astimezone(IST).date() or not 0 <= (end - begin).days <= 27:
                raise Unavailable("Use 1 to 28 completed calendar days")
            path = f"{part}/{end.isoformat()}/{begin.isoformat()}"
        else:
            path = "intraday/" + part
        raw, at = self.get("/v3/historical-candle/" + path)
        rows, excluded = candle_rows(raw, at)
        if any(
            not (
                begin <= timestamp(r[0]).astimezone(IST).date() <= end
                if begin
                else timestamp(r[0]).astimezone(IST).date() == at.astimezone(IST).date()
            )
            for r in rows
        ):
            raise Unavailable("Out-of-window bar")
        return rows, excluded, at, digest(raw)

    def session(self):
        raw, at = self.get("/v2/market/status/NSE")
        data = unpack(raw)["data"]
        if data["exchange"] != "NSE" or timestamp(data["last_updated"]) > at:
            raise Unavailable("Exchange confirmation missing")
        return str(data["status"])[:32], at

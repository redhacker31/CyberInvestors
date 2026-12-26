"""Bounded Upstox V3 LTPC stream. The one-use URI never goes to the page or logs."""

import json
import math
import re
import secrets
import time
from collections import OrderedDict
from contextlib import closing
from datetime import datetime
from functools import lru_cache
from threading import Event, Lock, Thread
from urllib.parse import parse_qs, urlsplit

from nifds.connectors.outlook import INDEX, identity
from nifds.connectors.private import IST, Unavailable, unpack

AUTH = "/v3/feed/market-data-feed/authorize"
LIMIT = 256 * 1024


def authorized_url(raw):
    url = unpack(raw)["data"]["authorized_redirect_uri"]
    if (
        not isinstance(url, str)
        or len(url) > 4096
        or not url.isascii()
        or re.search(r"[\s\\\x00-\x1f]", url)
    ):
        raise Unavailable("Invalid stream address.")
    parts = urlsplit(url)
    if (
        parts.scheme != "wss"
        or not re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+upstox\.com(?::443)?", parts.netloc)
        or parts.fragment
        or not parts.path.endswith("/feeds")
        or not parse_qs(parts.query).get("code")
    ):
        raise Unavailable("Unrecognized stream destination.")
    return url


@lru_cache(maxsize=1)
def message_type():
    """Decode the documented subset of MarketDataFeed.proto. Unknown extensions are ignored."""
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

    file = descriptor_pb2.FileDescriptorProto(name="ltpc.proto", package="outlook", syntax="proto3")
    field = descriptor_pb2.FieldDescriptorProto

    def message(name, *fields):
        m = file.message_type.add(name=name)
        for number, label, kind in fields:
            f = m.field.add(number=number, name=label)
            f.label = (
                field.LABEL_REPEATED if label in ("feeds", "segments") else field.LABEL_OPTIONAL
            )
            if isinstance(kind, str):
                f.type = field.TYPE_MESSAGE
                f.type_name = ".outlook." + kind
            else:
                f.type = kind

    message(
        "Price",
        (1, "ltp", field.TYPE_DOUBLE),
        (2, "ltt", field.TYPE_INT64),
        (4, "cp", field.TYPE_DOUBLE),
    )
    message("Feed", (1, "price", "Price"))
    message("Entry", (1, "key", field.TYPE_STRING), (2, "value", "Feed"))
    message("Segment", (1, "key", field.TYPE_STRING), (2, "value", field.TYPE_INT32))
    message("Market", (1, "segments", "Segment"))
    message(
        "Response",
        (1, "kind", field.TYPE_INT32),
        (2, "feeds", "Entry"),
        (3, "now", field.TYPE_INT64),
        (4, "market", "Market"),
    )
    pool = descriptor_pool.DescriptorPool()
    pool.Add(file)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName("outlook.Response"))


def decode(raw, keys, at):
    if type(raw) is not bytes or not raw or len(raw) > LIMIT:
        raise ValueError("Unexpected stream frame")
    msg = message_type().FromString(raw)
    if msg.kind == 2:
        return {}, next((s.value == 2 for s in msg.market.segments if s.key == "NSE_EQ"), None)
    if msg.kind not in (0, 1) or not -2 <= at - msg.now / 1000 <= 10:
        return {}, None
    result = {}
    for row in msg.feeds:
        if row.key not in keys or row.key in result:
            continue
        p = row.value.price
        if not math.isfinite(p.ltp) or not 0 < p.ltp < 1e10:
            continue
        # Index levels may have no last-trade timestamp. Label the feed time explicitly.
        stamp = p.ltt or (msg.now if row.key in INDEX else 0)
        if not -2 <= at - stamp / 1000 <= 10:
            continue
        result[row.key] = dict(
            price=p.ltp,
            time=stamp / 1000,
            stamp="trade" if p.ltt else "feed",
            change=round((p.ltp / p.cp - 1) * 100, 2)
            if math.isfinite(p.cp) and 0 < p.cp < 1e10
            else None,
        )
    return result, None


def dial(url):
    from websockets.sync.client import connect

    return connect(
        url,
        proxy=None,
        compression=None,
        open_timeout=8,
        close_timeout=2,
        ping_interval=12,
        ping_timeout=8,
        max_size=LIMIT,
        max_queue=8,
    )


def subscribe(socket, method, keys):
    if keys:
        socket.send(
            json.dumps(
                dict(
                    guid=secrets.token_hex(12),
                    method=method,
                    data=dict(mode="ltpc", instrumentKeys=sorted(keys)),
                )
            ).encode()
        )


class LiveQuotes:
    """One local process, one upstream stream. Only active tabs lease instruments."""

    def __init__(self, source, connector=dial):
        self.source = source
        self.connector = connector
        self.lock = Lock()
        self.done = Event()
        self.leases = OrderedDict()
        self.thread = None
        self.state = "idle"
        self.prices = {}
        self.closed = False
        self.retries = 0
        self.dropped_stale = 0

    def close(self):
        self.done.set()
        with self.lock:
            self.prices.clear()
            self.leases.clear()
        if self.thread:
            self.thread.join(timeout=3)

    def wanted(self):
        with self.lock:
            if self.source.stopped or self.done.is_set():
                return set()
            return {k for k, until in self.leases.items() if until > time.monotonic()}

    def view(self, keys, opened):
        if not isinstance(keys, list) or not 1 <= len(keys) <= 3:
            raise Unavailable("Select up to three instruments.")
        requested = {identity(k) for k in keys}
        with self.lock:
            if self.source.stopped or self.done.is_set():
                self.prices.clear()
                self.leases.clear()
                return dict(state="stopped", ticks={})
            if not opened:
                self.prices.clear()
                self.leases.clear()
                return dict(state="closed", ticks={})
            for k in requested:
                self.leases[k] = time.monotonic() + 8
                self.leases.move_to_end(k)
            while len(self.leases) > 8:
                self.leases.popitem(last=False)
            if not self.thread or not self.thread.is_alive():
                self.state = "connecting"
                self.thread = Thread(target=self.run, daemon=True)
                self.thread.start()
            at = self.source.clock().timestamp()
            ticks = {}
            for k in requested:
                p = self.prices.get(k)
                if p and -2 <= at - p["time"] <= 10:
                    ticks[k] = dict(
                        p,
                        at=datetime.fromtimestamp(p["time"], IST).isoformat(),
                        expires=max(0, p["time"] + 10 - at),
                    )
            state = "closed" if self.closed else ("streaming" if ticks else self.state)
            return dict(
                state=state,
                ticks=ticks if not self.closed else {},
                retries=self.retries,
                dropped_stale=self.dropped_stale,
            )

    def run(self):
        delay = 2
        while self.wanted():
            try:
                message_type()
                raw, _ = self.source._read(AUTH)
                url = authorized_url(raw)
                if not self.wanted():
                    break
                with closing(self.connector(url)) as socket:
                    previous = set()
                    since = time.monotonic()
                    with self.lock:
                        self.state = "waiting"
                        self.closed = False
                    while keys := self.wanted():
                        subscribe(socket, "unsub", previous - keys)
                        subscribe(socket, "sub", keys - previous)
                        previous = keys
                        try:
                            frame = socket.recv(timeout=1)
                        except TimeoutError:
                            if time.monotonic() - since >= 30:
                                raise
                            continue
                        ticks, opened = decode(frame, keys, self.source.clock().timestamp())
                        with self.lock:
                            if opened is not None:
                                was_closed = self.closed
                                self.closed = not opened
                                # Only drop cached quotes when transitioning to closed or while closed.
                                if self.closed or was_closed:
                                    self.prices.clear()
                            if self.closed or self.source.stopped:
                                continue
                            if not ticks and opened is None:
                                self.dropped_stale += 1
                            for key, tick in ticks.items():
                                if tick["time"] >= self.prices.get(key, {}).get("time", 0):
                                    self.prices[key] = tick
                        if ticks:
                            since = time.monotonic()
                            delay = 2
                        elif time.monotonic() - since >= 30:
                            raise TimeoutError
            except Exception:
                # Exceptions from the client can contain a single-use access URI. Never log it.
                with self.lock:
                    self.prices.clear()
                    self.retries += 1
                    self.state = "retrying"
                if self.source.stopped or self.done.wait(delay):
                    break
                delay = min(60, delay * 2)
        with self.lock:
            self.prices.clear()
            self.state = "idle"

"""Test NSE display, time handling, isolation and errors with invented values only."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from email.message import Message
from io import BytesIO
from threading import Event
from urllib.error import HTTPError

import pytest

from apps.terminal.engine import Workstation
from checks.nse_fixture import NOW, synthetic
from nifds.connectors import nse_public as pub
from nifds.connectors.private import Unavailable

NIFTY, BANK = pub.INDEX
STOCK = "NSE|MOCK"


@pytest.fixture
def source(monkeypatch):
    monkeypatch.setattr(pub.Endpoint, "call", synthetic)
    with closing(pub.PublicNSE(lambda: NOW)) as nse:
        yield nse


def test_display_time_and_cache(source):
    assert source.market() == "DELAYED_QUOTES"
    snapshot = source.describe(STOCK)
    assert snapshot["rows"] == snapshot["minutes"] == []
    assert snapshot["quote"]["status"] == "Delayed"
    assert snapshot["quote"]["last"] == 123
    source.clock = lambda: NOW + timedelta(minutes=4)
    assert source.latest(STOCK)["status"] == "Stale"
    assert source.latest(BANK)["status"] == "Previous session"
    assert "15:30:00+05:30" in source.latest(BANK)["asof"]
    source.clock = lambda: NOW + timedelta(hours=7)
    assert source.latest(STOCK)["status"] == "Session ended"
    assert source.market() == "OUTSIDE_REGULAR_HOURS"
    assert not pub.session(NOW + timedelta(days=3))
    assert not pub.session(NOW.replace(hour=15, minute=30))
    assert pub.session(NOW.replace(hour=9, minute=15))
    assert pub.stamp("2026-01-14T04:30:00Z", NOW) == NOW


@pytest.mark.parametrize("s", ["2026-01-14 10:03:00", "14-XXX-2026 08:00", None, "2026-01-14"])
def test_implausible_time(s):
    with pytest.raises(Unavailable):
        pub.stamp(s, NOW)


def test_names_and_search(source):
    for alias in ["banknifty", "nifty bank", "Bank Nifty"]:
        assert source.search(alias)[0]["key"] == BANK
    assert source.search("Nifty 50")[0]["key"] == NIFTY
    assert source.search("nse:m&m-eq")[0]["key"] == "NSE|M&M"
    for key in ["NSE|..", "NSE_EQ|MOCK", "NSE|a/b", "NSE_INDEX|Nifty", []]:
        with pytest.raises(Unavailable):
            pub.identity(key)
    with pytest.raises(Unavailable):
        source.search("https://example.invalid")
    assert source.watchlist([STOCK, BANK])["items"][0]["last"] == 123


def test_bad_data_never_published(source):
    doc = synthetic(None, "cm_get_stock_quote", symbol="MOCK")
    for bad in [
        dict(symbol="WRONG"),
        dict(series="BE"),
        dict(lastTradedPrice=float("nan")),
        dict(lowPrice=200),
    ]:
        with pytest.raises(Unavailable):
            pub.quote(STOCK, dict(stock=doc["stock"] | bad), NOW)
    with pytest.raises(Unavailable):
        pub.quote(BANK, synthetic(None, "cm_get_index_quote", indexName="NIFTY 50"), NOW)
    out = source.describe("NSE|MISSING")
    assert not out["quote"] and out["daily"] == [] and out["notes"] == ["Test service offline"]
    assert source.watchlist(["NSE|MISSING"])["items"][0]["status"] == "Unavailable"


def test_history(source):
    for key in (NIFTY, BANK, STOCK):
        bars = source.history(key)
        assert bars == sorted(bars)
        assert bars[-1] == ["2026-01-13", 125, 122, 131, 110]
    doc = synthetic(None, "get_stock_history", symbol="MOCK")
    one = doc["data"][0]

    def read(override):
        return pub.candles(STOCK, dict(symbol="MOCK", data=[one, one | override]), NOW)

    assert len(read({"date": "2026-01-14"})) == len(read({})) == 1
    for bad in [
        dict(symbol="OTHER"),
        dict(date="2026-01-15"),
        dict(close=124),
        dict(high=105),
        dict(open=-1),
    ]:
        with pytest.raises(Unavailable):
            read(bad)


def test_independent_failures_and_cache(source, monkeypatch):
    calls = []

    def offline(*args, **kwargs):
        calls.append(True)
        raise OSError("private details")

    monkeypatch.setattr(source.cm, "call", offline)
    for _ in range(2):
        data = source.describe(STOCK)
        assert data["daily"] and not data["quote"]
        assert data["notes"] == [pub.BAD]
    assert len(calls) == 1
    monkeypatch.setattr(source.hist, "call", offline)
    assert source.search("XX")[0]["key"] == "NSE|XX"
    source.close()
    with pytest.raises(Unavailable):
        source.latest(STOCK)
    assert not source.cache


def test_coalesced_quotes(source, monkeypatch):
    called = []
    ready, release = Event(), Event()

    def fetch(*args, **kwargs):
        called.append(True)
        ready.set()
        release.wait(3)
        return synthetic(None, *args, **kwargs)

    monkeypatch.setattr(source.cm, "call", fetch)
    with ThreadPoolExecutor(2) as pool:
        f = pool.submit(source.latest, STOCK)
        assert ready.wait(2)
        g = pool.submit(source.latest, STOCK)
        release.set()
        assert f.result() == g.result()
    assert len(called) == 1


def test_no_training_or_recording(tmp_path, source):
    with closing(
        Workstation(tmp_path, tmp_path / "feed", tmp_path / "paper", mode="direct")
    ) as engine:

        def run(op, **data):
            return engine.run(op, dict(generation=engine.generation, **data))

        assert run("setup")["feed"] == "NSE Direct"
        assert not run("connect", mode="direct", journal=True)["journal"]
        assert engine.board is None and not hasattr(engine.source, "journal")
        assert run("direct", key=NIFTY)["public"]
        assert run("quotes")["ticks"] == {}
        with pytest.raises(ValueError):
            run("forecast", key=NIFTY)
        run("watch", key=STOCK, add=True)
        assert len(run("prices")["items"]) == 3
        old = engine.source
        run("connect", mode="demo")
        assert old.stopped and not old.cache
        with pytest.raises(ValueError):
            run("direct", key=NIFTY)
        assert run("forecast", key=NIFTY)["rows"]
        assert run("connect", mode="direct")["watch"][-1]["key"] == STOCK
        assert not (tmp_path / "feed").exists()


class Response(BytesIO):
    def __init__(self, body):
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"


def test_transport(monkeypatch):
    seen = []

    class Server:
        def open(self, req, timeout):
            assert timeout <= 12 and req.full_url == pub.MARKET
            assert not any(
                h.lower() in ("authorization", "cookie", "x-api-key") for h in req.headers
            )
            obj = json.loads(req.data)
            seen.append(obj["method"])
            if obj["method"] == "notifications/initialized":
                return Response(b"")
            res = (
                dict(protocolVersion=pub.PROTOCOL)
                if obj["method"] == "initialize"
                else dict(content=[dict(text='{"ok":1}')])
            )
            return Response(json.dumps(dict(jsonrpc="2.0", id=obj["id"], result=res)).encode())

    monkeypatch.setattr(pub, "build_opener", lambda rule: Server())
    api = pub.Endpoint(pub.MARKET)
    for _ in range(2):
        assert api.call("cm_get_stock_quote", symbol="MOCK") == dict(ok=1)
    assert seen == ["initialize", "notifications/initialized", "tools/call", "tools/call"]
    assert pub.NoRedirect().redirect_request() is None
    with pytest.raises(ValueError):
        pub.Endpoint("https://example.invalid")
    with pytest.raises(ValueError):
        api.call("get_stock_history")
    assert pub.decode(b'event: message\ndata: {"jsonrpc":"2.0"}\n', True)
    for broken in [b"", b"[]", b'{"jsonrpc":"1.0"}']:
        with pytest.raises(Unavailable):
            pub.decode(broken)


@pytest.mark.parametrize("case", ["wrong_id", "rate", "timeout", "oversize"])
def test_response_errors(monkeypatch, case):
    hits = []

    class Broken:
        def open(self, *args, **kwargs):
            hits.append(True)
            if case == "wrong_id":
                return Response(b'{"jsonrpc":"2.0","id":77,"result":{}}')
            if case == "oversize":
                return Response(b"0" * (2 * pub.MB + 1))
            if case == "timeout":
                raise TimeoutError
            raise HTTPError(pub.MARKET, 429, "Too many", {"Retry-After": "80"}, BytesIO())

    monkeypatch.setattr(pub, "build_opener", lambda rule: Broken())
    api = pub.Endpoint(pub.MARKET)
    with pytest.raises(Unavailable):
        api.call("cm_get_stock_quote", symbol="MOCK")
    if case == "rate":
        with pytest.raises(Unavailable, match="limiting"):
            api.call("cm_get_index_quote", indexName="NIFTY 50")
        assert len(hits) == 1

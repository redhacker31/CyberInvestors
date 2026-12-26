"""Price chronology, abstention, read-only provider contract and actual loopback transport."""

import json
from datetime import date, datetime, timedelta
from threading import Thread
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from apps.outlook.__main__ import serve
from apps.outlook.demo import CLOCK, Demo
from apps.outlook.service import Board
from deploy.check_desktop import request
from nifds.connectors import outlook as adapter
from nifds.connectors.outlook import INDEX, Provider, daily_rows, identity
from nifds.connectors.private import IST, Unavailable
from nifds.research.direction import (
    DAY,
    MINUTE,
    anniversary,
    day_cases,
    direction,
    distribution,
    estimate,
    forecast,
    minute_cases,
    reference_features,
    validate,
)

STOCK = "NSE_EQ|INE002A01018"
TOKEN = "fixture-only-access"
NIFTY, BANK = INDEX


class Tape:
    """Synthesize the documented payload shapes. No requests leave this test."""

    def __init__(self):
        self.fake = Demo()
        self.paths = []
        self.market = "NORMAL_OPEN"
        self.lag = 0
        self.deny = None
        self.quote_key = None

    def __call__(self, url, token, **kw):
        if self.deny:
            raise Unavailable(self.deny)
        assert token == TOKEN and url.startswith("https://api.upstox.com/")
        parts = urlsplit(url)
        path = unquote(parts.path)
        fields = parse_qs(parts.query)
        self.paths.append(path)
        instant = self.fake.clock()
        if path == "/v2/instruments/search":
            assert fields["exchanges"] == ["NSE"] and fields["segments"] == ["EQ"]
            row = dict(
                exchange="NSE",
                segment="NSE_EQ",
                trading_symbol="EXAMPLE",
                instrument_key=STOCK,
                isin=STOCK[7:],
                name="Synthetic",
            )
            data = [
                row,
                row,
                dict(row, segment="BSE_EQ"),
                dict(row, instrument_key="NSE_EQ|INE005A01018"),
            ]
        elif path == "/v2/market/status/NSE":
            data = dict(
                exchange="NSE", status=self.market, last_updated=int(instant.timestamp() * 1000)
            )
        elif path == "/v3/market-quote/ohlc":
            key = fields["instrument_key"][0]
            assert fields["interval"] == ["I1"]
            end, p = self.fake.current(key)[-1]
            data = {
                "NSE:SAMPLE": dict(
                    instrument_token=self.quote_key or key,
                    prev_ohlc=dict(
                        ts=int((end - MINUTE).timestamp() * 1000),
                        open=p,
                        high=p,
                        low=p,
                        close=p,
                        volume=0,
                    ),
                    live_ohlc=dict(close=999999),
                )
            }
        elif path.startswith("/v3/historical-candle/"):
            if "/intraday/" in path:
                key = path.split("/")[4]
                series = self.fake.current(key)
                daily = False
                # Partial minute must never enter the feature window.
                series = (
                    series[: -self.lag] if self.lag else series + [(series[-1][0] + MINUTE, 999999)]
                )
            else:
                _, _, _, key, unit, size, end, begin = path.split("/")
                daily = unit == "days"
                assert size == "1" and unit in ("days", "minutes")
                assert (date.fromisoformat(end) - date.fromisoformat(begin)).days == (
                    1825 if daily else 27
                )
                series = self.fake.historical(key, date.fromisoformat(end), daily)

            def stamp(t):
                if daily:
                    return datetime.combine(t, datetime.min.time(), IST).isoformat()
                return (t - MINUTE).isoformat()

            data = dict(candles=[[stamp(t), p, p, p, p, 0, 0] for t, p in reversed(series)])
        else:
            raise AssertionError("Unexpected API")
        return json.dumps(dict(status="success", data=data)).encode(), instant


@pytest.fixture
def feed(monkeypatch):
    tape = Tape()
    provider = Provider(TOKEN)
    monkeypatch.setattr(adapter, "fetch", tape)
    monkeypatch.setattr(provider, "clock", tape.fake.clock)
    return tape, provider


@pytest.mark.parametrize("key", [NIFTY, BANK, STOCK])
def test_instrument_end_to_end(feed, key):
    tape, source = feed
    board = Board(source)
    data = board.query(key)
    rows = data["rows"]
    assert data["fresh"] and not data["demo"] and len(rows) == 5
    assert [r["h"] for r in rows] == [5, 15, 1, 2, 3]
    assert [r["due"] for r in rows] == [
        "2026-01-14T11:50:00+05:30",
        "2026-01-14T12:00:00+05:30",
        "2026-02-14",
        "2026-03-14",
        "2026-04-14",
    ]
    assert all(
        r["asof"] == CLOCK.replace(second=0).isoformat() and r["price"] < 999999 for r in rows
    )
    assert all(
        r["checks"]["n"] and sum(r["percent"]) == 100 and min(r["percent"]) >= 0 for r in rows
    )
    assert all(TOKEN not in json.dumps(d) for d in (data, board.query(key)))
    assert len(tape.paths) == 4
    tape.fake.at += timedelta(seconds=16)
    assert board.query(key)["rows"] == rows
    tape.fake.at += MINUTE
    moved = board.query(key)["rows"]
    assert all(
        a["asof"] != b["asof"] and a["issued"] != b["issued"]
        for a, b in zip(rows, moved, strict=True)
    )
    assert tape.paths.count("/v3/historical-candle/" + key + "/days/1/2026-01-13/2021-01-14") == 1


def test_lookup_is_scoped_and_key_fallback(feed):
    _, provider = feed
    assert provider.search("example") == [dict(key=STOCK, symbol="EXAMPLE", name="Synthetic")]
    for q in (STOCK, STOCK[7:]):
        assert provider.search(q)[0]["key"] == STOCK
    for q, key in [
        ("nifty", NIFTY),
        ("Nifty 50", NIFTY),
        ("bank nifty", BANK),
        ("niftybank", BANK),
    ]:
        assert provider.search(q)[0]["key"] == key
    for bad in ("NSE_FO|12345", "NSE_INDEX|Fake", "https://example.org", STOCK + "?q=1"):
        with pytest.raises(Unavailable):
            identity(bad)
        with pytest.raises(Unavailable):
            provider.search(bad)


@pytest.mark.parametrize(
    "denial", ["Access denied. Check provider access and token.", "Rate limited. Polling stopped."]
)
def test_access_stops_even_cached_read(feed, denial):
    tape, p = feed
    b = Board(p)
    b.query(STOCK)
    tape.deny = denial
    with pytest.raises(Unavailable):
        p.search("ABC")
    assert p.stopped
    with pytest.raises(Unavailable):
        b.query(STOCK)


def test_previous_closed_ohlc_only(feed):
    tape, p = feed
    tape.lag = 1
    assert p.current(BANK) == tape.fake.current(BANK)
    tape.quote_key = NIFTY
    with pytest.raises(Unavailable):
        p.current(BANK)


def test_outside_session_uses_only_dated_close(feed):
    tape, p = feed
    tape.market = "NORMAL_CLOSE"
    d = Board(p).query(NIFTY)
    assert not d["fresh"] and not d["open"]
    assert all("reason" in r for r in d["rows"][:2])
    assert all(r["asof"] == "2026-01-13" and r["source"] == "close" for r in d["rows"][2:])
    assert not any("/minutes/" in path for path in tape.paths)


def test_lag_and_gap_suppression():
    class Gap(Demo):
        def current(self, k):
            rows = super().current(k)
            return rows[:-5] + rows[-4:]

    class Stale(Demo):
        def current(self, k):
            return super().current(k)[:-2]

    for cls in (Gap, Stale):
        data = Board(cls()).query(NIFTY)
        assert all("reason" in r for r in data["rows"][:2])
        assert data["fresh"] == (cls is Gap)


def test_no_mid_session_rewrite():
    class Rewrite(Demo):
        correction = 0

        def current(self, key):
            series = super().current(key)
            t, p = series[-1]
            return series[:-1] + [(t, p + self.correction)]

    feed = Rewrite()
    board = Board(feed)
    original = board.query(NIFTY)
    feed.at += timedelta(seconds=20)
    feed.correction = 1
    with pytest.raises(Unavailable, match="revised"):
        board.query(NIFTY)
    assert board.active[NIFTY].last == original


def test_opening_and_session_boundary():
    d = Demo()
    d.at = CLOCK.replace(hour=9, minute=19)
    result = Board(d).query(BANK)
    assert all("reason" in r for r in result["rows"][:2])
    d.at = CLOCK.replace(hour=15, minute=23)
    late = Board(d).query(BANK)
    assert late["rows"][0]["percent"] and "reason" in late["rows"][1]
    d.at = CLOCK.replace(hour=15, minute=30)
    assert not Board(d).query(BANK)["open"]


@pytest.mark.parametrize("year,last", [(2024, 29), (2025, 28)])
def test_calendar_months_and_weekends(year, last):
    assert anniversary(date(year, 1, 31), 1) == date(year, 2, last)
    assert anniversary(date(year, 12, 31), 3) == date(year + 1, 3, 31)
    bars = Demo().historical(STOCK, CLOCK.date() - DAY, True)
    cases = day_cases(bars)
    for h, rows in cases.items():
        assert all(
            anniversary(r.start, h) <= r.end <= anniversary(r.start, h) + 2 * DAY for r in rows
        )
        assert any(r.end > anniversary(r.start, h) for r in rows)


@pytest.mark.parametrize("daily", [False, True])
def test_no_lookahead_and_no_peer_overlap(daily):
    prices = Demo().historical(NIFTY, CLOCK.date() - DAY, daily)
    make = day_cases if daily else minute_cases
    horizon = 2 if daily else 15
    cutoff = prices[: (800 if daily else 3000)]
    full = make(prices)[horizon]
    past = make(cutoff)[horizon]
    x = reference_features(cutoff, daily)
    predicted = estimate(full, x, cutoff[-1][0], daily)
    assert predicted == estimate(past, x, cutoff[-1][0], daily)
    _, _, peers, _ = predicted
    assert all(peer.end < cutoff[-1][0] for peer in peers)
    peers.sort(key=lambda c: c.start)
    assert all(r.end <= s.start for r, s in zip(peers, peers[1:], strict=False))
    assert validate(past, daily)["n"] > 0


def test_missing_days_and_splits():
    d = Demo()
    bars = d.historical(STOCK, CLOCK.date() - DAY, True)
    irregular = bars[:-25] + bars[-1:]
    split = bars[:-1] + [(bars[-1][0], bars[-1][1] / 2)]
    for bad in (irregular, split):
        assert reference_features(bad, True) is None
        assert all(r.end < bad[-1][0] for r in day_cases(bad)[1])
    assert "reason" in forecast([], bars, 1, True, {})


def test_daily_parser_rejects_invalid_candles_and_revisions():
    stamp = "2026-01-13T00:00:00+05:30"
    valid = [stamp, 1, 2, 1, 2, 5]
    day = date(2026, 1, 13)
    for row in (
        [stamp, 1, 2, 1, 1, 5],
        [stamp, 1, 2, 1, 5, 5],
        [stamp, 1, 2, 1, float("nan"), 5],
        ["2026-01-14T00:00:00+05:30", 1, 2, 1, 2, 5],
    ):
        doc = dict(status="success", data=dict(candles=[valid, row]))
        with pytest.raises(Unavailable):
            daily_rows(json.dumps(doc).encode(), day, day)


def test_classes_and_rounding():
    assert [direction(c, 0.005) for c in (0.01, 0.005, 0, -0.005, -0.01)] == [0, 1, 1, 1, 2]
    assert sum(distribution([1 / 3] * 3)) == 100


def test_http_boundary_and_live_fixture(feed):
    tape, provider = feed
    with serve(provider) as http:
        worker = Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            parts = urlsplit(http.address)
            headers = {"Origin": "http://" + parts.netloc, "X-Session": parts.fragment}
            for h in (
                {},
                headers | {"Origin": "https://example.org"},
                headers | {"X-Session": "bad"},
            ):
                request(parts.port, "/forecast", "POST", h, b"{}", 403)
            request(parts.port, "/forecast", "POST", headers, b"x" * 513, 422)
            request(parts.port, "/state", "POST", headers, b"{}", 400)
            request(parts.port, "/forecast", "GET", expected=404)
            body = json.dumps({"key": STOCK}).encode()
            raw = request(parts.port, "/forecast", "POST", headers, body)
            assert TOKEN.encode() not in raw and parts.fragment.encode() not in raw
            assert len(json.loads(raw)["rows"]) == 5
            tape.deny = "Access denied. Check provider access and token."
            r = json.loads(
                request(parts.port, "/search", "POST", headers, b'{"query":"TEST"}', 422)
            )
            assert r["stopped"] and TOKEN not in str(r)
        finally:
            http.shutdown()
            worker.join()


def test_directory_search_never_sends_credentials(monkeypatch):
    import gzip

    calls = []

    def response(url, token=None, limit=0):
        assert token is None and url == adapter.NSE_LIST
        calls.append(url)
        item = dict(
            instrument_key=STOCK,
            name="Example Limited",
            exchange="NSE",
            trading_symbol="TEST",
            segment="NSE_EQ",
        )
        return gzip.compress(
            json.dumps(
                [item, dict(item, segment="BSE_EQ"), *[dict(instrument_key=k) for k in INDEX]]
            ).encode()
        ), CLOCK

    monkeypatch.setattr(adapter, "fetch", response)
    source = Provider(TOKEN)
    for q in ("example", "test", STOCK[7:]):
        assert source.directory(q) == [dict(key=STOCK, symbol="TEST", name="Example Limited")]
    assert len(calls) == 1

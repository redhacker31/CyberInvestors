import io
import json
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from http.client import HTTPConnection
from threading import Thread
from urllib.request import Request
from zipfile import ZipFile

import pytest

from apps.private.__main__ import serve
from apps.private.service import Desk, freshness, import_daily
from nifds.connectors.private import (
    Redirect,
    Unavailable,
    Upstox,
    candle_rows,
    check_key,
    fetch,
    quotes,
    rss,
)
from nifds.research.archive import period, read_archive
from nifds.research.assurance import (
    block_interval,
    comparable,
    drift,
    dynamic_size,
    execute_depth,
    facts,
    regime,
)

KEY = "NSE_EQ|INE000A01019"
AT = datetime(2026, 1, 12, 5, 0, tzinfo=UTC)
MIN = timedelta(minutes=1)
DAILY = b"TradDt,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol\n2025-01-02,XYZ,EQ,100,102,99,101,345\n"


def test_daily_file_and_compressed():
    x = io.BytesIO()
    with ZipFile(x, "w") as z:
        z.writestr("report.csv", DAILY)
    assert import_daily(x.getvalue()) == import_daily(DAILY)
    legacy = b"SYMBOL, SERIES, DATE1, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, CLOSE_PRICE, TTL_TRD_QNTY\nXYZ, EQ, 02-Jan-2025, 100,102,99,101,345\n"
    assert import_daily(legacy) == import_daily(DAILY)
    assert import_daily(legacy)["securities"][0]["move"] == pytest.approx(0.01)
    for corrupted in (
        DAILY.replace(b"102", b"90"),
        DAILY.replace(b"101", b"NaN"),
        DAILY + DAILY.splitlines(True)[-1],
        DAILY.replace(b"2025", b"2099"),
        DAILY.replace(b"EQ", b"BE"),
    ):
        with pytest.raises(ValueError):
            import_daily(corrupted)


def test_isolation_purge_and_raw_evidence(tmp_path):
    d = Desk(tmp_path)
    d.load_day(DAILY)
    assert d.snapshot()["data"]["daily"]["sha"]
    d.cache.write_bytes(b"corrupt")
    with pytest.raises(ValueError):
        read_archive(d.cache.read_bytes())
    assert d.dispatch("archive", d.archive)
    for _ in range(100):
        if not d.busy:
            break
        time.sleep(0.01)
    assert "checksum mismatch" in d.status["archive"]
    assert "archive" not in d.state
    d.purge()
    assert not d.cache.exists() and not d.state and not d.dispatch("rss", lambda: 1)
    evidence = (tmp_path / "evidence.jsonl").read_text()
    assert "XYZ" not in evidence and "CACHE_REMOVED" in evidence


def test_http_capability(tmp_path):
    with serve(Desk(tmp_path)) as srv:
        thread = Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            host = f"127.0.0.1:{srv.server_port}"

            def call(url, headers):
                c = HTTPConnection(host, timeout=4)
                try:
                    c.request("POST", url, b"", headers)
                    res = c.getresponse()
                    return res.status, json.loads(res.read())
                finally:
                    c.close()

            h = {"Origin": "http://" + host, "X-Desk": srv.address.split("#")[1]}
            assert call("/state", {})[0] == 403
            assert call("/state", h | {"Origin": "https://example.org"})[0] == 403
            assert call("/state", h | {"Host": "test.invalid"})[0] == 403
            assert call("/minutes", h)[0] == 422
            status, result = call("/state", h)
            assert (
                status == 200
                and not result["provider"]
                and result["status"]["quotes"] == "NO ACCOUNT"
            )
            assert h["X-Desk"] not in str(result)
        finally:
            srv.shutdown()
            thread.join()


def test_rss_safety_and_dedup():
    item = b"<item><title>Example &amp; Co</title><link>https://economictimes.indiatimes.com/markets/test</link><pubDate>Mon, 12 Jan 2026 09:00:00 +0530</pubDate></item>"
    doc = (
        b"<rss><channel>"
        + item * 2
        + item.replace(b"https://", b"javascript:")
        + item.replace(b"2026", b"2035")
        + b"</channel></rss>"
    )
    result = rss(doc, AT)
    assert len(result) == 1 and result[0]["title"] == "Example & Co"
    with pytest.raises(ValueError):
        rss(b"<!DOCTYPE a>" + doc, AT)


def example_quote():
    return {
        "data": {
            "x": dict(
                instrument_token=KEY,
                symbol="XYZ",
                last_price=100,
                timestamp=AT.isoformat(),
                last_trade_time=str(int(AT.timestamp() * 1000)),
                depth={
                    "buy": [dict(price=99, quantity=20)],
                    "sell": [dict(price=101, quantity=30)],
                },
            )
        }
    }


def test_quote_guardrails():
    result = quotes(example_quote(), [KEY], AT)

    def check(seconds, status="NORMAL_OPEN"):
        return freshness(result, AT + timedelta(seconds=seconds), AT, status, AT)

    assert check(10)[0] == "FRESH" and check(11) == ("STALE", [])
    assert check(16) == ("HEARTBEAT LOST", [])
    assert check(4, "NORMAL_CLOSE")[1] == []
    assert check(-2)[1] == []
    doc = example_quote()
    doc["data"]["x"]["depth"]["buy"][0]["price"] = 110
    for source in (
        doc,
        {"data": {}},
        {"data": {"x": example_quote()["data"]["x"], "y": example_quote()["data"]["x"]}},
    ):
        with pytest.raises(ValueError):
            quotes(source, [KEY], AT)
    with pytest.raises(ValueError):
        quotes(example_quote(), [KEY], AT - MIN)


def test_upstox_news_and_permissions(monkeypatch):
    provider = Upstox("token-for-unit-test", [KEY])
    urls = []

    def get(path):
        urls.append(path)
        data = {
            KEY: [
                dict(
                    heading="XYZ wins order",
                    published_time=int(AT.timestamp() * 1000),
                    article_link="https://upstox.com/news/item/",
                )
            ]
        }
        return json.dumps(
            dict(status="success", data=data, metadata={"page": {"total_pages": 2}})
        ).encode(), AT

    monkeypatch.setattr(provider, "get", get)
    assert len(provider.news()[0]) == 1 and len(urls) == 2
    assert all("token" not in url and "instrument_keys" in url for url in urls)
    with pytest.raises(Unavailable):
        check_key("BSE_EQ|INE000A01019")
    with pytest.raises(Unavailable):
        provider.history(KEY, date(2024, 1, 1), date(2024, 2, 1))
    with pytest.raises(Unavailable):
        fetch("https://example.invalid", "token")
    with pytest.raises(Unavailable):
        Redirect().redirect_request(
            Request("https://api.upstox.com", headers={"Authorization": "Bearer example"}),
            None,
            301,
            "",
            {},
            "https://storage.googleapis.com/file",
        )


def test_candles_finality_gaps_corrections():
    values = ["2026-01-12T10:29:00+05:30", 10, 12, 9, 11, 50, 0]

    def parse(items):
        return candle_rows(
            json.dumps({"status": "success", "data": {"candles": items}}).encode(), AT
        )

    rows, filtered = parse([values, values, ["2026-01-12T10:30:00+05:30", *values[1:]]])
    assert rows == [[AT.isoformat(), 10, 12, 9, 11, 50]] and filtered == 1
    with pytest.raises(ValueError):
        parse([values, values[:4] + [10, 50, 0]])
    with pytest.raises(ValueError):
        parse([values[:4] + [20, 50, 0]])


def test_extraction_with_evidence():
    keys = {"Example": "1", "Other": "2"}
    for amount, unit in [
        ("2.5 lakh", 250000),
        ("1,200 crore", 12000000000),
        ("20 million", 20000000),
        ("1.2 billion", 1200000000),
    ]:
        text = "Example wins order of INR " + amount
        r = facts(text, keys)
        assert Decimal(r["amount_inr"]) == unit and r["surprise"] is None
        assert text[slice(*r["evidence"])] == "INR " + amount
    for title in (
        "Other and Example win contract INR 20 million",
        "Example may win order INR 50 lakh",
        "Example wins order subject to approval for INR 2 cr",
        "XYZ secures contract INR 3 cr",
        "Example wins INR 20 lakh and INR 50 crore deals",
    ):
        assert facts(title, keys)["amount_inr"] is None


def test_analogue_maturity_and_no_outcome_selection():
    current = dict(cluster="a", kind="x", origin=AT, issuer="A", scale=1)
    old = current | dict(
        available=AT - 4 * MIN, origin=AT - 3 * MIN, matured=AT - MIN, cluster="b", outcome=0.05
    )
    cases = [
        old,
        old,
        old | dict(cluster="c", outcome=1, matured=AT),
        old | dict(cluster="a"),
        old | dict(cluster="d", outcome=0.9, available=AT + MIN),
    ]
    assert comparable(current, cases, AT)["clusters"] == ["b"]
    cases.append(old | dict(cluster="e", outcome=50, scale=3))
    assert comparable(current, cases, AT, count=1)["clusters"] == ["b"]


def test_risk_reservations_and_correlation():
    series = {i: (i % 3) / 100 for i in range(60)}
    kwargs = dict(
        price=100000,
        equity=10000000,
        cash=10000000,
        position=0,
        sector=0,
        gross=0,
        ask=80,
        vol=0.004,
        series=series,
        held=[],
    )
    assert dynamic_size(**kwargs) == 5
    assert dynamic_size(**(kwargs | dict(held=[series]))) == 2
    assert dynamic_size(**(kwargs | dict(held=[{1: 0.1}]))) == 0
    assert dynamic_size(**(kwargs | dict(reserved=9999999))) == 0
    assert dynamic_size(**(kwargs | dict(sector=1000000))) == 0


def test_depth_depletion_and_replay():
    orders = [dict(decision=AT, qty=4, side="BUY", id=k) for k in ["b", "a"]]

    def book(ms):
        t = AT + timedelta(milliseconds=ms)
        return dict(at=t, received=t, id=ms, bid=[99, 10], ask=[100, 5])

    results = execute_depth(orders, [book(200), book(300), book(300)], fee_bp=100)
    assert [(r["id"], r["book"], r["filled"], r["cancelled"], r["delta"]) for r in results] == [
        ("a", 300, 4, 0, -404),
        ("b", 300, 1, 3, -101),
    ]
    assert sum(r["filled"] for r in execute_depth(orders, [book(12000)])) == 0


def test_splits_regime_and_alerts():
    bars = {"A": {str(i): [10, 12, 9, 11, 3] for i in range(16)}}
    train = period(bars, list(bars["A"])[:8])
    test = period(bars, list(bars["A"])[8:])
    assert train[-1]["matured"] == "7" and test[0]["at"] == "12"
    assert regime([1, 2], 3, 0.1, 0.9)["label"] == "UNKNOWN"
    assert regime([1, 2], 2, 0.1, 0.9)["label"] == "BULLISH"
    assert regime([1, 2], 2, 0.1, 0.9, material=True, abnormal=True)["label"] == "INTERRUPTED"
    alert = drift([dict(x=[2], at=i) for i in range(100)], dict(mean=[0], scale=[1]))
    assert (alert["status"], alert["start"], alert["end"]) == ("REVIEW", 40, 99)
    assert block_interval([1] * 59, 5) is None
    assert block_interval([0.5] * 75, 10, 100) == [0.5, 0.5]


def test_embedded_simulator_reuses_server_and_releases_account(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from urllib.request import ProxyHandler, build_opener

    urlopen = build_opener(ProxyHandler({})).open

    from apps.desktop.store import AlreadyOpen, exclusive_session

    path = tmp_path / "simulator.sqlite3"
    with serve(Desk(tmp_path)) as server:
        with exclusive_session(path), pytest.raises(AlreadyOpen):
            server.open_demo()
        with ThreadPoolExecutor(2) as pool:
            first, second = list(pool.map(lambda _: server.open_demo(), range(2)))
        assert first == second
        with urlopen(first["address"] + "account", timeout=5) as r:
            assert json.load(r)["status"] == "PAUSED"
        with pytest.raises(AlreadyOpen), exclusive_session(path):
            pytest.fail("Simulator account was not locked")
    with exclusive_session(path):
        assert path.exists()


def wait_idle(desk):
    limit = time.monotonic() + 5
    while desk.snapshot()["busy"] and time.monotonic() < limit:
        time.sleep(0.01)
    assert not desk.snapshot()["busy"]


def test_provider_denial_fences_inflight_and_hides_quotes(tmp_path):
    from threading import Event

    d = Desk(tmp_path, Upstox("demo-only-credential", [KEY]))
    barrier = Event()

    def deny():
        raise Unavailable("Access denied. Check provider access and token.")

    def delayed():
        barrier.wait(3)
        return {"received": AT.isoformat(), "items": [{"title": "unpublished"}]}

    assert d.dispatch("company", delayed)
    assert d.dispatch("quotes", deny)
    for _ in range(100):
        if "quotes" not in d.snapshot()["busy"]:
            break
        time.sleep(0.01)
    barrier.set()
    wait_idle(d)
    for topic in ("company", "quotes", "minutes"):
        assert not d.dispatch(topic, delayed) and topic not in d.snapshot()["data"]
    assert not d.snapshot()["minutes_allowed"] and d.provider is None
    assert (
        "demo-only-credential"
        not in json.dumps(d.snapshot()) + (tmp_path / "evidence.jsonl").read_text()
    )


def test_purge_and_news_expiry(tmp_path, monkeypatch):
    from threading import Event

    import apps.private.service as service

    monkeypatch.setattr(service, "now", lambda: AT)
    desk = Desk(tmp_path)
    assert desk.status["rss"] == "OFF" and not desk.rss_enabled
    desk.action("rss")
    assert desk.rss_enabled
    desk.state["rss"] = dict(received=(AT - timedelta(seconds=601)).isoformat(), items=["discard"])
    assert desk.snapshot()["status"]["rss"] == "STALE"
    assert "rss" not in desk.state
    barrier = Event()

    def late():
        barrier.wait(3)
        return dict(received=AT.isoformat(), items=["late"])

    assert desk.dispatch("rss", late)
    desk.purge()
    barrier.set()
    wait_idle(desk)
    assert not desk.state and not desk.rss_enabled
    with pytest.raises(ValueError):
        desk.action("rss")


def test_readonly_provider_paths_and_closed_session(tmp_path, monkeypatch):
    from nifds.connectors import private

    client = Upstox("test-api-access", [KEY])
    desk = Desk(tmp_path, client)
    paths = []
    status = "NORMAL_CLOSE"

    def fixture(url, token):
        assert token == "test-api-access" and token not in url
        paths.append(url)
        data = {
            "https://api.upstox.com/v2/market/status/NSE": dict(
                exchange="NSE", status=status, last_updated=int(AT.timestamp() * 1000)
            ),
            "https://api.upstox.com/v2/market-quote/quotes?instrument_key=NSE_EQ%7CINE000A01019": example_quote()[
                "data"
            ],
            "https://api.upstox.com/v3/historical-candle/NSE_EQ%7CINE000A01019/minutes/1/2026-01-09/2026-01-08": dict(
                candles=[["2026-01-09T09:15:00+05:30", 10, 11, 9, 10, 200, 0]]
            ),
        }[url]
        return json.dumps(dict(status="success", data=data)).encode(), AT

    monkeypatch.setattr(private, "fetch", fixture)
    monkeypatch.setattr(private, "now", lambda: AT)
    assert desk.quote_load()["items"] == [] and len(paths) == 1
    status = "NORMAL_OPEN"
    assert desk.quote_load()["items"][0]["symbol"] == "XYZ"
    rows, excluded, _, _ = client.history(KEY, date(2026, 1, 8), date(2026, 1, 9))
    assert rows[0][0] == "2026-01-09T03:46:00+00:00" and not excluded
    assert len(paths) == 4


def test_minute_study_excludes_incomplete_days():
    from nifds.research.archive import minute_study
    from nifds.research.replay import parse, synthetic_csv

    bars = [b for b in parse(synthetic_csv(375)) if b.symbol == "SIM.A"]
    rows = [[b.end.isoformat(), b.opening, b.high, b.low, b.close, b.volume] for b in bars]
    with pytest.raises(ValueError, match="six complete"):
        minute_study(KEY, rows[: 375 * 6 - 1])
    r = minute_study(KEY, rows[:-1])
    assert (r["days"], r["incomplete"], r["end"]) == (7, 1, "2026-12-09")
    for trial in r["trials"]:
        assert trial["evaluation"]["days"] == 2 and trial["evaluation"]["intervals"] == {
            "5": None,
            "10": None,
        }
        assert trial["training"] == 4 * (360 - trial["horizon"])


def test_contract_term_is_grounded_in_same_headline():
    title = "Example wins contract worth INR 5,000 crore over 5 years"
    result = facts(title, {"Example": KEY})
    assert result["years"] == 5 and title[slice(*result["term_evidence"])] == "over 5 years"
    assert result["amount_inr"] == "50000000000" and result["surprise"] is None
    assert facts(title + " subject to clearance", {"Example": KEY})["years"] is None


@pytest.mark.parametrize(
    "headline,amount,unit,term",
    [
        ("Example receives a contract worth ₹1,00,000 lakh over 3 years", "10000000000", "lakh", 3),
        ("Example bags an order of Rs. 4.2 million", "4200000.0", "million", None),
        ("Example wins order of INR 5 cr for 2 years subject to funding", None, None, None),
        ("Example and Other win a contract of INR 5 crore", None, None, None),
        ("Correction to Example contract awarded for INR 500 cr", None, None, None),
        ("Example wins contract of INR 0 cr", None, None, None),
        ("Example wins contract of INR 5 crore, USD 30 million", None, None, None),
        ("Example awarded a conditional contract for INR 5 crore", None, None, None),
        ("Example expects a large order", None, None, None),
        ("Example secures order of INR 20 lakh for 2 years over 3 years", None, None, None),
    ],
)
def test_labelled_headline_cases(headline, amount, unit, term):
    record = facts(headline, {"Example": KEY, "Other": "SECOND"})
    assert (record["amount_inr"], record["unit"], record["years"]) == (amount, unit, term)
    assert record["expectation"] is record["surprise"] is None
    assert "expectation" in record["missing"]
    if amount:
        assert record["currency"] == "INR" and not record["review"]
        assert headline[slice(*record["unit_evidence"])] == unit
        assert headline[slice(*record["issuer_evidence"][0])] == "Example"
    else:
        assert record["review"] and record["evidence"] is None
    if record["conditional"]:
        assert headline[slice(*record["conditional_evidence"])]


def test_expiry_removes_text_but_retains_counts(tmp_path):
    d = Desk(tmp_path)
    for feed, ttl in [("rss", 600), ("company", 360), ("quotes", 15)]:
        d.state[feed] = dict(received=AT.isoformat(), items=["synthetic content"])
        d.expire_content(AT + timedelta(seconds=ttl))
        assert feed in d.state
        d.expire_content(AT + timedelta(seconds=ttl + 1))
        assert feed not in d.state
    raw = (tmp_path / "evidence.jsonl").read_text()
    assert "synthetic content" not in raw
    assert {json.loads(x)["source"] for x in raw.splitlines()} == {"rss", "company", "quotes"}

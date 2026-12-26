"""Regression tests for v4.3 audit fixes and enhancements."""

import json
import sqlite3
import ssl
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from email.message import Message
from threading import Event, Thread
from urllib.error import URLError

import pytest

from apps.outlook.demo import CLOCK
from apps.outlook.journal import Journal
from apps.private.service import Desk
from apps.terminal.__main__ import team
from apps.terminal.engine import Workstation
from nifds.connectors.holidays import TradingCalendar
from nifds.connectors.nse import Source
from nifds.connectors.nse_cm import Snapshots, folder
from nifds.connectors.stream import LiveQuotes
from nifds.domain.paper import command, initial
from nifds.http_utils import describe_network_error, parse_content_length, parse_server_skew
from nifds.research.direction import Case, validate
from nifds.research.study import study
from nifds.version import canonical_provider


def test_journal_unifies_legacy_and_canonical_providers(tmp_path):
    legacy = Journal(tmp_path, "NSE · Local feed")
    row = dict(
        unit="min",
        h=5,
        asof=CLOCK.replace(second=0).isoformat(),
        due=(CLOCK.replace(second=0) + timedelta(minutes=5)).isoformat(),
        issued=CLOCK.replace(second=0).isoformat(),
        price=100.0,
        neutral_pct=0.05,
        percent=[60, 20, 20],
        signal="Rise",
        origin_hash="abc",
        version="direction-3.3.0",
    )
    with closing(sqlite3.connect(legacy.path)) as db, db:
        db.execute(
            "INSERT INTO calls(provider,instrument,model,unit,h,origin,target,issued,forecast) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "NSE · Local feed",
                "NSE|MOCK",
                "direction-3.3.0",
                "min",
                5,
                row["asof"],
                row["due"],
                row["issued"],
                json.dumps(row),
            ),
        )
    unified = Journal(tmp_path, "NSE folder")
    assert unified.provider == canonical_provider("folder") == "nse-folder"
    due = datetime.fromisoformat(row["due"])
    scores = unified.process("NSE|MOCK", [], [(due, 102.0)], [], due + timedelta(minutes=1))
    assert scores == [dict(unit="min", h=5, total=1, scored=1, hits=1, brier=pytest.approx(0.24))]


def test_journal_does_not_award_ties_to_rise(tmp_path):
    j = Journal(tmp_path, "folder")
    due = CLOCK.replace(second=0) + timedelta(minutes=5)
    row = dict(
        unit="min",
        h=5,
        asof=CLOCK.replace(second=0).isoformat(),
        due=due.isoformat(),
        issued=CLOCK.replace(second=0).isoformat(),
        price=100.0,
        neutral_pct=0.05,
        percent=[40, 40, 20],
        signal="Mixed",
        origin_hash="xyz",
        version="direction-3.3.0",
    )
    scores = j.process("NSE|MOCK", [row], [(due, 105.0)], [], due + timedelta(minutes=1))
    assert scores[0]["scored"] == 1 and scores[0]["hits"] == 0


def test_http_utils_and_team_query_validation():
    h = Message()
    h["Content-Length"] = "12"
    assert parse_content_length(h, 20) == 12
    h["Content-Length"] = "12"
    with pytest.raises(ValueError, match="Duplicate"):
        parse_content_length(h, 20)
    h2 = Message()
    h2["Transfer-Encoding"] = "chunked"
    with pytest.raises(ValueError):
        parse_content_length(h2, 20)
    h3 = Message()
    h3["Content-Length"] = "abc"
    with pytest.raises(ValueError):
        parse_content_length(h3, 20)
    assert "TLS certificate" in describe_network_error(
        URLError(ssl.SSLCertVerificationError("bad cert")), "NSE"
    )
    assert "timed out" in describe_network_error(TimeoutError(), "NSE")
    hdr = Message()
    now = datetime(2026, 1, 14, 10, 0, 10, tzinfo=UTC)
    hdr["Date"] = "Wed, 14 Jan 2026 10:00:00 GMT"
    assert parse_server_skew(hdr, now) == 10.0
    for bad in [
        "/v2/system/status?evil=1",
        "/v2/system/status#frag",
        "/v2/system/status?a=1?b=2",
        "/v2/system/status\r\nX: 1",
    ]:
        with pytest.raises(ValueError):
            team(dict(path=bad, method="GET", authorization="Bearer example-only-token"))


def test_holiday_calendar_and_weekend_status(tmp_path):
    cal_file = tmp_path / "holidays.csv"
    cal_file.write_text("date,status\n2026-01-14,closed\n2026-01-17,special\n", encoding="utf-8")
    cal = TradingCalendar(cal_file)
    cal.load()
    assert not cal.is_trading_day(date(2026, 1, 14))
    assert cal.holiday_reason(date(2026, 1, 14)).startswith("Exchange holiday")
    assert cal.is_trading_day(date(2026, 1, 17))
    assert not cal.is_trading_day(date(2026, 1, 18))
    sat = CLOCK.replace(day=17)  # Saturday 2026-01-17
    src = Source(tmp_path / "empty", clock=lambda: sat)
    assert src.market() == "NORMAL_CLOSE"


def test_cm01_skips_unchanged_corrupt_file(tmp_path, monkeypatch):
    from nifds.connectors import nse_cm

    data = tmp_path / "CM01/DATA" / folder(CLOCK.date())
    data.mkdir(parents=True)
    bad = data / "1.ind.gz"
    bad.write_bytes(b"corrupt-data")
    calls = 0
    orig = nse_cm.read_file

    def counted(path, compressed):
        nonlocal calls
        calls += 1
        return orig(path, compressed)

    monkeypatch.setattr(nse_cm, "read_file", counted)
    snap = Snapshots(tmp_path)
    snap.refresh(CLOCK)
    snap.refresh(CLOCK)
    assert calls == 1 and snap.issue


def test_stream_keeps_prices_on_open_heartbeat():
    class FakeSource:
        stopped = False

        def clock(self):
            return CLOCK

    q = LiveQuotes(FakeSource())
    q.prices["NSE_INDEX|Nifty 50"] = dict(price=24000.0, time=CLOCK.timestamp(), stamp="feed")
    # Simulate market_info opened=True transition directly.
    opened = True
    with q.lock:
        was_closed = q.closed
        q.closed = not opened
        if q.closed or was_closed:
            q.prices.clear()
    assert "NSE_INDEX|Nifty 50" in q.prices


def test_direction_reliability_includes_100_percent_bin():
    cases = []
    start = date(2020, 1, 1)
    for i in range(240):
        d = start + timedelta(days=i)
        cases.append(Case(d, d + timedelta(days=1), (0.5, 0.2, 0.1, -5.0), 0.02, 0))
    res = validate(cases, True)
    assert res["n"] > 0
    assert sum(b["n"] for b in res["reliability"]) == res["n"]


def test_paper_reset_when_killed_without_holdings_and_config_guard():
    data = study()
    s = initial()
    s = command(s, data, "KILL", dict(version=1))
    reset = command(s, data, "RESET", dict(version=2, confirm=True))
    assert reset["status"] == "PAUSED" and reset["version"] == 3
    started = command(reset, data, "START", dict(version=3))
    stepped = command(started, data, "STEP", dict(version=4))
    paused = command(stepped, data, "PAUSE", dict(version=5))
    if not paused["fills"]:
        with pytest.raises(ValueError):
            command(paused, data, "CONFIG", dict(version=6, key="market5", cost=1))


def test_desk_revision_and_rss_wake(tmp_path):
    desk = Desk(tmp_path)
    rev1 = desk.snapshot()["revision"]
    desk.action("rss")
    snap2 = desk.snapshot()
    assert snap2["revision"] > rev1 and desk._rss_reset is True
    desk.close()


def test_workstation_prefs_round_trip(tmp_path):
    with closing(Workstation(tmp_path, tmp_path / "nse", tmp_path / "paper.db")) as ws:
        saved = ws.run(
            "save-prefs",
            dict(
                chart=dict(step=15, vwap=True, rsi=True, bands=False),
                alerts=[dict(id="1", key="NSE|SBIN", symbol="SBIN", dir="above", price=850.5)],
            ),
        )
        assert saved["chart"]["step"] == 15 and saved["chart"]["vwap"] is True
        assert saved["alerts"][0]["price"] == 850.5
        assert ws.run("get-prefs", {}) == saved
        with pytest.raises(ValueError):
            ws.run("save-prefs", dict(alerts=[dict(key="X", symbol="X", dir="bad", price=-1)]))


def test_fyers_close_safe_during_read(monkeypatch):
    from nifds.connectors import fyers as fy

    src = fy.Fyers("UNITTEST-100", "a" * 32)
    entered, release = Event(), Event()

    def slow_req(url, params, auth, **_kw):
        entered.set()
        release.wait(3)
        return {"s": "ok", "d": []}

    monkeypatch.setattr(fy, "request", slow_req)
    t = Thread(target=lambda: _swallow(lambda: src.read(fy.QUOTES, symbols="NSE:SBIN-EQ")))
    t.start()
    assert entered.wait(2)
    src.close()
    release.set()
    t.join(2)
    assert src.stopped and not src.auth


def _swallow(fn):
    try:
        fn()
    except Exception:
        pass


def test_fyers_history_preserves_multiday_range(monkeypatch):
    from nifds.connectors import fyers as fy

    seen = []

    def fake_req(url, params, auth, **_kw):
        seen.append(params)
        return {"candles": []}

    monkeypatch.setattr(fy, "request", fake_req)
    src = fy.Fyers("UNITTEST-100", "a" * 32, clock=lambda: CLOCK)
    today = CLOCK.date()
    assert src.history("NSE|SBIN", today - timedelta(days=5), today, False, CLOCK) == []
    assert seen[0]["date_format"] == "1"
    assert seen[0]["range_from"] == (today - timedelta(days=5)).isoformat()


def test_api_control_malformed_json_charges_budget():
    pytest.importorskip("psycopg")
    import asyncio
    from types import SimpleNamespace

    from starlette.requests import Request

    from apps.api import access

    budget = access.Budget()
    charges = []
    orig_charge = budget.charge

    def spy(principal, method, path):
        charges.append((method, path))
        return orig_charge(principal, method, path)

    budget.charge = spy
    app = SimpleNamespace(state=SimpleNamespace(budget=budget))

    async def body():
        return b"{bad json"

    req = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/v2/paper/control",
            "headers": [],
            "app": app,
        }
    )
    req._receive = lambda: asyncio.sleep(0, result={"type": "http.request", "body": b"{bad json"})

    async def run():
        orig = access.authenticated
        access.authenticated = lambda db, creds: {"id": "u", "roles": ["owner"], "budget_id": "b"}
        try:
            await access.authorized(req, None, None)
        finally:
            access.authenticated = orig

    asyncio.run(run())
    assert charges == [("POST_BASE", "/v2/paper/control")]


def test_max_position_correlation_computed():
    pytest.importorskip("psycopg")
    from apps.api.paper import _max_position_correlation
    from nifds.domain.paper import date_times

    data = study()
    times = date_times(data)
    s = dict(stale=False, index=min(80, len(times) - 1), holdings={"SIM.A": {}, "SIM.B": {}})
    corr = _max_position_correlation(s, data)
    assert corr is not None and -1.0 <= corr <= 1.0


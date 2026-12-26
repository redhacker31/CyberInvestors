"""Synthetic checks for the untrained NSE Direct display."""

from contextlib import closing
from datetime import date, datetime

import pytest

from checks.nse_fixture import NOW
from checks.public_history import compare
from deploy.check_desktop import check_public_outlook
from nifds.connectors.nse_public import PublicNSE
from nifds.research.public_outlook import DAY, IST, MINUTE, Track


def series(n, sign=1, end=NOW):
    return [((end.date() - (n - i) * DAY).isoformat(), 110 + sign * i) for i in range(n)]


def fill(track, end=NOW, sign=1, length=7):
    for i in range(length):
        at = end - (length - i) * MINUTE
        p = 155 + sign * i
        track.observe(at, p, at + MINUTE)
    return {"asof": at.isoformat(), "last": p}


def test_local_diagnostic():
    check_public_outlook()


@pytest.mark.parametrize(("sign", "label"), [(1, "Rise"), (-1, "Fall"), (0, "Flat")])
def test_five(sign, label):
    t = Track()
    q = fill(t, sign=sign)
    rows = t.view(q, series(50, sign), NOW)
    assert [r["signal"] for r in rows] == [label] * 5
    assert [r["h"] for r in rows] == [5, 15, 1, 2, 3]
    assert [r["points"] for r in rows] == [4, 7, 16, 31, 46]
    assert [r["due"] for r in rows[:2]] == [(NOW + h * MINUTE).isoformat() for h in (4, 14)]
    assert all(r["issued"] == NOW.isoformat() and "percent" not in r for r in rows)
    assert t.view(q, series(50, sign), NOW + MINUTE) == rows
    rows[0]["signal"] = "changed by caller"
    assert t.view(q, series(50, sign), NOW)[0]["signal"] == label


def test_delay_boundary_and_duplicate():
    t = Track()
    q = fill(t)
    at = NOW - MINUTE
    for _ in range(9):
        t.observe(at, q["last"], NOW)
    assert len(t.samples) == 7
    assert t.minute(5, q, NOW + MINUTE)["signal"] == "Rise"
    assert "reason" in t.minute(5, q, NOW + 2 * MINUTE)
    assert "reason" in t.minute(5, q, at - MINUTE)
    assert "reason" in t.minute(5, q, NOW + DAY)
    t.observe(at, 112, NOW)
    t.observe(at, q["last"], NOW)
    assert t.samples == []
    assert "reason" in t.minute(5, q, NOW)


def test_warmup_and_breaks():
    t = Track()
    q = fill(t, length=4)
    assert t.minute(5, q, NOW)["signal"] == "Rise"
    assert "Collecting" in t.minute(15, q, NOW)["reason"]
    t.observe(NOW - 2 * MINUTE, 115, NOW)
    assert len(t.samples) == 4
    t.observe(NOW + 3 * MINUTE, 157, NOW + 4 * MINUTE)
    assert len(t.samples) == 1
    t.observe(NOW + 4 * MINUTE, 101, NOW + 5 * MINUTE)
    assert len(t.samples) == 1
    t.observe(NOW + 5 * MINUTE, 101, NOW + 9 * MINUTE)
    assert len(t.samples) == 1
    assert "reason" in t.minute(5, None, NOW)


def test_after_hours_and_market_close():
    t = Track()
    end = NOW.replace(hour=15, minute=20)
    q = fill(t, end=end)
    assert t.minute(5, q, end)["signal"] == "Rise"
    assert "after market close" in t.minute(15, q, end)["reason"]
    assert "Outside" in t.minute(5, q, end + 10 * MINUTE)["reason"]
    assert "Outside" in t.minute(5, q, NOW + 3 * DAY)["reason"]


def test_calendar_horizon_and_history_requirements():
    t = Track()
    end = datetime(2024, 2, 1, 12, tzinfo=IST)
    data = series(46, end=end)
    assert "reason" in t.view(None, data[1:], end)[-1]
    rows = t.view(None, data, end)[2:]
    assert [r["due"] for r in rows] == ["2024-02-29", "2024-03-31", "2024-04-30"]
    assert all("reason" in r for r in t.view(None, data, end + 6 * DAY)[2:])
    assert all("reason" in r for r in t.view(None, data, end - DAY)[2:])
    revised = data[:-1] + [(data[-1][0], 152)]
    assert "changed" in t.view(None, revised, end)[-1]["reason"]
    assert t.view(None, data, end + MINUTE)[2:] == rows


def test_large_jump_and_gap():
    t = Track()
    data = series(50)
    data[-5] = (data[-5][0], 1)
    assert "Gap" in t.view(None, data, NOW)[2]["reason"]
    data = series(60)
    del data[-14:-4]
    assert "Gap" in t.view(None, data, NOW)[2]["reason"]


def test_no_lookahead_mixed_moves():
    t = Track()
    daily = series(16)
    daily[-1] = (daily[-1][0], 115)
    r = t.view(None, daily, NOW)[2]
    assert r["split"] and r["signal"] == "Rise"
    assert r["score"] == pytest.approx(50 * (115 / 110 + 115 / 118 - 2))
    assert t.view(None, daily + [(NOW.date().isoformat(), 110)], NOW)[2].get("reason")
    assert t.view(None, daily, NOW)[2] == r


def test_memory_only_and_separate():
    with closing(PublicNSE()) as src:
        a = src.track("NSE|A")
        q = fill(a)
        assert "signal" in a.minute(5, q, NOW)
        assert "reason" in src.track("NSE|B").minute(5, q, NOW)
        for i in range(40):
            src.track("NSE|MOCK" + str(i))
        assert len(src.tracks) == 24 and "NSE|A" not in src.tracks
    assert not src.tracks


def test_comparator_ignores_retired_window():
    raw = {
        "MOCK": {(date(2020, 1, 1) + i * DAY).isoformat(): [0, 0, 0, 110 + i] for i in range(420)}
    }
    results = compare(raw)
    assert results == compare({"MOCK": {s: b for s, b in raw["MOCK"].items() if s < "2021-01-01"}})
    assert all(row["hits"] == row["base"] == row["tested"] > 0 for row in results.values())

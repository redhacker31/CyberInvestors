"""Regression cases from the v3.2 audit. No database server or provider needed."""

import io
import os
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from apps.outlook.journal import Journal
from apps.private.service import Desk, import_daily
from deploy.bootstrap import setup
from nifds.connectors.nse import actions, adjusted
from nifds.connectors.sequence import ReplayFeed
from nifds.domain.paper import command, fill, guards, initial, reconcile
from nifds.research.direction import reference_features


@pytest.mark.parametrize("status", ["PAUSED", "KILLED"])
def test_guarded_flatten_only(status):
    data = {"candles": {f"2026-01-14T10:{i:02}": {"SIM.A": [11000] * 5} for i in range(20)}}
    state = initial()
    fill(state, "SIM.A", "BUY", 10, 10000, "t", 19)
    state.update(status=status, peak=12_000_000)
    assert "DRAWDOWN" in guards(state)
    with pytest.raises(ValueError):
        command(state, data, "LIQUIDATE", {"version": 1})
    state["stale"] = True
    with pytest.raises(ValueError):
        command(state, data, "LIQUIDATE", {"version": 1, "confirm": True})
    state["stale"] = False
    out = command(state, data, "LIQUIDATE", {"version": 1, "confirm": True})
    assert out["status"] == status and not out["holdings"] and reconcile(out)
    assert [f["side"] for f in out["fills"]] == ["BUY", "SELL"]
    assert out["fills"][-1]["price"] == 11000 and out["index"] == 16
    new = command(out, data, "RESET", {"version": 2, "confirm": True})
    assert new["status"] == "PAUSED" and not new["fills"] and not guards(new)


def test_journal_exact_target_immutable_and_idempotent(tmp_path):
    journal = Journal(tmp_path, "NSE")
    origin = datetime(2026, 1, 14, 5, tzinfo=UTC)
    due = origin + timedelta(minutes=5)
    row = dict(
        signal="Rise",
        issued=origin.isoformat(),
        asof=origin.isoformat(),
        origin_hash="x",
        price=100,
        unit="min",
        h=5,
        due=due.isoformat(),
        percent=[70, 20, 10],
        neutral_pct=0.05,
    )

    def poll(rows, bars, now):
        return journal.process("A", rows, bars, [], now)[0]

    assert poll([row], [(due, 101)], origin)["scored"] == 0
    assert poll([row], [(due + timedelta(minutes=1), 102)], due)["scored"] == 0
    score = poll([row], [(due, 101)], due)
    assert score["total"] == score["hits"] == score["scored"] == 1
    assert score["brier"] == pytest.approx(0.14)
    assert poll([row], [(due, 90)], due) == score
    with pytest.raises(ValueError):
        poll([dict(row, origin_hash="changed")], [], due)
    with closing(sqlite3.connect(journal.path)) as db, db, pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM calls")


def test_monthly_journal_skips_action_and_scores_matured_close(tmp_path):
    journal = Journal(tmp_path, "CSV")
    now = datetime(2026, 2, 2, 12, tzinfo=UTC)
    due = date(2026, 2, 1)
    row = dict(
        signal="Fall",
        issued="2026-01-01T12:00:00+00:00",
        asof="2026-01-01",
        origin_hash="x",
        price=100,
        unit="mo",
        h=1,
        due=due.isoformat(),
        percent=[10, 20, 70],
        neutral_pct=0.5,
    )
    bars = [(now.date(), 98)]
    assert journal.process("A", [row], [], bars, now)[0]["hits"] == 1
    assert (
        journal.process("B", [row], [], adjusted(bars, {due: 2}, now.date()), now)[0]["scored"] == 0
    )


def test_action_as_of_and_genuine_crash(tmp_path):
    path = tmp_path / "actions.csv"
    path.write_text("symbol,ex_date,new_shares_per_old\nINFY,2026-01-14,2\n")
    changes = actions(path)["NSE|INFY"]
    ex = date(2026, 1, 14)
    bars = [(ex - timedelta(days=i), 200) for i in range(60, 0, -1)] + [(ex, 100)]
    assert adjusted(bars, changes, ex - timedelta(days=1))[0][1] == 200
    assert adjusted(bars, changes, ex)[0][1] == 100
    assert reference_features(bars, True) is None
    reviewed = adjusted(bars, {ex: 1}, ex)
    assert reviewed[0][1] == 200 and reference_features(reviewed, True)


def test_import_caps_and_log_failures(tmp_path):
    for count, size in [(13, 1), (1, 8 * 1024**2 + 1)]:
        buf = io.BytesIO()
        with ZipFile(buf, "w", compression=ZIP_DEFLATED) as z:
            for i in range(count):
                z.writestr(f"{i}.csv", b"x" * size)
        with pytest.raises(ValueError):
            import_daily(buf.getvalue())
    desk = Desk(tmp_path)
    (tmp_path / "evidence.jsonl").mkdir()
    part = tmp_path / "archive-22A.part"
    part.write_bytes(b"partial")
    desk.purge()
    assert not part.exists() and desk.incidents[0][1] == "evidence"


def test_rejected_packet_does_not_poison_replay():
    feed = ReplayFeed("SIM.A", datetime.now(UTC))
    assert not feed.push(10**40, object())
    assert feed.required == 0


def test_private_env_and_repeatable_pins(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    calls = []

    def inspect(argv, **kwargs):
        calls.append(argv)
        return "Digest: sha256:" + "a" * 64

    monkeypatch.setattr("deploy.bootstrap.subprocess.check_output", inspect)
    setup(path, pin=True)
    before = path.read_bytes()
    setup(path, pin=True)
    assert path.read_bytes() == before and len(calls) == 3
    if os.name != "nt":
        assert path.stat().st_mode & 0o077 == 0
    path.write_text("API_PASSWORD= \nPOSTGRES_PASSWORD=z\n")
    with pytest.raises(ValueError):
        setup(path)

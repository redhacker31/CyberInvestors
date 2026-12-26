"""Offline NSE CM01 and authorised CSV checks. All inputs are fictional."""

import gzip
import json
import shutil
import struct
import subprocess
from datetime import timedelta
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import pytest

from apps.outlook import __main__ as app
from apps.outlook.demo import CLOCK, Demo
from apps.outlook.service import Board
from nifds.connectors import nse_sftp
from nifds.connectors.nse import Source, instrument
from nifds.connectors.nse_cm import EPOCH, TOKENS, decode, folder, masters, packets, securities
from nifds.connectors.nse_sftp import Downloader
from nifds.connectors.private import Unavailable

DAY = CLOCK.date()
ROOT = "CM01/DATA/January142026"
STOCK = "NSE|SAMPLE"
NIFTY, BANK = TOKENS.values()
HEADER = "symbol,interval,timestamp,close\n"
BAR = "SAMPLE,1m,2026-01-14T11:45:00+05:30,54.30\n"
TRADE = "SAMPLE,tick,2026-01-14T11:45:06+05:30,54.41\n"


def packet(tr, body, stamp=CLOCK):
    return struct.pack("<hiH", tr, int((stamp - EPOCH).total_seconds()), 8 + len(body)) + body


def master(symbol=b"SAMPLE", token=123, series=b"EQ"):
    body = bytearray(133)
    struct.pack_into("<i10s2s", body, 0, token, symbol, series)
    struct.pack_into("<25s", body, 62, b"Example company")
    return packet(7, body, CLOCK - timedelta(days=1))


def stock(stamp=CLOCK, volume=52):
    body = bytearray(100)
    struct.pack_into("<iiqiqiq", body, 0, 123, 5425, 50, 5400, 40, 5470, 6000000000)
    struct.pack_into(
        "<iiiiiiiiiqiqi",
        body,
        40,
        5500,
        5200,
        5600,
        5300,
        5400,
        5500,
        5200,
        5400,
        5430,
        volume,
        0,
        0,
        0,
    )
    return packet(5, body, stamp)


def index(i, stamp=CLOCK):
    return packet(
        8, struct.pack("<11i", i, 2400, 2490, 2600, 2200, 1, 2600, 2200, 2400, 2540 + i, 0), stamp
    )


def make_tree(root):
    data = root / ROOT
    data.mkdir(parents=True, exist_ok=True)
    (data / "1.mkt.gz").write_bytes(gzip.compress(stock()))
    (data / "1.ind.gz").write_bytes(gzip.compress(index(0) + index(4) + index(5)))
    path = root / masters(DAY)[1]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(master() + master(b"OTHER", 321, b"BE"))
    return data


def test_packed_format_aliases_and_clock():
    assert folder(DAY.replace(day=4)) == "January042026"
    assert instrument("Bank Nifty") == instrument("nifty bank") == BANK
    assert instrument("NIFTY 50") == instrument("Nifty50") == NIFTY
    assert instrument("M&M") == "NSE|M&M"
    assert len(stock()) == 108 and len(index(0)) == 52 and len(master()) == 141
    mapping, names = securities(master())
    assert names[STOCK] == "Example company"
    assert list(decode(stock(), False, mapping, DAY, CLOCK)) == [
        (STOCK, CLOCK.replace(second=0).isoformat(), 5430)
    ]
    assert not decode(stock(volume=0), False, mapping, DAY, CLOCK)
    assert not decode(packet(3, b"preopen"), False, mapping, DAY, CLOCK)
    assert not decode(stock(CLOCK.replace(hour=16)), False, mapping, DAY, CLOCK.replace(hour=17))
    assert not decode(stock(), False, {}, DAY, CLOCK)
    with pytest.raises(Unavailable):
        securities(master() + master(b"OTHER"))
    with pytest.raises(Unavailable):
        securities(master() + master(token=543))
    with pytest.raises(Unavailable):
        decode(index(0) + index(0), True, {}, DAY, CLOCK)
    with pytest.raises(Unavailable):
        decode(index(0), False, {}, DAY, CLOCK)
    with pytest.raises(Unavailable):
        decode(index(0), True, {}, DAY, CLOCK - timedelta(seconds=1))
    with pytest.raises(Unavailable):
        decode(index(0), True, {}, DAY + timedelta(days=1), CLOCK)
    for bad in [b"", b"\0" * 8, index(0)[:-1], index(0) + b"\0"]:
        with pytest.raises(Unavailable):
            list(packets(bad))


def test_today_reopen_recovery_and_rollover(tmp_path):
    data = make_tree(tmp_path)
    original = (data / "1.ind.gz").read_bytes()
    (data / "1.ind.gz").write_bytes(original[:-5])
    source = Source(tmp_path, clock=lambda: CLOCK)
    assert source.snapshots.issue
    assert source.current(NIFTY) == []
    assert source.current(STOCK) == [(CLOCK.replace(second=0), 54.30)]
    assert source.directory("example")[0]["key"] == STOCK
    assert not source.search("OTHER")
    (data / "1.ind.gz").write_bytes(original)
    source.refresh()
    assert not source.snapshots.issue
    assert source.current(NIFTY)[0][1] == 25.40
    assert source.current(BANK)[0][1] == 25.44
    assert source.market() == "NORMAL_OPEN"
    assert not source.view([NIFTY], True)["ticks"]
    # A second packet for the same symbol and minute cannot replace the first.
    (data / "2.ind.gz").write_bytes(gzip.compress(index(0)))
    source.refresh()
    assert source.snapshots.issue
    source = Source(tmp_path, clock=lambda: CLOCK + timedelta(days=1))
    assert source.market() == "WAITING_FOR_FEED" and not source.current(NIFTY)
    assert source.historical(STOCK, DAY, False) == [(CLOCK.replace(second=0), 54.30)]
    source.clock = lambda: CLOCK.replace(hour=16)
    assert source.market() == "NORMAL_CLOSE"


def test_csv_expiry_revision_and_no_order_routing(tmp_path):
    src = Source(tmp_path, clock=lambda: CLOCK)
    assert src.market() == "WAITING_FOR_FEED"
    assert "feed.csv" in src.view([BANK], False)["info"]
    for key in ["NSE|../symbol", ["key"], "NSE_EQ|INE002A01018", None]:
        with pytest.raises(Unavailable):
            src.identity(key)
    path = tmp_path / "feed.csv"
    path.write_text(HEADER + BAR + TRADE)
    src.refresh()
    assert src.search("sample")[0]["key"] == STOCK
    assert src.view([STOCK], True)["ticks"][STOCK]["price"] == 54.41
    assert src.view([STOCK], False)["ticks"] == {}
    board = Board(src)
    result = board.query(STOCK)
    assert result["fresh"] and result["chart"][-1][1] == 54.30
    assert all("reason" in row for row in result["rows"])
    src.clock = lambda: CLOCK + timedelta(seconds=8)
    assert src.view([STOCK], True)["ticks"] == {}
    src.clock = lambda: CLOCK + timedelta(seconds=67)
    assert not board.query(STOCK)["fresh"]


@pytest.mark.parametrize(
    "line",
    [
        BAR.replace("+05:30", ""),
        BAR.replace("11:45", "11:46"),
        BAR.replace("11:45", "09:15"),
        BAR.replace("54.30", "NaN"),
        BAR.replace("54.30", "-1"),
        BAR + BAR.replace("54.30", "54.31"),
        BAR.replace("SAMPLE", "../SAMPLE"),
        TRADE.replace("11:45", "11:46"),
        "SAMPLE,1d,2026-01-15,55\n",
        "bad\n",
    ],
)
def test_reject_partial_or_future_csv(tmp_path, line):
    (tmp_path / "feed.csv").write_text(HEADER + line)
    src = Source(tmp_path, clock=lambda: CLOCK)
    assert src.feed.issue and not src.current(STOCK)
    assert src.market() == "WAITING_FOR_FEED"


def test_three_instruments_all_horizons_from_csv(tmp_path):
    src = Source(tmp_path, clock=lambda: CLOCK)
    board = Board(src)
    assert not board.query(NIFTY)["fresh"]
    demo = Demo()
    with (tmp_path / "history.csv").open("w") as past, (tmp_path / "feed.csv").open("w") as feed:
        past.write(HEADER)
        feed.write(HEADER)
        for symbol in ("NIFTY50", "BANKNIFTY", "SAMPLE"):
            key = instrument(symbol)
            for daily, kind in [(True, "1d"), (False, "1m")]:
                for t, p in demo.historical(key, DAY - timedelta(days=1), daily):
                    past.write(f"{symbol},{kind},{t.isoformat()},{p}\n")
            for t, p in demo.current(key):
                feed.write(f"{symbol},1m,{t.isoformat()},{p}\n")
    src.refresh()
    for key in (NIFTY, BANK, STOCK):
        result = board.query(key)
        assert result["fresh"] and not result["demo"]
        assert [r["h"] for r in result["rows"]] == [5, 15, 1, 2, 3]
        assert all(sum(r["percent"]) == 100 for r in result["rows"])
        assert all(r["asof"] == CLOCK.replace(second=0).isoformat() for r in result["rows"])
    (tmp_path / "history.csv").write_text(HEADER + "SAMPLE,1d,2026-01-14,33\n")
    src.refresh()
    assert src.history.issue
    assert all("reason" in r for r in board.query(BANK)["rows"])


def test_launch_with_broker_disabled(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("NSE must never access the Upstox provider or token")

    monkeypatch.setattr(app, "LiveQuotes", forbidden)
    monkeypatch.setattr(app, "connect", forbidden)
    make_tree(tmp_path)
    source = Source(tmp_path, clock=lambda: CLOCK)
    with app.serve(source) as server:
        addr = urlsplit(server.address)
        headers = {"Origin": f"http://{addr.netloc}", "X-Session": addr.fragment}
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def post(url, **args):
            conn = HTTPConnection(addr.hostname, addr.port, timeout=3)
            conn.request("POST", url, json.dumps(args), headers)
            response = conn.getresponse()
            result = json.loads(response.read())
            conn.close()
            return response.status, result

        try:
            assert post("/setup")[1]["nse"]
            assert post("/search", query="example")[1]["matches"][0]["key"] == STOCK
            assert post("/quotes", keys=[NIFTY])[1]["state"] == "snapshot"
            assert post("/forecast", key=BANK)[1]["chart"][-1][1] == 25.44
            assert post("/forecast", key=STOCK)[1]["chart"][-1][1] == 54.30
            assert post("/orders")[0] == 400
        finally:
            server.shutdown()
            thread.join(2)


def test_restricted_sftp_command_and_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(nse_sftp, "client", lambda: "sftp")
    for user in ["-oProxyCommand=foo", "host@other", "user\nmore", "", r"C:\x"]:
        with pytest.raises(Unavailable):
            Downloader(tmp_path, user, lambda: CLOCK)
    link = Downloader(tmp_path, "subscriber", lambda: CLOCK, server=2)
    assert "6010" in link.command and "-oStrictHostKeyChecking=yes" in link.command
    assert link.command[-1] == "subscriber@snapshotsftp2.nseindia.com"

    def fake(*args, **kwargs):
        return subprocess.CompletedProcess(
            args, 1, b"", b"Permission denied (publickey) private-info"
        )

    monkeypatch.setattr(subprocess, "run", fake)
    link.run()
    assert "paused" in link.info and "private-info" not in link.info
    monkeypatch.setattr(nse_sftp, "client", lambda: None)
    with pytest.raises(Unavailable, match="OpenSSH"):
        Downloader(tmp_path, "subscriber", lambda: CLOCK)


@pytest.mark.skipif(
    not shutil.which("sftp") or not Path("/usr/lib/openssh/sftp-server").exists(),
    reason="OpenSSH local test server unavailable",
)
def test_real_sftp_client_and_local_server(tmp_path):
    # OpenSSH -D runs a local SFTP process through pipes, without any IP connection.
    remote = tmp_path / "remote"
    local = tmp_path / "local"
    data = make_tree(remote)
    (data / "unexpected.csv").write_bytes(b"ignore")
    src = Source(local, "fixture", clock=lambda: CLOCK)
    link = src.link
    link.command[-1:] = ["-D", "/usr/lib/openssh/sftp-server", "fixture@localhost"]
    original = link.batch

    def batch(directory, commands):
        expanded = [line.replace("/CM01/", str(remote) + "/CM01/") for line in commands]
        return [line.removeprefix(str(remote)) for line in original(directory, expanded)]

    link.batch = batch
    assert not link.pull(CLOCK)
    assert not link.pull(CLOCK)
    src.refresh()
    assert src.current(NIFTY)[0][1] == 25.40
    assert src.current(BANK)[0][1] == 25.44
    assert src.current(STOCK)[0][1] == 54.30
    assert not (link.root / ROOT / "unexpected.csv").exists()

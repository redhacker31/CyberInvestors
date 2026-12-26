"""Test a fresh Windows extraction with throwaway accounts. Record only generic diagnostics."""

import argparse
import json
import platform
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from apps.desktop.store import Store
from apps.private.__main__ import serve
from apps.private.service import Desk
from deploy.install_windows import ROOT, verify
from deploy.paper_backup import backup, recover
from nifds.connectors.sequence import ReplayFeed
from nifds.domain.paper import reconcile
from nifds.research.replay import parse, synthetic_csv
from nifds.research.workload import at_minute, p95, reference_session, score_batch


def loopback_only(event, args):
    if event == "socket.connect" and args[1][0] != "127.0.0.1":
        raise PermissionError("The self-check allows only local connections")


def gap_check():
    sample = parse(synthetic_csv(minutes=20))[:20]
    feed = ReplayFeed(sample[0].symbol, sample[0].end)
    if not feed.push(1, sample[0]) or feed.push(3, sample[2]):
        raise RuntimeError("Gap not detected")
    clock = sample[-1].end + timedelta(seconds=3)

    def data(offset):
        return feed.ready(
            clock, quote=clock - timedelta(seconds=offset), heartbeat=clock, opened=True
        )[1]

    if data(0) or not feed.rebuild(sample) or data(11) or not data(0):
        raise RuntimeError("Invalid quote after recovery")


@contextmanager
def stage(report, name):
    entry = {"check": name, "result": "FAILED"}
    report["checks"].append(entry)
    start = time.monotonic()
    try:
        yield
        entry["result"] = "PASS"
    finally:
        entry["milliseconds"] = round(1000 * (time.monotonic() - start), 1)
        print(entry["result"], name, entry["milliseconds"], "ms", flush=True)


def request(port, path, method="GET", headers=None, body=None, expected=200):
    c = HTTPConnection("127.0.0.1", port, timeout=90)
    try:
        c.request(method, path, body=body, headers=headers or {})
        response = c.getresponse()
        if response.status != expected:
            raise RuntimeError(f"Unexpected HTTP status {response.status} at {path}")
        return response.read()
    finally:
        c.close()


def short_probe(port, study):
    """60 synthetic minutes at accelerated speed, isolated from the real account."""
    bars = reference_session()
    anchors = sorted({b.end for b in bars})[15:-15]
    models = study["runs"]

    def fetch_sample():
        return request(port, "/study", headers={"Accept-Encoding": "gzip"})

    reference = sha256(fetch_sample()).digest()

    def reads():
        samples = []
        for _ in range(5):
            start = time.monotonic()
            received = fetch_sample()
            samples.append(time.monotonic() - start)
            if sha256(received).digest() != reference:
                raise RuntimeError("Cached study contents changed")
        return samples

    batch = []
    count = 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        tasks = [pool.submit(reads) for _ in range(5)]
        for at in anchors:
            start = time.monotonic()
            rows = at_minute(bars, at)
            count += len(score_batch(rows, models))
            batch.append(time.monotonic() - start)
        samples = [v for task in tasks for v in task.result()]
    if (count, len(batch), len(samples)) != (2400, 60, 25):
        raise RuntimeError("Incomplete local measurement")
    reads95 = p95(samples)
    forecasts95 = p95(batch)
    result = dict(
        accelerated_minutes=len(batch),
        forecasts=count,
        read_count=len(samples),
        batch_p95_ms=forecasts95,
        study_read_p95_ms=reads95,
        timing="WITHIN_SHORT_TEST_TARGETS" if reads95 <= 300 and forecasts95 <= 2000 else "REVIEW",
    )
    print(
        "Desktop probe",
        count,
        "synthetic forecasts. 40-output batch p95",
        forecasts95,
        "ms. Local study p95",
        reads95,
        "ms.",
        result["timing"],
    )
    return result


def exercise(port, report):
    with stage(report, "Study and all 16 simulations"):
        study = json.loads(request(port, "/study"))
        cases = [account for group in study["tests"].values() for account in group.values()]
        if (
            not study["synthetic"]
            or len(study["runs"]) != 4
            or len(study["candles"]) != 150
            or len(cases) != 16
            or not all(reconcile(s) for s in cases)
        ):
            raise RuntimeError("Sample data or accounting mismatch")
        if not request(port, "/performance.js"):
            raise RuntimeError("Performance view missing")
    with stage(report, "Fresh account, version conflict and paper stop"):
        account = json.loads(request(port, "/account"))
        if account["status"] != "PAUSED" or account["fills"] or account["version"] != 1:
            raise RuntimeError("Expected a new disposable account")
        match = re.search(rb'name="session" content="([a-f0-9]{64})"', request(port, "/"))
        if not match:
            raise RuntimeError("Session unavailable")
        headers = {
            "Content-Type": "application/json",
            "Origin": f"http://127.0.0.1:{port}",
            "X-Session": match[1].decode(),
        }

        def action(verb, version, expected=200):
            payload = json.dumps(dict(action=verb, version=version, key="event15", cost=1))
            return json.loads(request(port, "/control", "POST", headers, payload, expected))

        action("CONFIG", 1)
        action("START", 1, 409)
        action("START", 2)
        action("STEP", 3)
        account = action("KILL", 4)
        action("STEP", 5, 409)
        if account["status"] != "KILLED" or len(account["fills"]) != 1 or not reconcile(account):
            raise RuntimeError("Unexpected paper stop state")
    with stage(report, "Journal replay"):
        result = json.loads(request(port, "/verify-ledger"))
        if result != dict(verified=True, status="KILLED", actions=4, fills=1, version=5):
            raise RuntimeError("The journal does not match the paper clock")
    with stage(report, "Accelerated desktop workload"):
        report["desktop_probe"] = short_probe(port, study)
    return study, account


def stream_check():
    from websockets.sync.client import connect

    from nifds.connectors.outlook import INDEX
    from nifds.connectors.stream import decode, message_type

    stamp = 1_800_000_000
    key = next(iter(INDEX))
    frame = message_type()(kind=1, now=stamp * 1000)
    data = frame.feeds.add(key=key).value.price
    data.ltp = 123.5
    data.cp = 125
    wire = frame.SerializeToString()
    if (
        not callable(connect)
        or decode(wire, {key}, stamp)[0][key]["price"] != 123.5
        or decode(wire, {key}, stamp + 11)[0]
    ):
        raise RuntimeError("Invalid stream decoding or expiry")


def check_nse():
    import gzip
    import struct

    from apps.outlook.demo import CLOCK
    from nifds.connectors.nse import Source
    from nifds.connectors.nse_cm import EPOCH, TOKENS, folder

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        data = root / "CM01/DATA" / folder(CLOCK.date())
        data.mkdir(parents=True)
        packet = struct.pack(
            "<hiH11i",
            8,
            int((CLOCK - EPOCH).total_seconds()),
            52,
            0,
            0,
            0,
            0,
            0,
            0,
            1250,
            1200,
            1220,
            1234,
            0,
        )
        (data / "1.ind.gz").write_bytes(gzip.compress(packet))
        source = Source(root, clock=lambda: CLOCK)
        if source.current(TOKENS[0]) != [(CLOCK.replace(second=0), 12.34)]:
            raise RuntimeError("NSE snapshot decoder failed")
        if source.market() != "NORMAL_OPEN":
            raise RuntimeError("NSE price failed freshness check")
        source.clock = lambda: CLOCK + timedelta(seconds=75)
        if source.market() == "NORMAL_OPEN":
            raise RuntimeError("Stale NSE price accepted")


def check_outlook():
    from apps.outlook.__main__ import serve as launch
    from apps.outlook.demo import EXAMPLES, Demo
    from nifds.connectors.outlook import INDEX

    with launch(Demo()) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = urlsplit(server.address)
            headers = {"Origin": "http://" + url.netloc, "X-Session": url.fragment}
            request(url.port, "/forecast", "POST", body=b"{}", expected=403)
            for key in [*INDEX, next(iter(EXAMPLES))]:
                raw = request(
                    url.port, "/forecast", "POST", headers, json.dumps(dict(key=key)).encode()
                )
                data = json.loads(raw)
                if not data["demo"] or data["key"] != key or url.fragment.encode() in raw:
                    raise RuntimeError("Invalid forecast session")
                rows = data["rows"]
                if [(r["h"], r["unit"]) for r in rows] != [
                    (5, "min"),
                    (15, "min"),
                    (1, "mo"),
                    (2, "mo"),
                    (3, "mo"),
                ]:
                    raise RuntimeError("Incomplete horizons")
                for row in rows:
                    if (
                        len(row["percent"]) != 3
                        or sum(row["percent"]) != 100
                        or min(row["percent"]) < 0
                    ):
                        raise RuntimeError("Invalid forecast output")
        finally:
            server.shutdown()
            worker.join()


def check_terminal():
    from apps.terminal.__main__ import serve as launch
    from apps.terminal.engine import Workstation

    with (
        tempfile.TemporaryDirectory() as tmp,
        closing(Workstation(Path(tmp), Path(tmp) / "NSE", Path(tmp) / "account.sqlite3")) as engine,
        launch(engine) as server,
    ):
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = urlsplit(server.address)
            headers = {"Origin": "http://" + url.netloc, "X-Session": url.fragment}
            request(url.port, "/api/setup", "POST", body=b"{}", expected=403)
            setup = json.loads(request(url.port, "/api/setup", "POST", headers, b"{}"))
            for path in ("/", "/workspace.js", "/charts.js", "/terminal.css"):
                if not request(url.port, path):
                    raise RuntimeError("Missing workstation asset")
            body = json.dumps(
                dict(key=setup["watch"][0]["key"], generation=setup["generation"])
            ).encode()
            result = json.loads(request(url.port, "/api/forecast", "POST", headers, body))
            if len(result["rows"]) != 5 or not result["demo"] or not result["minutes"]:
                raise RuntimeError("Workstation validation failed")
        finally:
            server.shutdown()
            worker.join()


def check_public_outlook():
    from datetime import timedelta

    from nifds.research.public_outlook import IST, Track

    now = datetime(2026, 1, 14, 11, 15, tzinfo=IST)
    ref = now - timedelta(minutes=1)
    for sign, label in [(1, "Rise"), (-1, "Fall"), (0, "Flat")]:
        track = Track()
        for i in range(7):
            at = ref - timedelta(minutes=6 - i)
            track.observe(at, 150 + sign * i, at + timedelta(minutes=1))
        quote = {"asof": ref.isoformat(), "last": 150 + sign * 6}
        daily = [
            [(now.date() - timedelta(days=60 - i)).isoformat(), 100 + sign * i] for i in range(60)
        ]
        rows = track.view(quote, daily, now)
        if len(rows) != 5 or any(r.get("signal") != label for r in rows):
            raise RuntimeError("NSE public rule check failed")
        if any(r.get("signal") for r in track.view(quote, daily, now + timedelta(minutes=3))[:2]):
            raise RuntimeError("Expired public estimate")


def check_fyers():
    from nifds.connectors.fyers import SDK_HASH, bars, ticker
    from nifds.connectors.outlook import INDEX
    from nifds.connectors.private import IST

    if sha256((ROOT / "runtime" / "fyers-web-1.3.0.js").read_bytes()).hexdigest() != SDK_HASH:
        raise RuntimeError("Unexpected FYERS library")
    now = datetime(2026, 1, 14, 10, 10, tzinfo=IST)
    t = int(now.timestamp())
    rows = bars(
        {"candles": [[t - 60, 10, 12, 9, 11, 100], [t, 10, 12, 9, 12, 101]]},
        now.date(),
        now.date(),
        False,
        now,
    )
    if rows != [(now, 11)] or len({ticker(k) for k in [*INDEX, "NSE|SAMPLE"]}) != 3:
        raise RuntimeError("FYERS closed-candle check failed")


def run(folder, report):
    with stage(report, "Package integrity"):
        files = verify(folder)
        revision = (folder / "REVISION.txt").read_text("ascii").strip()
        if not re.fullmatch("[0-9a-f]{40}", revision):
            raise RuntimeError("Invalid release ID")
        report.update(files=len(files), revision=revision)
    with stage(report, "FYERS Web SDK and completed-minute filter"):
        check_fyers()
    with stage(report, "Integrated workspace, local session and chart"):
        check_terminal()
    with stage(report, "NSE Direct five-window estimates and expiry on synthetic data"):
        check_public_outlook()
    with stage(report, "NSE CM01 interval and expiry on synthetic data"):
        check_nse()
    with stage(report, "Stream decoder and stale price rejection"):
        stream_check()
    with stage(report, "Five horizons on two synthetic indices and one equity"):
        check_outlook()
    with stage(report, "Sequence gap, stale price and recovery"):
        gap_check()
    with tempfile.TemporaryDirectory(prefix="CYBERINVESTORS check ") as directory:
        scratch = Path(directory)
        with serve(Desk(scratch)) as desk:
            thread = Thread(target=desk.serve_forever, daemon=True)
            thread.start()
            try:
                with stage(report, "Offline startup and private session"):
                    local = urlsplit(desk.address)
                    headers = {"Origin": "http://" + local.netloc, "X-Desk": local.fragment}
                    request(local.port, "/state", "POST", expected=403)
                    status = json.loads(request(local.port, "/state", "POST", headers))
                    if status["provider"] or status["status"]["rss"] != "OFF":
                        raise RuntimeError("Unexpected feed on startup")
                    demo = urlsplit(
                        json.loads(request(local.port, "/simulator", "POST", headers))["address"]
                    )
                study, account = exercise(demo.port, report)
            finally:
                desk.shutdown()
                thread.join()
        path = scratch / "simulator.sqlite3"
        with stage(report, "Stop state after reopening"):
            if Store(path, study).get() != account:
                raise RuntimeError("Restart changed the stopped account")
        if sys.platform == "win32":
            with stage(report, "Windows profile protection for a disposable token"):
                import secrets

                from apps.outlook.connect import recall, remember

                credential = scratch / "check.dpapi"
                dummy = secrets.token_urlsafe(36)
                remember(credential, dummy)
                if dummy.encode() in credential.read_bytes() or recall(credential) != dummy:
                    raise RuntimeError("Windows token protection failed")
            with stage(report, "Windows encryption and isolated restore"):
                archive = backup(path, "private", scratch)
                copy, info, status = recover(archive, scratch)
                if (
                    status != "KILLED"
                    or info["version"] != account["version"]
                    or Store(copy, study).get() != account
                ):
                    raise RuntimeError("Backup and restored state differ")
        else:
            report["checks"].append(
                dict(check="Windows encryption and isolated restore", result="NOT_RUN")
            )


def check(folder, save=False):
    report = dict(
        utc=datetime.now(UTC).isoformat(),
        system=platform.system(),
        python=platform.python_version(),
        scope="disposable offline desktop",
        checks=[],
        outcome="FAILED",
    )
    try:
        run(folder, report)
        report["outcome"] = "PASS" if sys.platform == "win32" else "PASS_LOCAL_ONLY"
    except Exception as error:
        # Do not put paths, request headers, local addresses or exception messages in the file.
        report["error_type"] = type(error).__name__
        raise
    finally:
        if save:
            root = folder / "artifacts" / "checks"
            root.mkdir(exist_ok=True, parents=True)
            name = datetime.now(UTC).strftime("desktop-%Y%m%dT%H%M%S%fZ.json")
            with (root / name).open("x", encoding="utf8") as stream:
                json.dump(report, stream, indent=2)
            print("Local check report saved in artifacts/checks", name)
    print(report["outcome"], "Disposable simulator closed. Your own accounts were untouched.")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true")
    sys.addaudithook(loopback_only)
    check(ROOT, parser.parse_args().report)

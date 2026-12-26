"""Small local load probe. Requires the disposable browser test server and a separate worker."""

import json
import multiprocessing
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx

from checks.basket import distribution, passage
from nifds.config import Settings
from nifds.db import connect
from nifds.manage import issue_token
from nifds.research.protocol import template
from nifds.research.study import study
from nifds.research.workload import at_minute, p95, reference_session, score_batch

URL = "http://127.0.0.1:18134"


def client(role):
    with connect(Settings()) as db:
        token = issue_token(db, role)
    return httpx.Client(
        base_url=URL, headers={"Authorization": "Bearer " + token}, trust_env=False, timeout=10
    )


def reads(c):
    samples = []
    begin = time.perf_counter()
    with c:
        cached = []
        for _ in range(5):
            for path in (
                "system/status",
                "paper/account",
                "models",
                "market/context?universe=SIM&as_of=2026-12-09T04:20:03Z",
            ):
                start = time.perf_counter()
                c.get("/v2/" + path).raise_for_status()
                samples.append(time.perf_counter() - start)
            start = time.perf_counter()
            response = c.get("/terminal/study").raise_for_status()
            cached.append(time.perf_counter() - start)
            if response.headers.get("content-encoding") != "gzip" or not response.content:
                raise RuntimeError("Study response missing or uncompressed")
    return samples, cached, begin, time.perf_counter()


def dashboards(channel):
    # Keep the five HTTP clients together but independent of the CPU-bound replay.
    with channel, ThreadPoolExecutor(5) as pool:
        clients = [client("viewer") for _ in range(5)]
        try:
            channel.send("ready")
            if channel.recv() == "start":
                channel.send(list(pool.map(reads, clients)))
        finally:
            for c in clients:
                c.close()


@contextmanager
def dashboard_probe():
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    process = ctx.Process(target=dashboards, args=(child,))
    process.start()
    child.close()
    try:
        if not parent.poll(45) or parent.recv() != "ready":
            raise RuntimeError("Dashboard probe failed to initialize")
        yield parent
    finally:
        parent.close()
        process.join(timeout=5)
        if process.is_alive():
            process.terminate()
            process.join()


if __name__ == "__main__":
    if os.environ.get("DISPOSABLE_REPLAY") != "yes":
        raise SystemExit("Use disposable test data")
    models = study()["runs"]
    bars = reference_session()
    anchors = sorted({b.end for b in bars})[15:-15]
    with dashboard_probe() as probe, client("researcher") as owner:
        path = (
            owner.post(
                "/v2/research/runs",
                json=template(horizons=(5, 15, 30, 60)),
                headers={"Idempotency-Key": str(uuid4())},
            )
            .raise_for_status()
            .headers["Location"]
        )
        for _ in range(100):
            if owner.get(path).raise_for_status().json()["status"] == "RUNNING":
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("No concurrent research worker")
        start = time.perf_counter()
        with (
            TemporaryDirectory() as scratch,
            closing(sqlite3.connect(Path(scratch) / "sim.db")) as db,
        ):
            db.execute(
                "CREATE TABLE forecast (at TEXT, symbol TEXT, h INTEGER, payload TEXT, PRIMARY KEY(at,symbol,h))"
            )
            probe.send("start")
            replay_start = time.perf_counter()
            batch, features, inference, persisted = [], [], [], []
            for at in anchors:
                before = time.perf_counter()
                rows = at_minute(bars, at)
                prepared = time.perf_counter()
                outputs = score_batch(rows, models)
                end = time.perf_counter()
                with db:
                    db.executemany(
                        "INSERT INTO forecast VALUES(?,?,?,?)",
                        [
                            (at.isoformat(), symbol, h, json.dumps(result, allow_nan=False))
                            for (symbol, h), result in outputs.items()
                        ],
                    )
                persisted.append(time.perf_counter() - before)
                features.append(prepared - before)
                inference.append(end - prepared)
                batch.append(end - before)
            replay_end = time.perf_counter()
            extraction = []
            for _ in range(100):
                before = time.perf_counter()
                passage()
                extraction.append(time.perf_counter() - before)
            if not probe.poll(60):
                raise RuntimeError("Dashboard probe timed out")
            results = probe.recv()
            overlap = owner.get(path).raise_for_status().json()["status"] == "RUNNING"
            if not overlap:
                raise RuntimeError("Research worker did not overlap the full probe")
            readings = [value for regular, _, _, _ in results for value in regular]
            cached = [value for _, studies, _, _ in results for value in studies]
            if (len(results), len(readings), len(cached)) != (5, 100, 25):
                raise RuntimeError("Incomplete dashboard workload")
            shared_start = max(replay_start, *(record[2] for record in results))
            shared_end = min(replay_end, *(record[3] for record in results))
            if shared_end <= shared_start:
                raise RuntimeError("All five clients must overlap the local replay")
            print(
                "Five-client overlap with replay, ms", round(1000 * (shared_end - shared_start), 3)
            )
            counts = db.execute("SELECT count(*),count(distinct at) FROM forecast").fetchone()
            if counts != (2400, 60) or db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise RuntimeError("Incomplete workload")
            print(
                "Accelerated 60 minutes, 2400 persisted forecasts, batch with SQLite p95 ms",
                p95(persisted),
                "25 cached study reads p95 ms",
                p95(cached),
            )
            if p95(cached) > 300 or p95(persisted) > 2000:
                raise RuntimeError("Read or local persistence target missed")
        print(
            "5 clients, 100 reads, p95 ms",
            p95(readings),
            "minutes",
            len(batch),
            "20 stocks x 2 horizons, p95 ms including features",
            p95(batch),
            "features p95 ms",
            p95(features),
            "inference p95 ms",
            p95(inference),
            "worker still running at end of probe",
            overlap,
            "probe seconds",
            round(time.perf_counter() - start, 3),
        )
        print(
            "20 symbols / mixed API, full 40-batch and 2,000-word rule extraction p50/p95/p99 ms",
            distribution(readings),
            distribution(batch),
            distribution(extraction),
        )
        if p95(readings) > 1000 or p95(batch) > 2000 or p95(extraction) > 30000:
            raise RuntimeError("Local probe outside budget")
        for _ in range(120):
            if owner.get(path).raise_for_status().json()["status"] == "COMPLETED":
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("Worker did not complete")

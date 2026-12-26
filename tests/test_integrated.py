"""End-to-end cases against both restricted logins on a disposable PostgreSQL cluster."""

import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from jsonschema import validate
from starlette.websockets import WebSocketDisconnect
from test_backend import auth, check

from apps.api.main import create_app
from nifds.config import ROOT
from nifds.db import connect
from nifds.paper_store import consistent, read, replay
from nifds.research.protocol import canonical, template, valid
from nifds.worker import claim, finish, once

RUN = "/v2/research/runs"
PAPER = "/v2/paper/"
CONTROL = PAPER + "control"
STATE = "/terminal/state"
ADVANCE = "/terminal/advance"


def send(c, h, path, body, key=None):
    return c.post(path, headers=h | {"Idempotency-Key": key or str(uuid4())}, json=body)


def test_protocol_is_frozen():
    spec = template()
    config = spec["config"]
    assert valid(config, spec["config_sha256"])
    for field, value in [
        ("horizons_minutes", [1]),
        ("seed", 43),
        ("instrument_ids", []),
        ("splits", {}),
        ("model_family", "LSTM"),
    ]:
        other = config | {field: value}
        assert not valid(other, canonical(other))
    assert not valid(config, "0" * 64)


def test_boundaries(cfg, roles):
    api, worker = roles
    with connect(worker) as db:
        for table in ["paper_accounts", "api_tokens", "paper_fills"]:
            assert not db.execute(
                "SELECT has_table_privilege(%s,'SELECT,INSERT,UPDATE,DELETE') x",
                ("nifds." + table,),
            ).fetchone()["x"]
    with TestClient(create_app(api)) as c:
        for path in [
            RUN + "/" + str(uuid4()),
            PAPER + "orders",
            PAPER + "account",
            PAPER + "risk",
            STATE,
            "/terminal/study",
        ]:
            check(c.get(path), "Problem", 401)
        viewer = auth(cfg)
        check(send(c, viewer, RUN, template()), "Problem", 403)
        check(
            send(c, viewer, CONTROL, dict(action="START", expected_version=1, reason="review")),
            "Problem",
            403,
        )
        h = auth(cfg, "researcher")
        check(c.post(RUN, json=template(), headers=h), "Problem", 422)
        check(send(c, h, RUN, template() | dict(config_sha256="0" * 64)), "Problem", 422)


def test_leases_and_cancellation(cfg, roles):
    api, worker = roles
    with TestClient(create_app(api)) as c:
        h = auth(cfg, "researcher")
        for running in (False, True):
            r = check(send(c, h, RUN, template()), "ResearchRun", 202)
            url = RUN + "/" + r["id"]
            check(c.get(url + "/export", headers=h), "Problem", 409)
            if running:
                leased = claim(worker)
                assert claim(worker) is None
            check(send(c, h, url + "/cancel", {"expected_version": 9}), "Problem", 409)
            rec = check(
                send(c, h, url + "/cancel", {"expected_version": 2 if running else 1}),
                "ResearchRun",
                202,
            )
            if running:
                assert rec["status"] == "CANCEL_REQUESTED"
                finish(worker, leased, {"invalid": True})
            assert check(c.get(url, headers=h), "ResearchRun")["status"] == "CANCELLED"
        assert send(c, h, RUN, template()).status_code == 429
        h = auth(cfg, "owner")
        check(send(c, h, RUN, template()), "ResearchRun", 202)
        old = claim(worker)
        with connect(cfg) as db:
            db.execute(
                "UPDATE nifds.research_runs SET lease_expires_at=now()-interval '1 second' WHERE id=%s",
                (old["id"],),
            )
        assert claim(worker) is None
        finish(worker, old, {"invalid": True})
        result = check(c.get(RUN + "/" + str(old["id"]), headers=h), "ResearchRun")
        assert result["status"] == "FAILED" and result["failure_code"] == "LEASE_EXPIRED"


def test_rights_change_fences_worker(cfg, roles):
    api, worker = roles
    with TestClient(create_app(api)) as c:
        h = auth(cfg, "owner")
        r = check(send(c, h, RUN, template()), "ResearchRun", 202)
        job = claim(worker)
        with connect(cfg) as db:
            db.execute("UPDATE nifds.source_grants SET revoked_at=now() WHERE purpose='TRAIN'")
        try:
            finish(worker, job, {"invalid": True})
            check(send(c, h, RUN, template()), "Problem", 403)
            assert (
                check(c.get(RUN + "/" + r["id"], headers=h), "ResearchRun")["failure_code"]
                == "RIGHTS_DENIED"
            )
        finally:
            with connect(cfg) as db:
                db.execute("UPDATE nifds.source_grants SET revoked_at=NULL WHERE purpose='TRAIN'")


def test_train_compare_review_rollback(cfg, roles):
    api, worker = roles
    h = auth(cfg, "researcher")
    owner = auth(cfg, "owner")
    with TestClient(create_app(api)) as c:
        spec = c.get(
            "/terminal/protocol?minutes=5&minutes=15&minutes=30&minutes=60", headers=h
        ).json()
        assert spec == template(horizons=(5, 15, 30, 60))
        x = send(c, h, RUN, spec, "submission-a")
        r = check(x, "ResearchRun", 202)
        url = x.headers["Location"]
        assert url == RUN + "/" + r["id"]
        assert check(send(c, h, RUN, spec, "submission-a"), "ResearchRun", 202)["id"] == r["id"]
        assert (
            check(send(c, h, RUN, template(), "submission-a"), "Problem", 409)["code"]
            == "IDEMPOTENCY_CONFLICT"
        )
        assert once(worker)
        final = check(c.get(url, headers=h), "ResearchRun")
        assert final["status"] == "COMPLETED", final
        check(c.get(url + "/export", headers=auth(cfg, "researcher")), "Problem", 403)
        report = check(c.get(url + "/export", headers=owner), "Export")
        assert len(report["metrics"]) == 8 and "bundles" not in str(report)
        assert report["metrics"]["market60"]["diagnostic"]["n"] == 150
        assert not report["manifest"]["final_test_opened"]
        gate = report["manifest"]["decision_gate"]
        assert (
            not gate["eligible"]
            and not gate["economic_evidence"]
            and gate["status"] == "INCONCLUSIVE"
        )
        assert all(
            0 <= r["diagnostic"]["coverage_80"] <= 1 and r["diagnostic"]["reliability"]
            for r in report["metrics"].values()
        )
        assert len(report["manifest"]["split_exclusions"]) == 4
        with connect(cfg) as db:
            db.execute("UPDATE nifds.source_grants SET revoked_at=now() WHERE purpose='EXPORT'")
        try:
            check(c.get(url + "/export", headers=h), "Problem", 403)
        finally:
            with connect(cfg) as db:
                db.execute("UPDATE nifds.source_grants SET revoked_at=NULL WHERE purpose='EXPORT'")
        models = check(c.get("/v2/models", headers=h), "ModelPage")["items"]
        candidates = [m for m in models if m["deployment_scope"] == "research-sim-5"][:2]

        def review(model, champion=None, access=owner, status=200):
            return check(
                send(
                    c,
                    access,
                    "/v2/models/" + model["id"] + "/promote",
                    dict(
                        expected_version=model["version"],
                        expected_champion_id=champion,
                        evaluation_id=model["latest_evaluation_id"],
                        reason="Isolated test of registry change",
                    ),
                ),
                "Model" if status == 200 else "Problem",
                status,
            )

        review(candidates[0], access=h, status=403)
        review(candidates[0], status=409)
        review(next(m for m in models if m["deployment_scope"] == "research-sim-60"), status=422)
        # Controlled test-only approvals on a disposable cluster. The worker never approves synthetic runs.
        with connect(cfg) as db:
            for m in candidates:
                db.execute(
                    "UPDATE nifds.model_versions SET status='VALIDATED' WHERE id=%s", (m["id"],)
                )
                db.execute(
                    """UPDATE nifds.model_evaluations SET outcome='PASS',purpose='FINAL_TEST',
                    gate_results='{"approved":true,"compatible":true}' WHERE id=%s""",
                    (m["latest_evaluation_id"],),
                )
        a, b = candidates
        assert review(a)["status"] == "CHAMPION"
        review(b, status=409)
        assert review(b, a["id"])["status"] == "CHAMPION"
        assert review(a | {"version": 3}, b["id"])["version"] == 4


def test_paper_journal_and_recovery(cfg, roles):
    api, _ = roles
    h = auth(cfg, "owner")

    def change(c, op, v, who=h, status=200):
        return check(
            send(c, who, CONTROL, dict(action=op, expected_version=v, reason="Replay review")),
            "PaperAccount" if status == 200 else "Problem",
            status,
        )

    with TestClient(create_app(api)) as c:
        a = check(c.get(PAPER + "account", headers=h), "PaperAccount")
        assert a["control_state"] == "PAUSED"
        v = a["version"]
        conf = send(c, h, ADVANCE, dict(action="CONFIG", expected_version=v, cost=1))
        assert conf.status_code == 200, conf.text
        a = change(c, "START", v + 1)
        change(c, "PAUSE", v + 1, status=409)
        v = a["version"]
        for _ in range(55):
            body = dict(action="STEP", expected_version=v)
            res = send(c, h, ADVANCE, body, "iteration" + str(v))
            assert res.status_code == 200, res.text
            if res.json()["fills"]:
                assert send(c, h, ADVANCE, body, "iteration" + str(v)).json() == res.json()
                break
            v += 1
        assert res.json()["holdings"]
        issue_id = next(iter(res.json()["issues"].values()))
        check(c.get("/v2/forecasts/" + issue_id, headers=h), "Forecast")
        orders = check(c.get(PAPER + "orders?status=FILLED", headers=h), "PaperOrderPage")
        assert len(orders["items"]) == len(res.json()["fills"])
        check(c.get("/v2/forecasts/" + issue_id + "/export", headers=h), "Export")
        with connect(cfg) as db:
            audit = db.execute(
                """SELECT redacted_details FROM nifds.audit_events
                WHERE request_id=%s AND action='PAPER_STEP'""",
                (res.headers["X-Request-ID"],),
            ).fetchone()["redacted_details"]
            assert audit["issues"] == res.json()["issues"]
            assert len(audit["executions"]) == len(orders["items"])
            for trace in audit["executions"]:
                link = db.execute(
                    """SELECT d.forecast_id,s.lineage,o.arrival_at-o.submitted_at AS arrival,
                     p.filled_at-o.submitted_at AS elapsed
                     FROM nifds.paper_fills p JOIN nifds.paper_orders o ON p.order_id=o.id
                     JOIN nifds.decisions d ON d.id=o.decision_id JOIN nifds.forecasts f ON d.forecast_id=f.id
                     JOIN nifds.feature_snapshots s ON s.id=f.snapshot_id
                     WHERE p.id=%s AND o.id=%s AND d.id=%s""",
                    (trace["fill"], trace["order"], trace["decision"]),
                ).fetchone()
                assert str(link["forecast_id"]) in audit["issues"].values()
                assert "event" in link["lineage"] and link["lineage"]["disclosures"]
                assert trace["arrival_ms"] == 1000 * link["arrival"].total_seconds()
                assert trace["submitted_to_fill_ms"] == 1000 * link["elapsed"].total_seconds()
            assert not db.execute(
                "SELECT has_table_privilege('nifds_api','nifds.audit_events','UPDATE,DELETE') granted"
            ).fetchone()["granted"]
            # Simulate a previously accepted but unfilled order.
            pending = uuid4()
            db.execute(
                """INSERT INTO nifds.paper_orders (id,account_id,decision_id,instrument_id,side,order_type,quantity,status,submitted_at,arrival_at,simulation_config_sha256)
               SELECT %s,account_id,decision_id,instrument_id,side,order_type,quantity,'ACCEPTED',submitted_at,arrival_at,simulation_config_sha256
               FROM nifds.paper_orders WHERE id=%s""",
                (pending, orders["items"][0]["id"]),
            )
        a = change(c, "KILL", v + 1)
        cancelled = check(c.get(PAPER + "orders?status=CANCELLED", headers=h), "PaperOrderPage")
        assert cancelled["items"][0]["id"] == str(pending)
        assert a["positions"] and not a["entry_allowed"]
    with TestClient(create_app(api)) as c:
        a = check(c.get(PAPER + "account", headers=h), "PaperAccount")
        assert a["control_state"] == "KILLED"
        change(c, "RESUME", a["version"], auth(cfg, "operator"), 403)
        v = a["version"]
        assert send(c, h, ADVANCE, dict(action="STALE", expected_version=v)).status_code == 200
        assert check(c.get(PAPER + "risk", headers=h), "RiskReport")["shock_loss_inr"] is None
        change(c, "RESUME", v + 1, status=409)
        send(c, h, ADVANCE, dict(action="STALE", expected_version=v + 1))
        a = change(c, "RESUME", v + 2)
        assert a["entry_allowed"]
        with ThreadPoolExecutor(2) as pool:
            statuses = list(
                pool.map(
                    lambda i: (
                        send(
                            c, h, ADVANCE, dict(action="STEP", expected_version=a["version"])
                        ).status_code
                    ),
                    range(2),
                )
            )
        assert sorted(statuses) == [200, 409]
    with TestClient(create_app(api)) as c:
        a = check(c.get(PAPER + "account", headers=h), "PaperAccount")
        assert a["control_state"] == "PAUSED"
        v = change(c, "START", a["version"])["version"]
        result = None
        for _ in range(150):
            r = send(c, h, ADVANCE, dict(action="STEP", expected_version=v))
            assert r.status_code == 200, r.text
            v += 1
            result = r.json()
            if result["status"] == "PAUSED":
                break
        expected = replay()["tests"]["event15"][1]
        assert result["index"] == 149 and result["fills"] == expected["fills"]
        assert result["equity"] == expected["equity"] and not result["holdings"]
        assert result["peak"] == expected["peak"]
        items = check(c.get(PAPER + "orders", headers=h), "PaperOrderPage")["items"]
        assert any(o["side"] == "SELL" for o in items)
        with connect(cfg) as db:
            assert consistent(db, *read(db))
            from nifds.research.protocol import canonical

            issues = db.execute("""SELECT payload,payload_sha256 FROM nifds.forecasts
              JOIN nifds.issue_documents ON forecast_id=id WHERE 'SYNTHETIC_REPLAY'=ANY(reason_codes)""").fetchall()
            assert len(issues) == 450 and all(
                canonical(row["payload"]) == row["payload_sha256"] for row in issues
            )
        assert (
            send(c, h, ADVANCE, dict(action="RESET", expected_version=v, confirm=True)).status_code
            == 200
        )
        assert not check(c.get(PAPER + "orders", headers=h), "PaperOrderPage")["items"]


def test_stream(cfg, roles):
    api, _ = roles
    h = auth(cfg, "viewer")
    token = h["Authorization"].split()[1]
    origin = {"origin": "http://127.0.0.1:8000"}
    url = "ws://127.0.0.1:8000/v2/stream"
    schema = json.loads((ROOT / "docs/contracts/stream.schema.json").read_text())
    with TestClient(create_app(api)) as c:
        with (
            pytest.raises(WebSocketDisconnect),
            c.websocket_connect(url, headers={"origin": "https://elsewhere.invalid"}),
        ):
            pass
        with c.websocket_connect(url, headers=origin) as ws:
            ws.send_json(dict(type="AUTH", token=token))
            ws.send_json(dict(type="SUBSCRIBE", topics=["paper"]))
            sync = ws.receive_json()
            validate(sync, schema)
            assert sync["sequence"] == 1 and sync["type"] == "SYNC"
            with connect(cfg) as db:
                db.execute("UPDATE nifds.replay SET state=state")
            dirty = ws.receive_json()
            validate(dirty, schema)
            assert (
                dirty["type"] == "INVALIDATE"
                and dirty["sequence"] == 2
                and dirty["topic"] == "paper"
            )
            with connect(cfg) as db:
                db.execute(
                    "UPDATE nifds.api_tokens SET revoked_at=now() WHERE token_hash=%s",
                    (sha256(token.encode()).hexdigest(),),
                )
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        check(c.get(STATE, headers=h), "Problem", 401)
        with c.websocket_connect(url, headers=origin) as ws:
            ws.send_json(dict(type="AUTH", token=auth(cfg)["Authorization"].split()[1]))
            ws.send_json(dict(type="SUBSCRIBE", topics=["trade"]))
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()


def test_worker_reproducibility_and_unopened_final():
    from nifds.research.protocol import experiment, source
    from nifds.research.replay import fingerprint

    request = template("EVALUATE", [60])
    csv, events, digest = source()
    a = experiment(request, (csv, events, digest))
    b = experiment(request, (csv, events, digest))
    assert fingerprint(a) == fingerprint(b)
    assert not a["manifest"]["final_test_opened"]
    assert (
        sum(bucket["n"] for bucket in a["metrics"]["event60"]["diagnostic"]["reliability"]) == 150
    )


def test_registration_is_immutable_and_retired_on_first_access(cfg, roles):
    import psycopg

    from nifds.research.protocol import SUPPORT

    api, worker = roles
    with TestClient(create_app(api)) as c:
        h = auth(cfg, "owner")
        run = check(send(c, h, RUN, template()), "ResearchRun", 202)
        rid = run["id"]
        with connect(cfg) as db:
            r = db.execute("SELECT * FROM nifds.trial_registry WHERE run_id=%s", (rid,)).fetchone()
            assert r["support_policy"] == SUPPORT and r["first_opened_at"] is None
            for role in ["nifds_worker", "nifds_api"]:
                assert not db.execute(
                    "SELECT has_table_privilege(%s, 'nifds.trial_registry', 'UPDATE,DELETE') allowed",
                    (role,),
                ).fetchone()["allowed"]
            # Only the disposable test administrator simulates a read. No final labels are loaded.
            row = db.execute(
                "UPDATE nifds.trial_registry SET first_opened_at=clock_timestamp() WHERE run_id=%s RETURNING *",
                (rid,),
            ).fetchone()
            assert row["retired_at"] == row["first_opened_at"]
            for mutation in [
                "primary_metric='accuracy'",
                "first_opened_at=NULL",
                "support_policy='{}'",
            ]:
                with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
                    db.execute(
                        "UPDATE nifds.trial_registry SET " + mutation + " WHERE run_id=%s", (rid,)
                    )
        assert once(worker)
        report = check(c.get(RUN + "/" + rid, headers=h), "ResearchRun")
        assert report["status"] == "FAILED" and report["failure_code"] == "PROTOCOL_CHANGED"
        check(c.get(RUN + "/" + rid + "/export", headers=h), "Problem", 409)
        second = check(send(c, h, RUN, template()), "ResearchRun", 202)
        with connect(cfg) as db, pytest.raises(psycopg.errors.UniqueViolation), db.transaction():
            db.execute(
                "UPDATE nifds.trial_registry SET first_opened_at=clock_timestamp() WHERE run_id=%s",
                (second["id"],),
            )
        check(
            send(
                c, h, RUN + "/" + second["id"] + "/cancel", {"expected_version": second["version"]}
            ),
            "ResearchRun",
            202,
        )


def test_comparison_rejects_missing_failed_and_unmatched_arms():
    from copy import deepcopy

    from nifds.research.protocol import cases, comparison

    config = template("ABLATION", [5])
    row = dict(
        symbol="SIM.A",
        at="2026-12-09T04:01Z",
        matured="2026-12-09T04:06Z",
        y=0,
        realized_return=0.01,
    )
    metric = dict(status="COMPLETED", diagnostic={"n": 1}, cases={"diagnostic": cases([row])})
    arms = {"market5": metric, "event5": deepcopy(metric)}
    assert comparison(config, arms)["status"] == "MATCHED"
    for variant in [
        {"market5": metric},
        arms | {"event5": metric | {"status": "FAILED"}},
        arms
        | {
            "event5": metric | {"cases": {"diagnostic": cases([row | {"at": "2026-12-08T04:01Z"}])}}
        },
    ]:
        with pytest.raises(ValueError):
            comparison(config, variant)
    with pytest.raises(ValueError):
        cases([row, row])


def test_expiry_during_job_blocks_publication(cfg, roles):
    from nifds.connectors.market import SOURCE
    from nifds.worker import Interrupted, pulse

    api, worker = roles
    with TestClient(create_app(api)) as c:
        h = auth(cfg, "owner")
        r = check(send(c, h, RUN, template()), "ResearchRun", 202)
        job = claim(worker)
        assert str(job["id"]) == r["id"]
        pulse(worker, job, 0.4)
        with connect(cfg) as db:
            db.execute(
                "UPDATE nifds.source_grants SET expires_at=now() WHERE purpose='TRAIN' AND source_id=%s",
                (SOURCE,),
            )
        try:
            with pytest.raises(Interrupted):
                pulse(worker, job, 0.9)
            finish(worker, job, {"must_not_publish": True})
            assert (
                check(c.get(RUN + "/" + r["id"], headers=h), "ResearchRun")["failure_code"]
                == "RIGHTS_DENIED"
            )
            with connect(cfg) as db:
                assert not db.execute(
                    "SELECT 1 FROM nifds.results WHERE run_id=%s", (job["id"],)
                ).fetchone()
                assert not db.execute(
                    "SELECT 1 FROM nifds.model_versions WHERE trained_run_id=%s", (job["id"],)
                ).fetchone()
                details = db.execute(
                    "SELECT redacted_details FROM nifds.audit_events WHERE entity_id=%s AND action='RESEARCH_FAILED'",
                    (job["id"],),
                ).fetchone()["redacted_details"]
                assert details["source"] == SOURCE and details["publication"] == "BLOCKED"
                assert details["failure"] == "RIGHTS_DENIED"
        finally:
            with connect(cfg) as db:
                db.execute(
                    "UPDATE nifds.source_grants SET expires_at='infinity' WHERE purpose='TRAIN' AND source_id=%s",
                    (SOURCE,),
                )

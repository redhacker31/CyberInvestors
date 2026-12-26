import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

import psycopg
import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError

from apps.api.main import create_app
from nifds.config import ROOT
from nifds.db import connect, migrate
from nifds.domain.forecast import Forecast
from nifds.manage import issue_token

SPEC = yaml.safe_load((ROOT / "docs/contracts/openapi.yaml").read_text())
FIXTURES = ROOT / "tests/fixtures"
ISSUE = json.loads((FIXTURES / "forecast_example.json").read_text())
IDS = [ISSUE["instrument_id"]]
WATCH = "/v2/watchlists/default"
BARS = dict(
    instrument_id=IDS[0],
    start="2026-12-09T05:28:00Z",
    end=ISSUE["reference_at"],
    as_of=ISSUE["as_of"],
)


@pytest.fixture
def client(cfg):
    with TestClient(create_app(cfg)) as client:
        yield client


def auth(cfg, role="viewer"):
    with connect(cfg) as db:
        token = issue_token(db, role)
    return {"Authorization": f"Bearer {token}"}


def check(response, schema, status=200):
    assert response.status_code == status, response.text
    data = response.json()
    Draft202012Validator(
        {"$ref": "#/components/schemas/" + schema, "components": SPEC["components"]},
        format_checker=FormatChecker(),
    ).validate(data)
    assert response.headers["X-CyberInvestors-Mode"] == "offline"
    if "request_id" in data:
        assert data["request_id"] == response.headers["X-Request-ID"]
    if status >= 400:
        assert response.headers["content-type"] == "application/problem+json"
    return data


def test_contract_routes():
    paths = create_app().openapi()["paths"]
    assert sum(map(len, paths.values())) == 24
    assert paths.keys() == SPEC["paths"].keys()
    for path, ops in paths.items():
        for method, op in ops.items():
            assert SPEC["paths"][path][method]["operationId"] == op["operationId"]


def test_stale_clock_preserves_issue():
    forecast = Forecast.model_validate(ISSUE)
    assert forecast.delivery(forecast.issued_at).status == "VALID"
    assert forecast.delivery(forecast.issued_at + timedelta(seconds=1)).prediction is None
    stale = json.loads((FIXTURES / "stale.json").read_text())
    assert (
        forecast.delivery(datetime.fromisoformat(stale["delivery_checked_at"])).model_dump(
            mode="json"
        )
        == stale
    )
    assert forecast.model_dump(mode="json") == ISSUE


@pytest.mark.parametrize(
    "change",
    [
        {"target_at": None},
        {"as_of": ISSUE["target_at"]},
        {"horizon_minutes": 60},
        {"evidence": [dict(ISSUE["evidence"][0], available_at=ISSUE["issued_at"])]},
        {"prediction": dict(ISSUE["prediction"], probabilities=dict(up=0.8, down=0.6, flat=0.1))},
    ],
)
def test_invalid_forecast(change):
    with pytest.raises(ValidationError):
        Forecast.model_validate(ISSUE | change)


def test_migration_and_replay(cfg):
    with connect(cfg) as db:
        assert db.execute("SELECT count(*) n FROM nifds.market_bars").fetchone()["n"] == 3002
        assert db.execute("SELECT count(*) n FROM nifds.forecasts").fetchone()["n"] == 1
        assert db.execute("SELECT count(*) n FROM nifds.ingestion_batches").fetchone()["n"] == 2
        assert (
            db.execute(
                "SELECT count(*) n FROM information_schema.views WHERE table_schema='nifds'"
            ).fetchone()["n"]
            == 2
        )
        with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
            db.execute("UPDATE nifds.forecasts SET target_at=NULL")
        with pytest.raises(RuntimeError, match="drift"), db.transaction():
            db.execute("UPDATE public.nifds_migrations SET digest='invalid'")
            migrate(db)


def test_probes(client):
    rid = str(uuid4())
    assert (
        check(client.get("/healthz", headers={"X-Request-ID": rid}), "Health")["request_id"] == rid
    )
    check(client.get("/readyz"), "Health")


def test_artifact_outage(cfg, tmp_path):
    with TestClient(create_app(cfg.model_copy(update={"artifact_dir": tmp_path}))) as c:
        check(c.get("/readyz"), "Problem", 503)
        check(c.get("/healthz"), "Health")


def test_authentication(client, cfg):
    check(client.get("/v2/instruments"), "Problem", 401)
    headers = auth(cfg)
    data = check(
        client.get("/v2/instruments", params={"search": "demo.a"}, headers=headers),
        "InstrumentPage",
    )
    assert data["items"][0]["id"] == IDS[0]
    with connect(cfg) as db:
        token = headers["Authorization"].split()[1]
        db.execute(
            "UPDATE nifds.api_tokens SET revoked_at=now() WHERE token_hash=%s",
            (sha256(token.encode()).hexdigest(),),
        )
    check(client.get("/v2/instruments", headers=headers), "Problem", 401)


def test_watchlist_atomicity_and_access(client, cfg):
    viewer = auth(cfg)
    editor = auth(cfg, "operator")
    body = dict(expected_version=1, instrument_ids=IDS)
    check(client.put(WATCH, headers=viewer, json=body), "Problem", 403)
    for bad in [IDS * 2, [str(uuid4())]]:
        check(
            client.put(WATCH, headers=editor, json=dict(body, instrument_ids=bad)), "Problem", 422
        )
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: client.put(WATCH, headers=editor, json=body), range(2)))
    ok, conflict = sorted(results, key=lambda r: r.status_code)
    updated = check(ok, "Watchlist")
    assert updated["version"] == 2 and updated["instrument_ids"] == IDS
    check(conflict, "Problem", 409)
    assert check(client.get(WATCH, headers=viewer), "Watchlist")["instrument_ids"] == []
    assert check(client.get(WATCH, headers=editor), "Watchlist") == updated
    check(
        client.put(WATCH, headers=editor, json={"expected_version": 2, "instrument_ids": []}),
        "Watchlist",
    )


def test_causal_revision(client, cfg):
    headers = auth(cfg)
    for case in json.loads((FIXTURES / "revisions.json").read_text())["expected"]:
        params = dict(BARS, as_of=case["cutoff"])
        data = check(client.get("/v2/market/bars", params=params, headers=headers), "BarWindow")
        assert Decimal(data["bars"][0]["close"]) == Decimal(case["close"])
        assert data["missing_starts"] == [BARS["start"]]
    for params in [
        dict(BARS, start=BARS["end"]),
        dict(BARS, start="2026-12-09T05:28:01Z"),
        dict(BARS, as_of="2026-12-09T05:30:03"),
    ]:
        check(client.get("/v2/market/bars", headers=headers, params=params), "Problem", 422)


def test_forecasts(client, cfg, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(ISSUE["target_at"])

    monkeypatch.setattr("apps.api.main.datetime", Clock)
    h = auth(cfg)
    url = "/v2/forecasts/latest"
    params = dict(instrument_id=IDS[0], horizon_minutes=15)
    data = check(client.get(url, headers=h, params=params), "Forecast")
    assert data["status"] == "STALE" and data["prediction"] is None
    assert check(client.get("/v2/forecasts/" + ISSUE["id"], headers=h), "Forecast") == ISSUE
    for horizon, status in [(5, 404), (30, 422)]:
        check(
            client.get(url, headers=h, params=dict(params, horizon_minutes=horizon)),
            "Problem",
            status,
        )


def test_shared_disclosures(client, cfg):
    from nifds.research.events import disclosures
    from nifds.research.replay import parse, synthetic_csv

    h = auth(cfg)
    data = check(client.get("/v2/instruments?search=SIM.A", headers=h), "InstrumentPage")
    instrument = data["items"][0]["id"]
    bar = parse(synthetic_csv())[0]
    params = dict(
        instrument_id=instrument,
        start="2026-12-01T03:45:00Z",
        end=bar.end.isoformat(),
        as_of=bar.available.isoformat(),
    )
    observed = check(client.get("/v2/market/bars", headers=h, params=params), "BarWindow")
    assert Decimal(observed["bars"][0]["close"]) == bar.close
    editions = [e for e in disclosures(["2026-12-01"]) if e["symbol"] == "SIM.A"]
    listing = check(
        client.get(
            "/v2/events",
            headers=h,
            params=dict(instrument_id=instrument, as_of=editions[0]["available"]),
        ),
        "EventPage",
    )
    (event,) = listing["items"]
    url = "/v2/events/" + event["id"]
    check(client.get(url, headers=h, params=dict(as_of=editions[0]["received"])), "Problem", 404)
    for n, edition in enumerate(editions, 1):
        e = check(client.get(url, headers=h, params=dict(as_of=edition["available"])), "Event")
        assert len(e["versions"]) == n
        assert e["versions"][-1]["headline"] == edition["title"]
        assert e["title"] == edition["title"]
        assert bool(e["contradictions"]) == (n == 3)
    assert [v["revision"] for v in e["versions"]] == [1, 1, 2]
    assert e["versions"][1]["event_facts"]["relation"] == "DUPLICATE"
    assert e["versions"][2]["event_facts"]["amount"] == 2500


def test_event_pages(client, cfg):
    h = auth(cfg, "researcher")
    route = "/v2/events"
    control = check(client.get(route, headers=h), "EventPage")
    assert len(control["items"]) == 41
    params = {"limit": 7}
    seen = []
    while True:
        page = check(client.get(route, headers=h, params=params), "EventPage")
        seen.extend(page["items"])
        if not page["next_cursor"]:
            break
        params["cursor"] = page["next_cursor"]
        assert len(seen) <= 41
    assert seen == control["items"]
    check(client.get(route, headers=h, params=dict(params, limit=8)), "Problem", 400)
    check(client.get(route, headers=h, params=dict(params, cursor="???")), "Problem", 400)
    check(client.get(route, headers=h, params=dict(limit=201)), "Problem", 422)


def test_market_context(client, cfg):
    from nifds.connectors.market import identity
    from nifds.research.replay import parse, synthetic_csv

    h = auth(cfg)

    def get(t, status=200):
        return check(
            client.get(
                "/v2/market/context",
                headers=h,
                params=dict(universe="SIM", as_of="2026-12-01T" + t + "Z"),
            ),
            "MarketContext" if status == 200 else "Problem",
            status,
        )

    get("03:46:01", 404)
    assert get("03:51:01")["breadth"] is None
    snap = get("03:51:02")
    bars = parse(synthetic_csv())
    moves = [float(bars[n + 5].close / bars[n].close - 1) for n in range(0, 375, 75)]
    assert snap["observed"] == snap["total"] == 5
    assert snap["breadth"] == sum(x > 0 for x in moves) / 5
    rows = {r["instrument_id"]: r for r in snap["rows"]}
    assert rows[str(identity("SIM.A"))]["relative_return"] == pytest.approx(moves[0] - moves[3])
    assert rows[str(identity("SIM.B"))]["sector_return"] is None
    assert all(r["relative_volume"] is None for r in rows.values())
    try:
        for i, symbol in enumerate(("SIM.A", "SIM.B")):
            with connect(cfg) as db:
                db.execute(
                    """UPDATE nifds.market_bars SET quality='GAP'
                    WHERE instrument_id=%s AND bar_end='2026-12-01 03:49Z'""",
                    (identity(symbol),),
                )
            snap = get("03:51:02")
            assert snap["observed"] == 4 - i
            assert (snap["breadth"] is None) == (i == 1)
    finally:
        with connect(cfg) as db:
            db.execute(
                """UPDATE nifds.market_bars SET quality='VALID'
                WHERE instrument_id=ANY(%s) AND bar_end='2026-12-01 03:49Z'""",
                ([identity("SIM.A"), identity("SIM.B")],),
            )


def test_registry_and_status(client, cfg):
    h = auth(cfg, "operator")
    status = check(client.get("/v2/system/status", headers=h), "SystemStatus")
    assert status["mode"] == "OFFLINE" and not status["paper_entry_allowed"]
    assert status["active_model_id"] is None
    data = check(
        client.get("/v2/models?deployment_scope=demo&status=CANDIDATE", headers=h), "ModelPage"
    )
    (model,) = data["items"]
    assert model["id"] == ISSUE["prediction"]["model_id"]
    assert model["gate_summary"]["outcome"] == "NOT_EVALUATED"
    assert check(client.get("/v2/models?status=CHAMPION", headers=h), "ModelPage")["items"] == []
    check(client.get("/v2/models?status=INVALID", headers=h), "Problem", 422)


def test_audit_access(client, cfg):
    url = "/v2/audit/events"
    h = auth(cfg, "owner")
    rid = str(uuid4())
    for role in ("viewer", "researcher", "operator"):
        check(client.get(url, headers=auth(cfg, role)), "Problem", 403)
    with connect(cfg) as db:
        db.execute(
            """INSERT INTO nifds.audit_events
            SELECT gen_random_uuid(),NULL,%s,'TEST','test',NULL,now(),'SUCCESS',
            '{"text":"private","count":"private","version":1}'::jsonb,repeat('a',64)
            FROM generate_series(1,2)""",
            (rid,),
        )
    params = dict(request_id=rid, limit=1)
    first = check(client.get(url, params=params, headers=h), "AuditPage")
    second = check(
        client.get(url, params=dict(params, cursor=first["next_cursor"]), headers=h), "AuditPage"
    )
    assert second["next_cursor"] is None
    assert first["items"][0]["id"] > second["items"][0]["id"]
    assert first["items"][0]["details"] == {"version": 1}
    assert first["items"][0]["request_id"] == rid
    check(
        client.get(
            url, headers=h, params={"from": "2026-01-02T00:00:00Z", "to": "2026-01-01T00:00:00Z"}
        ),
        "Problem",
        422,
    )


def test_export_and_revocation(client, cfg):
    h = auth(cfg)
    url = "/v2/forecasts/" + ISSUE["id"] + "/export"
    response = client.get(url, headers=h)
    data = check(response, "Export")
    assert data["synthetic"] and data["manifest"]["issuance"] == ISSUE
    assert data["evidence"] == ISSUE["evidence"]
    with connect(cfg) as db:
        assert db.execute(
            """SELECT 1 FROM nifds.export_records WHERE outcome='DELIVERED'
            AND payload_sha256=%s""",
            (sha256(response.content).hexdigest(),),
        ).fetchone()
    event = check(
        client.get("/v2/events", headers=h, params={"instrument_id": IDS[0]}), "EventPage"
    )
    assert event["items"][0]["versions"][0]["id"] == data["evidence"][0]["source_id"]
    for purpose in ("EXPORT", "DISPLAY"):
        with connect(cfg) as db:
            key = db.execute(
                """UPDATE nifds.source_grants SET revoked_at=now()
                WHERE purpose=%s AND evidence_ref='bundled synthetic v2' RETURNING id""",
                (purpose,),
            ).fetchone()["id"]
            before = db.execute(
                "SELECT count(*) n FROM nifds.export_records WHERE outcome='DENIED'"
            ).fetchone()["n"]
        try:
            check(client.get(url, headers=h), "Problem", 403)
            with connect(cfg) as db:
                assert (
                    db.execute(
                        "SELECT count(*) n FROM nifds.export_records WHERE outcome='DENIED'"
                    ).fetchone()["n"]
                    == before + 1
                )
            if purpose == "DISPLAY":
                for path in ["/v2/events", url.removesuffix("/export")]:
                    check(client.get(path, headers=h), "Problem", 403)
                assert (
                    check(client.get("/v2/system/status", headers=h), "SystemStatus")[
                        "system_state"
                    ]
                    == "UNAVAILABLE"
                )
            else:
                check(client.get(url.removesuffix("/export"), headers=h), "Forecast")
        finally:
            with connect(cfg) as db:
                db.execute("UPDATE nifds.source_grants SET revoked_at=NULL WHERE id=%s", (key,))


def test_new_reads_require_auth(client):
    for path in [
        "events",
        "events/" + str(uuid4()),
        "models",
        "system/status",
        "audit/events",
        "market/context",
        "forecasts/" + ISSUE["id"] + "/export",
    ]:
        check(client.get("/v2/" + path), "Problem", 401)


def test_restricted_api_role(cfg, roles):
    limited, _ = roles
    with connect(limited) as db:
        for table in (
            "source_grants",
            "event_links",
            "forecasts",
            "model_versions",
            "news_versions",
            "audit_events",
        ):
            assert not db.execute(
                "SELECT has_table_privilege(%s,'UPDATE,DELETE') forbidden", ("nifds." + table,)
            ).fetchone()["forbidden"]
        assert not db.execute(
            "SELECT has_column_privilege('nifds.news_versions','body_uri','SELECT') forbidden"
        ).fetchone()["forbidden"]
    h = auth(cfg, "owner")
    with TestClient(create_app(limited)) as client:
        events = check(client.get("/v2/events", headers=h), "EventPage")
        for url, schema in [
            ("events/" + events["items"][0]["id"], "Event"),
            ("market/context?universe=SIM&as_of=2026-12-09T04:30:03Z", "MarketContext"),
            ("system/status", "SystemStatus"),
            ("models", "ModelPage"),
            ("audit/events", "AuditPage"),
            ("forecasts/" + ISSUE["id"] + "/export", "Export"),
        ]:
            check(client.get("/v2/" + url, headers=h), schema)


def test_membership_knowledge_time(client, cfg):
    from nifds.connectors.market import SOURCE, identity

    h = auth(cfg)

    def basket(t):
        return check(
            client.get(
                "/v2/market/context",
                headers=h,
                params=dict(universe="SIM", as_of="2026-12-01T" + t + "Z"),
            ),
            "MarketContext",
        )

    key = identity("SIM.A")
    try:
        with connect(cfg) as db:
            db.execute(
                """INSERT INTO nifds.universe_history VALUES
                ('SIM',%s,'2026-12-01 04:00Z','2026-12-01 04:02:02Z',false,NULL,%s)""",
                (key, SOURCE),
            )
        assert basket("04:02:01")["total"] == 5
        snap = basket("04:02:02")
        assert snap["total"] == snap["observed"] == 4
        assert str(key) not in [r["instrument_id"] for r in snap["rows"]]
    finally:
        with connect(cfg) as db:
            db.execute(
                """DELETE FROM nifds.universe_history WHERE universe='SIM'
                AND instrument_id=%s AND effective_at='2026-12-01 04:00Z'
                AND available_at='2026-12-01 04:02:02Z'""",
                (key,),
            )


def test_instrument_cursor_filters(client, cfg):
    h = auth(cfg)
    params = {"search": "SIM.", "limit": 2}
    route = "/v2/instruments"
    data = check(client.get(route, headers=h, params=params), "InstrumentPage")
    assert len(data["items"]) == 2
    params["cursor"] = data["next_cursor"]
    page = check(client.get(route, headers=h, params=params), "InstrumentPage")
    assert len(page["items"]) == 2 and page["items"][0]["id"] > data["items"][-1]["id"]
    check(client.get(route, headers=h, params=dict(params, search="DEMO.")), "Problem", 400)


@pytest.mark.parametrize("state", ["UNAVAILABLE", "UNSUPPORTED"])
def test_absent_predictions(state):
    doc = Forecast.model_validate(
        ISSUE | dict(status=state, prediction=None, decision=None, reason_codes=[state])
    )
    assert doc.prediction is None and doc.delivery(doc.issued_at).status == state


def test_remaining_clock_and_quantiles():
    issue = Forecast.model_validate(ISSUE)
    assert issue.delivery(issue.issued_at + timedelta(seconds=3)).effective_remaining_seconds == 892
    assert issue.delivery(issue.target_at).effective_remaining_seconds == 0
    with pytest.raises(ValidationError):
        Forecast.model_validate(
            ISSUE
            | {"prediction": ISSUE["prediction"] | dict(quantiles=dict(q10=0.2, q50=0.1, q90=0.3))}
        )


def test_launcher_rotation(client, cfg):
    def fresh():
        with connect(cfg) as db:
            return {"Authorization": "Bearer " + issue_token(db, "owner", laptop=True)}

    original = fresh()
    before = check(client.get(WATCH, headers=original), "Watchlist")
    new = fresh()
    check(client.get(WATCH, headers=original), "Problem", 401)
    assert check(client.get(WATCH, headers=new), "Watchlist") == before


def test_gated_event_analogues(client, cfg):
    h = auth(cfg)
    rows = check(client.get("/v2/events", headers=h, params={"limit": 100}), "EventPage")["items"]
    newest = next(x for x in rows if x["event_type"] == "GUIDANCE")
    target = "/v2/events/" + newest["id"]
    assert check(client.get(target, headers=h), "Event")["analogue_summary"] is None
    result = check(client.get(target, headers=h, params={"include_analogues": "true"}), "Event")[
        "analogue_summary"
    ]
    assert result["mature_event_count"] == 5
    assert len(set(result["clusters"])) == 5 and newest["id"] not in result["clusters"]
    assert result["dispersion"] >= 0


def test_matched_regime(client, cfg):
    from nifds.research.context import RULE, portable_context
    from nifds.research.events import disclosures
    from nifds.research.replay import parse, synthetic_csv

    bars = parse(synthetic_csv())
    days = sorted({b.end.date().isoformat() for b in bars})
    table = portable_context(bars, disclosures(days), days[-2:])
    h = auth(cfg)
    for t in ("03:50", "03:55", "03:56", "04:01", "04:22"):
        at = datetime.fromisoformat(f"2026-12-09T{t}:00Z")
        cutoff = at + timedelta(seconds=3)
        snap = check(
            client.get(
                "/v2/market/context",
                headers=h,
                params=dict(universe="SIM", as_of=cutoff.isoformat()),
            ),
            "MarketContext",
        )
        expected = table[at.isoformat()]["event"]
        assert snap["regime"] == expected["label"]
        with connect(cfg) as db:
            from types import SimpleNamespace

            from apps.api.insights import context_result

            assert not db.execute(
                """SELECT 1 FROM nifds.context_snapshots WHERE universe='SIM' AND as_of=%s AND rule_version=%s""",
                (cutoff, RULE),
            ).fetchone()
            _, saved = context_result(
                SimpleNamespace(state=SimpleNamespace(rid=snap["request_id"])), db, "SIM", cutoff
            )
        versions = saved.pop("versions")
        assert saved == expected
        if t == "03:55":
            assert not versions and not saved["flags"]["MATERIAL_EVENT"]
        if t == "03:56":
            assert len(versions) == 1 and snap["regime"] == "MATERIAL_EVENT"
        if t == "04:22":
            assert len(versions) == 5


def test_historical_alias_change_and_retirement(client, cfg):
    headers = auth(cfg)
    first, second = uuid4(), uuid4()
    with connect(cfg) as db:
        for iid in (first, second):
            db.execute(
                "INSERT INTO nifds.instruments(id,exchange,segment,display_name,created_at,retired_at) VALUES (%s,'NSE','CASH','Alias fixture','2025-01-01','2025-12-01')",
                (iid,),
            )
        for iid, symbol, begin, end in [
            (first, "HIST.OLD", "2025-01-01", "2025-04-01"),
            (first, "HIST.NEW", "2025-04-01", "2025-12-01"),
            (second, "HIST.NEW", "2025-05-01", "2025-12-01"),
        ]:
            db.execute(
                """INSERT INTO nifds.instrument_aliases
            (id,instrument_id,provider,provider_token,symbol,valid_from,valid_to,tick_size,recorded_at)
            VALUES (%s,%s,'fixture',%s,%s,%s,%s,0.01,%s)""",
                (uuid4(), iid, str(iid), symbol, begin, end, begin),
            )

    def lookup(day):
        return check(
            client.get(
                "/v2/instruments",
                params={"search": "HIST.", "as_of": day + "T00:00:00Z"},
                headers=headers,
            ),
            "InstrumentPage",
        )["items"]

    try:
        assert [(v["symbol"], v["id"]) for v in lookup("2025-03-31")] == [("HIST.OLD", str(first))]
        assert [(v["symbol"], v["id"]) for v in lookup("2025-04-01")] == [("HIST.NEW", str(first))]
        assert [v["id"] for v in lookup("2025-05-01")] == sorted([str(first), str(second)])
        assert not lookup("2025-12-01")
    finally:
        with connect(cfg) as db:
            db.execute(
                "DELETE FROM nifds.instrument_aliases WHERE instrument_id IN (%s,%s)",
                (first, second),
            )
            db.execute("DELETE FROM nifds.instruments WHERE id IN (%s,%s)", (first, second))


def test_fixture_reseed_fails_on_altered_payload(cfg, tmp_path):
    from nifds.connectors.fixture import seed

    for item in ("revisions.json", "forecast_example.json"):
        (tmp_path / item).write_bytes((FIXTURES / item).read_bytes())
    with (tmp_path / "revisions.json").open("ab") as f:
        f.write(b" ")
    with connect(cfg) as db, pytest.raises(ValueError, match="ingestion batch"), db.transaction():
        seed(db, cfg.model_copy(update={"artifact_dir": tmp_path}))


def test_expired_credentials_and_redacted_log(client, cfg, caplog):
    import logging

    headers = auth(cfg)
    token = headers["Authorization"].split()[1]
    with connect(cfg) as db:
        saved = db.execute(
            """UPDATE nifds.api_tokens SET created_at=now()-interval '2 days',
           expires_at=now()-interval '1 day' WHERE token_hash=%s RETURNING token_hash,token_prefix""",
            (sha256(token.encode()).hexdigest(),),
        ).fetchone()
        assert token not in str(saved)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        response = client.get("/v2/instruments?search=REDACTION_SAMPLE", headers=headers)
    check(response, "Problem", 401)
    rows = [
        json.loads(r.getMessage())
        for r in caplog.records
        if r.name == "uvicorn.error" and r.getMessage().startswith("{")
    ]
    record = next(r for r in rows if r["request_id"] == response.headers["X-Request-ID"])
    assert (
        record["status"] == 401
        and record["route"] == "/v2/instruments"
        and record["elapsed_ms"] >= 0
    )
    assert token not in str(rows) and "REDACTION_SAMPLE" not in str(rows)


def test_expired_rights_block_ingest_and_export(client, cfg):
    from nifds.connectors.fixture import seed
    from nifds.connectors.market import SOURCE

    url = "/v2/forecasts/" + ISSUE["id"] + "/export"
    with connect(cfg) as db:
        db.execute(
            "UPDATE nifds.source_grants SET expires_at=now() WHERE source_id=%s AND purpose IN ('INGEST','EXPORT')",
            (SOURCE,),
        )
    try:
        with pytest.raises(ValueError, match="unavailable"), connect(cfg) as db:
            seed(db, cfg)
        headers = auth(cfg)
        check(client.get(url, headers=headers), "Problem", 403)
        check(client.get(url.removesuffix("/export"), headers=headers), "Forecast")
    finally:
        with connect(cfg) as db:
            db.execute(
                "UPDATE nifds.source_grants SET expires_at='infinity' WHERE source_id=%s AND purpose IN ('INGEST','EXPORT')",
                (SOURCE,),
            )


def test_cached_study_checks_permissions_on_every_request(cfg, roles):
    from apps.api.paper import study_bytes
    from nifds.connectors.market import SOURCE

    api, _ = roles
    study_bytes.cache_clear()
    with TestClient(create_app(api)) as c:
        assert study_bytes.cache_info().currsize == 1
        headers = auth(cfg)
        original = c.get("/terminal/study", headers=headers | {"Accept-Encoding": "identity"})
        compressed = c.get("/terminal/study", headers=headers | {"Accept-Encoding": "gzip"})
        assert compressed.status_code == original.status_code == 200
        assert (
            compressed.content == original.content
            and compressed.headers["content-encoding"] == "gzip"
        )
        assert int(compressed.headers["content-length"]) < len(original.content) // 2
        assert "content-encoding" not in original.headers
        assert "no-store" in compressed.headers["cache-control"]
        assert study_bytes.cache_info().hits >= 2
        assert c.get("/terminal/study").status_code == 401
        for purpose in ("DISPLAY", "TRAIN"):
            with connect(cfg) as db:
                db.execute(
                    "UPDATE nifds.source_grants SET revoked_at=now() WHERE source_id=%s AND purpose=%s",
                    (SOURCE, purpose),
                )
            try:
                assert c.get("/terminal/study", headers=headers).status_code == 403
            finally:
                with connect(cfg) as db:
                    db.execute(
                        "UPDATE nifds.source_grants SET revoked_at=NULL WHERE source_id=%s AND purpose=%s",
                        (SOURCE, purpose),
                    )

"""Read-only views on the synthetic replay. No live session or broker path."""

from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime

from apps.api.access import DB, Failure, User, display, problem
from apps.api.models import (
    AuditEvent,
    Event,
    Export,
    MarketContext,
    Model,
    ModelStatus,
    Page,
    SystemStatus,
)
from apps.api.paging import Cursor, Limit, Window
from nifds.connectors.market import SOURCE, UNIVERSE, grant
from nifds.domain.forecast import Forecast
from nifds.research.assurance import analogue_record, comparable
from nifds.research.context import RULE, regime, relative_volume
from nifds.research.protocol import canonical
from nifds.research.replay import fingerprint

router = APIRouter()


def event_rows(db, window, instrument=None, event_id=None):
    display(db)
    records = db.execute(
        """WITH eligible AS (
        SELECT l.event_id,v.id AS version_id,v.revision,v.published_at,v.received_at,v.processed_at,
        v.available_at,v.headline,v.availability_basis,v.quality,v.extraction,l.relation
        FROM nifds.event_links l JOIN nifds.news_versions v ON v.id=l.news_version_id
        JOIN nifds.news_items i ON i.id=v.news_item_id
        WHERE l.linked_at<=%(at)s AND v.available_at<=%(at)s AND i.source_id=%(source)s
        AND v.quality!='QUARANTINED'), visible AS (
        SELECT c.id,c.instrument_id,c.event_type,c.first_available_at
        FROM nifds.event_clusters c WHERE c.first_available_at<=%(at)s
        AND EXISTS (SELECT 1 FROM eligible WHERE event_id=c.id AND relation!='DUPLICATE')
        AND c.created_at<=%(at)s AND c.cluster_version='synthetic-v1'
        AND (%(instrument)s::uuid IS NULL OR c.instrument_id=%(instrument)s)
        AND (%(event)s::uuid IS NULL OR c.id=%(event)s)
        AND (%(before)s::timestamptz IS NULL OR (c.first_available_at,c.id)<(%(before)s,%(key)s))
        ORDER BY c.first_available_at DESC,c.id DESC LIMIT %(size)s)
        SELECT c.*,e.* FROM visible c JOIN eligible e ON c.id=e.event_id
        ORDER BY c.first_available_at DESC,c.id DESC,e.available_at,e.version_id""",
        dict(
            at=window.at,
            instrument=instrument,
            event=event_id,
            before=window.time,
            key=window.key,
            size=window.limit + 1,
            source=SOURCE,
        ),
    )
    events = {}
    for row in records:
        key = row.pop("id")
        row.pop("event_id")
        event = events.setdefault(
            key,
            dict(
                id=key,
                instrument_id=row.pop("instrument_id"),
                event_type=row.pop("event_type"),
                first_available_at=row.pop("first_available_at"),
                versions=[],
                contradictions=[],
                analogue_summary=None,
            ),
        )
        relation = row.pop("relation")
        facts = row.pop("extraction")
        if relation != "DUPLICATE":
            event["title"] = row["headline"]
        if relation in ("UPDATE", "CONTRADICT"):
            event["contradictions"].append(f"{relation} · {row['headline']}")
        version = row.pop("version_id")
        event["versions"].append(
            dict(
                row,
                id=version,
                source_url=None,
                event_facts=dict(facts, relation=relation),
                supporting_passages=[row["headline"]],
            )
        )
    return list(events.values())


@router.get("/v2/events", operation_id="listEvents")
def events(
    request: Request,
    db: DB,
    user: User,
    instrument_id: UUID | None = None,
    as_of: AwareDatetime | None = None,
    cursor: Cursor = None,
    limit: Limit = 50,
) -> Page[Event]:
    window = Window(cursor, limit, "events", instrument_id, at=as_of)
    return window.page(request, event_rows(db, window, instrument_id), "first_available_at")


@router.get("/v2/events/{event_id}", operation_id="getEvent")
def event(
    db: DB,
    user: User,
    event_id: UUID,
    as_of: AwareDatetime | None = None,
    include_analogues: bool = False,
) -> Event:
    rows = event_rows(db, Window(None, 1, "event", at=as_of), event_id=event_id)
    if not rows:
        raise Failure(404, "NOT_FOUND", "No event visible at this cutoff.")
    event = rows[0]
    if include_analogues:
        cutoff = event["first_available_at"]
        prior = db.execute(
            """SELECT c.id,c.instrument_id,c.event_type,c.first_available_at,v.extraction
            FROM nifds.event_clusters c CROSS JOIN LATERAL (
                SELECT nv.extraction,nv.quality FROM nifds.event_links l JOIN nifds.news_versions nv ON nv.id=l.news_version_id
                JOIN nifds.news_items ni ON ni.id=nv.news_item_id
                WHERE l.event_id=c.id AND l.relation='SUPPORT' AND ni.source_id=%(source)s
                AND nv.available_at<=c.first_available_at AND l.linked_at<=c.first_available_at
                ORDER BY nv.available_at,nv.revision,nv.id LIMIT 1) v
            WHERE c.cluster_version='synthetic-v1' AND c.created_at<%(at)s AND c.event_type=%(kind)s
            AND c.first_available_at >= %(at)s-interval '30 days' AND c.first_available_at<%(at)s
            AND v.quality='VALID'""",
            dict(source=SOURCE, at=cutoff, kind=event["event_type"]),
        ).fetchall()
        closes = {}
        if prior:
            bars = db.execute(
                """WITH candidates AS
            (SELECT * FROM unnest(%s::uuid[],%s::timestamptz[]) AS c(inst,stamp))
            SELECT DISTINCT ON (instrument_id,bar_end) instrument_id,bar_end,close_price,
                available_at,adjustment_version,is_final,quality FROM candidates c JOIN nifds.market_bars b
                ON b.instrument_id=c.inst AND b.bar_end>date_trunc('minute',c.stamp)
                AND b.bar_end<=date_trunc('minute',c.stamp)+interval '16 minutes'
                WHERE source_id=%s AND available_at<%s AND bar_end<%s
                ORDER BY instrument_id,bar_end,revision DESC""",
                (
                    [x["instrument_id"] for x in prior],
                    [x["first_available_at"] for x in prior],
                    SOURCE,
                    cutoff,
                    cutoff,
                ),
            )
            for bar in bars:
                if bar["is_final"] and bar["quality"] == "VALID":
                    closes[bar["instrument_id"], bar["bar_end"]] = (
                        bar["close_price"],
                        bar["available_at"],
                        bar["adjustment_version"],
                    )
        candidates = []
        for old in prior:
            row = analogue_record(
                old["id"],
                old["instrument_id"],
                old["event_type"],
                old["extraction"].get("annual_scale"),
                old["first_available_at"],
                closes,
            )
            if row:
                candidates.append(row)
        match = comparable(
            dict(
                cluster=str(event_id),
                issuer=event["instrument_id"],
                kind=event["event_type"],
                scale=next(
                    (
                        v["event_facts"].get("annual_scale")
                        for v in event["versions"]
                        if v["event_facts"]["relation"] == "SUPPORT" and v["available_at"] <= cutoff
                    ),
                    None,
                )
                or 0,
                origin=cutoff,
            ),
            candidates,
            cutoff,
        )
        event["analogue_summary"] = dict(
            mature_event_count=match["support"],
            method_version="sim15-v1",
            limitations=[
                "Synthetic. Prior 30 days. Matched on original event type, issuer and scale."
            ],
            mean_return=match["mean"],
            dispersion=match["dispersion"],
            clusters=match["clusters"],
        )
    return Event(**event)


@router.get("/v2/market/context", operation_id="getContext")
def context(
    request: Request, db: DB, user: User, universe: str, as_of: AwareDatetime
) -> MarketContext:
    return context_result(request, db, universe, as_of)[0]


def context_result(request, db, universe, as_of):
    display(db)
    if universe != UNIVERSE:
        raise Failure(404, "NOT_FOUND", "Choose the SIM replay universe.")
    # Match the whole basket to one anchor. Select revisions before filtering quality.
    rows = db.execute(
        """WITH members AS (
        SELECT DISTINCT ON (instrument_id) instrument_id,sector,included FROM nifds.universe_history
        WHERE source_id=%(source)s AND universe=%(universe)s AND effective_at<=%(at)s
        AND available_at<=%(at)s ORDER BY instrument_id,effective_at DESC,available_at DESC),
    known AS (
        SELECT DISTINCT ON (b.instrument_id,bar_end) b.* FROM nifds.market_bars b
        JOIN members USING(instrument_id) WHERE included AND b.source_id=%(source)s
        AND b.available_at<=%(at)s AND b.bar_end BETWEEN %(at)s-interval '60 days' AND %(at)s ORDER BY b.instrument_id,bar_end,revision DESC),
    anchor AS (SELECT max(bar_end) t, max(available_at) stamp FROM known WHERE quality='VALID' AND is_final)
    SELECT m.instrument_id,m.sector,t,stamp,
        max(volume) FILTER (WHERE bar_end=t AND k.is_final AND k.quality='VALID') AS volume_now,
        ARRAY(SELECT CASE WHEN h.quality='VALID' AND h.is_final THEN h.volume END FROM known h
              WHERE h.instrument_id=m.instrument_id AND h.bar_end<t AND h.bar_end::time=t::time
              ORDER BY h.bar_end DESC LIMIT 20) previous,
        array_agg(k.id ORDER BY k.bar_end) inputs,
        bool_or(k.quality!='VALID' OR NOT k.is_final) AS abnormal,
        CASE WHEN count(*)=6 AND count(DISTINCT adjustment_version)=1
        AND bool_and(k.quality='VALID' AND k.is_final) THEN
        array_agg(k.close_price ORDER BY k.bar_end) END AS prices,
        CASE WHEN count(*)=6 AND count(DISTINCT adjustment_version)=1 AND bool_and(k.quality='VALID' AND k.is_final) THEN
        max(close_price) FILTER(WHERE bar_end=t) /
        max(close_price) FILTER(WHERE bar_end=t-interval '5 minutes')-1 END AS change
        FROM members m CROSS JOIN anchor LEFT JOIN known k ON m.instrument_id=k.instrument_id
        AND k.bar_end BETWEEN t-interval '5 minutes' AND t
        AND k.bar_end::date=t::date WHERE m.included
        GROUP BY m.instrument_id,m.sector,t,stamp ORDER BY m.instrument_id""",
        dict(at=as_of, universe=universe, source=SOURCE),
    ).fetchall()
    if not rows or not rows[0]["t"]:
        raise Failure(404, "NOT_FOUND", "No replay snapshot at this cutoff.")
    sectors = defaultdict(list)
    moves = []
    for row in rows:
        if row["change"] is not None:
            sectors[row["sector"]].append(row["change"])
            moves.append(row["change"])
    output = []
    for row in rows:
        sector = row["sector"]
        move = row["change"]
        peers = sectors[sector]
        average = None
        if sector and move is not None and len(peers) > 1:
            average = (sum(peers) - move) / (len(peers) - 1)
        output.append(
            dict(
                instrument_id=row["instrument_id"],
                sector=sector,
                sector_return=average,
                relative_return=move - average if average is not None else None,
                relative_volume=relative_volume(row["volume_now"], row["previous"]),
            )
        )
    breadth = sum(x > 0 for x in moves) / len(moves) if 5 * len(moves) >= 4 * len(rows) else None
    anchor = rows[0]["t"]
    versions = db.execute(
        """SELECT * FROM (SELECT DISTINCT ON (c.id) c.id, v.id AS version, v.extraction,v.quality
        FROM nifds.event_clusters c JOIN nifds.event_links l ON c.id=l.event_id
        JOIN nifds.news_versions v ON v.id=l.news_version_id
        JOIN nifds.news_items i ON i.id=v.news_item_id
        WHERE c.instrument_id=ANY(%(members)s) AND i.source_id=%(source)s
        AND c.cluster_version='synthetic-v1' AND c.created_at<=%(at)s
        AND c.first_available_at::date=%(day)s AND c.first_available_at<=%(at)s
        AND v.available_at<=%(at)s AND l.linked_at<=%(at)s AND l.relation!='DUPLICATE'
        ORDER BY c.id,v.available_at DESC,v.revision DESC,v.id) latest WHERE quality='VALID'""",
        dict(
            members=[r["instrument_id"] for r in rows], source=SOURCE, at=as_of, day=anchor.date()
        ),
    ).fetchall()
    details = regime(
        anchor,
        [r["prices"] or [] for r in rows],
        len(rows),
        abnormal=any(r["abnormal"] for r in rows),
        material=any((v["extraction"].get("annual_scale") or 0) >= 0.03 for v in versions),
    )
    details["versions"] = [str(v["version"]) for v in versions]
    label = details["label"]
    result = MarketContext(
        as_of=rows[0]["stamp"],
        universe=universe,
        observed=len(moves),
        total=len(rows),
        breadth=breadth,
        regime=label,
        rule_version=RULE,
        rows=output,
        request_id=request.state.rid,
    )
    return result, details


@router.get("/v2/models", operation_id="listModels")
def models(
    request: Request,
    db: DB,
    user: User,
    deployment_scope: str | None = None,
    status: ModelStatus | None = None,
    cursor: Cursor = None,
    limit: Limit = 50,
) -> Page[Model]:
    window = Window(cursor, limit, "models", deployment_scope, status)
    rows = db.execute(
        """SELECT m.id,m.name,m.deployment_scope,m.status,m.version,m.reference_kind,
        m.horizons_minutes,m.manifest_sha256,m.training_cutoff,e.id AS latest_evaluation_id,
        jsonb_build_object('outcome',coalesce(e.outcome,'NOT_EVALUATED'),
        'research_only',NOT (m.horizons_minutes <@ ARRAY[5,15])) AS gate_summary
        FROM nifds.model_versions m LEFT JOIN LATERAL (
            SELECT id,outcome FROM nifds.model_evaluations WHERE model_id=m.id
            AND evaluated_at<=%(at)s ORDER BY evaluated_at DESC,id DESC LIMIT 1) e ON true
        WHERE m.id>%(key)s AND m.created_at<=%(at)s
        AND (%(scope)s::text IS NULL OR m.deployment_scope=%(scope)s)
        AND (%(status)s::text IS NULL OR m.status=%(status)s)
        ORDER BY m.id LIMIT %(size)s""",
        dict(at=window.at, key=window.key, scope=deployment_scope, status=status, size=limit + 1),
    ).fetchall()
    return window.page(request, rows)


@router.get("/v2/audit/events", operation_id="listAuditEvents")
def audit(
    request: Request,
    db: DB,
    user: User,
    start: AwareDatetime | None = Query(None, alias="from"),
    to: AwareDatetime | None = None,
    request_id: UUID | None = None,
    cursor: Cursor = None,
    limit: Limit = 50,
) -> Page[AuditEvent]:
    if "owner" not in user["roles"]:
        raise Failure(403, "FORBIDDEN", "Owner required.")
    if start and to and start >= to:
        raise Failure(422, "INVALID_WINDOW", "Use an increasing time window.")
    window = Window(cursor, limit, "audit", start, to, request_id)
    rows = db.execute(
        """SELECT id,actor_id,request_id,action,entity_type,entity_id,
        occurred_at,outcome,redacted_details FROM nifds.audit_events
        WHERE occurred_at<=%(at)s AND (%(start)s::timestamptz IS NULL OR occurred_at>=%(start)s)
        AND (%(end)s::timestamptz IS NULL OR occurred_at<%(end)s)
        AND (%(rid)s::uuid IS NULL OR request_id=%(rid)s)
        AND (%(before)s::timestamptz IS NULL OR (occurred_at,id)<(%(before)s,%(key)s))
        ORDER BY occurred_at DESC,id DESC LIMIT %(size)s""",
        dict(
            at=window.at,
            start=start,
            end=to,
            rid=request_id,
            before=window.time,
            key=window.key,
            size=limit + 1,
        ),
    ).fetchall()
    for row in rows:
        details = row.pop("redacted_details")
        row["details"] = {
            k: details[k]
            for k in ("version", "count")
            if isinstance(details, dict) and type(details.get(k)) is int
        }
    return window.page(request, rows, "occurred_at")


@router.get("/v2/system/status", operation_id="getSystemStatus")
def status(db: DB, user: User) -> SystemStatus:
    now = datetime.now(UTC)
    permitted = bool(grant(db, "DISPLAY"))
    last = (
        db.execute(
            """SELECT max(available_at) AS stamp FROM nifds.market_bars
        WHERE source_id=%s AND available_at<=%s AND quality='VALID' AND is_final""",
            (SOURCE, now),
        ).fetchone()["stamp"]
        if permitted
        else None
    )
    reasons = ["OFFLINE_REPLAY"] if last else ["NO_DATA" if permitted else "DISPLAY_DENIED"]
    worker = db.execute(
        "SELECT last_seen, now()-last_seen<interval '60 seconds' healthy FROM nifds.worker_health"
    ).fetchone()
    return SystemStatus(
        checked_at=now,
        session_state="CLOSED",
        system_state="CLOSED" if last else "UNAVAILABLE",
        mode="OFFLINE",
        paper_entry_allowed=False,
        active_model_id=(
            db.execute(
                "SELECT id FROM nifds.model_versions WHERE status='CHAMPION' ORDER BY version DESC,id LIMIT 1"
            ).fetchone()
            or {}
        ).get("id"),
        reason_codes=reasons,
        components=[
            dict(
                component="replay",
                status="HEALTHY" if last else "UNAVAILABLE",
                last_heartbeat_at=None,
                latest_available_at=last,
                reason_codes=reasons,
            ),
            dict(
                component="research_worker",
                status="HEALTHY" if worker["healthy"] else "UNAVAILABLE",
                last_heartbeat_at=worker["last_seen"] if worker["last_seen"].year > 2000 else None,
                latest_available_at=None,
                reason_codes=[] if worker["healthy"] else ["WORKER_OFFLINE"],
            ),
            dict(
                component="live_feed",
                status="DISABLED",
                last_heartbeat_at=None,
                latest_available_at=None,
                reason_codes=["OFFLINE_ONLY"],
            ),
        ],
    )


@router.get(
    "/v2/forecasts/{forecast_id}/export", operation_id="exportForecast", response_model=Export
)
def export_forecast(request: Request, db: DB, user: User, forecast_id: UUID):
    saved = db.execute(
        """SELECT f.payload_sha256,d.payload FROM nifds.forecasts f
        JOIN nifds.issue_documents d ON f.id=d.forecast_id WHERE f.id=%s AND issued_at<=now()""",
        (forecast_id,),
    ).fetchone()
    if not saved:
        raise Failure(404, "NOT_FOUND", "No such issuance.")
    rights = {p: str(g) for p in ("DISPLAY", "EXPORT") if (g := grant(db, p))}
    issue = Forecast.model_validate(saved["payload"])
    # Verify either the frozen fixture or an immutable replay issue with complete feature lineage.
    try:
        expected = (request.app.state.settings.artifact_dir / "forecast_example.json").read_bytes()
    except OSError:
        expected = None
    allowed = (
        len(rights) == 2
        and expected is not None
        and saved["payload_sha256"] == sha256(expected).hexdigest()
        and issue == Forecast.model_validate_json(expected)
        and "ILLUSTRATIVE_FIXTURE" in issue.reason_codes
        and bool(issue.evidence)
        and all(
            db.execute(
                """SELECT 1 FROM nifds.forecast_evidence e
            JOIN nifds.news_versions v ON e.news_version_id=v.id
            JOIN nifds.news_items i ON v.news_item_id=i.id
            WHERE e.id=%s AND e.forecast_id=%s AND v.id=%s AND i.source_id=%s
            AND v.available_at=e.available_at AND e.available_at=%s AND e.observation=%s
            AND v.quality='VALID'""",
                (e.id, issue.id, e.source_id, SOURCE, e.available_at, e.observation),
            ).fetchone()
            for e in issue.evidence
        )
    )
    replay_issue = "SYNTHETIC_REPLAY" in issue.reason_codes
    lineage = None
    if replay_issue and len(rights) == 2 and issue.prediction and len(issue.evidence) == 1:
        evidence = issue.evidence[0]
        row = db.execute(
            """SELECT s.lineage,s.payload_sha256 FROM nifds.forecast_evidence e
            JOIN nifds.feature_snapshots s ON s.id=e.feature_snapshot_id WHERE e.forecast_id=%s AND
            e.id=%s AND s.id=%s AND s.instrument_id=%s AND s.as_of=%s AND e.available_at=s.as_of AND e.observation=%s""",
            (
                issue.id,
                evidence.id,
                issue.prediction.snapshot_id,
                issue.instrument_id,
                issue.as_of,
                evidence.observation,
            ),
        ).fetchone()
        if (
            row
            and row["payload_sha256"] in (canonical(row["lineage"]), fingerprint(row["lineage"]))
            and saved["payload_sha256"]
            in (canonical(saved["payload"]), fingerprint(saved["payload"]))
        ):
            allowed = True
            lineage = row["lineage"]
    now = datetime.now(UTC)
    digest = None
    if allowed:
        result = Export(
            resource_id=issue.id,
            synthetic=True,
            generated_at=now,
            redactions=[],
            manifest=dict(
                issuance=saved["payload"], issue_sha256=saved["payload_sha256"], lineage=lineage
            )
            if replay_issue
            else dict(issuance=saved["payload"], fixture_sha256=saved["payload_sha256"]),
            metrics={},
            assumptions=["Synthetic next-close policy. Fees, spread and slippage split 4:3:2."]
            if replay_issue
            else ["Frozen synthetic candle-close example."],
            limitations=["Simulation only. No live signal."]
            if replay_issue
            else ["Historical interface fixture only. No measured performance or live signal."],
            evidence=issue.evidence,
            request_id=request.state.rid,
        )
        digest = sha256(result.model_dump_json().encode()).hexdigest()
    db.execute(
        """INSERT INTO nifds.export_records
        (id,principal_id,checked_at,forecast_id,rights_snapshot,outcome,payload_sha256)
        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (
            uuid4(),
            user["id"],
            now,
            forecast_id,
            Jsonb(rights),
            "DELIVERED" if allowed else "DENIED",
            digest,
        ),
    )
    if not allowed:
        # Return the problem normally so the denied attempt commits with the transaction.
        return problem(request, Failure(403, "EXPORT_DENIED", "Evidence not cleared for export."))
    return result

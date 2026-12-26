"""Authenticated jobs, results and registry review."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, Field, StrictInt

from apps.api.access import DB, Failure, User, display, problem
from apps.api.models import Export, Model
from apps.api.mutations import Key, perform, require, version
from nifds.connectors.market import grant
from nifds.domain.forecast import Strict
from nifds.operations import audit
from nifds.research.protocol import (
    CODE,
    COMPARATOR,
    DATASET,
    METRIC,
    SUPPORT,
    canonical,
    template,
    valid,
)
from nifds.research.replay import fingerprint

router = APIRouter()
Kind = Literal["TRAIN", "BACKTEST", "EVALUATE", "ABLATION"]


class Create(Strict):
    dataset_id: UUID
    kind: Kind
    config: dict
    config_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    code_version: str


class Run(Strict):
    id: UUID
    dataset_id: UUID
    kind: Kind
    status: Literal["QUEUED", "RUNNING", "CANCEL_REQUESTED", "COMPLETED", "FAILED", "CANCELLED"]
    version: int
    created_at: AwareDatetime
    started_at: AwareDatetime | None
    completed_at: AwareDatetime | None
    progress_fraction: float
    artifact_uri: str | None
    failure_code: str | None
    request_id: UUID


class Version(Strict):
    expected_version: StrictInt = Field(ge=1)


class Review(Version):
    expected_champion_id: UUID | None
    evaluation_id: UUID
    reason: str = Field(min_length=10, max_length=2000)


def own(db, user, rid, lock=False):
    require(user, "researcher", "owner")
    row = db.execute(
        "SELECT * FROM nifds.research_runs WHERE id=%s FOR UPDATE"
        if lock
        else "SELECT * FROM nifds.research_runs WHERE id=%s",
        (rid,),
    ).fetchone()
    if not row:
        raise Failure(404, "NOT_FOUND", "Unknown research run.")
    if row["requested_by"] != user["id"] and "owner" not in user["roles"]:
        raise Failure(403, "FORBIDDEN", "Private study.")
    return row


def summary(row, request):
    return Run(
        **{k: v for k, v in row.items() if k in Run.model_fields and k != "artifact_uri"},
        artifact_uri=f"/v2/research/runs/{row['id']}/export" if row["artifact_uri"] else None,
        request_id=request.state.rid,
    )


@router.get("/terminal/protocol", include_in_schema=False)
def protocol(
    db: DB,
    user: User,
    kind: Kind = "ABLATION",
    minutes: list[Literal["5", "15", "30", "60"]] = Query(["5", "15"], max_length=4),
    family: Literal["EVENT_ADJUSTMENT", "MARKET_BASELINE"] = "EVENT_ADJUSTMENT",
):
    require(user, "owner", "researcher")
    if len(set(minutes)) != len(minutes):
        raise Failure(422, "VALIDATION_ERROR", "Choose distinct horizons.")
    return template(kind, [int(x) for x in minutes], family)


@router.get("/terminal/history", include_in_schema=False)
def history(request: Request, db: DB, user: User):
    require(user, "owner", "researcher")
    return [
        summary(row, request)
        for row in db.execute(
            "SELECT * FROM nifds.research_runs WHERE requested_by=%s ORDER BY created_at DESC LIMIT 10",
            (user["id"],),
        )
    ]


@router.post(
    "/v2/research/runs", operation_id="createResearchRun", status_code=202, response_model=Run
)
def create(request: Request, response: Response, db: DB, user: User, key: Key, body: Create):
    require(user, "researcher", "owner")
    if not all(grant(db, p) for p in ("TRAIN", "STORE")):
        raise Failure(403, "RIGHTS_DENIED", "Training permission unavailable.")

    def enqueue():
        if (
            body.dataset_id != DATASET
            or body.code_version != CODE
            or not valid(body.config, body.config_sha256)
        ):
            raise Failure(
                422,
                "INVALID_PROTOCOL",
                "Use a supported immutable SIM protocol and its canonical digest.",
            )
        rid = uuid4()
        row = db.execute(
            """INSERT INTO nifds.research_runs
          (id,requested_by,dataset_id,kind,status,config,config_sha256,code_version,created_at)
          VALUES (%s,%s,%s,%s,'QUEUED',%s,%s,%s,now()) RETURNING *""",
            (rid, user["id"], DATASET, body.kind, Jsonb(body.config), body.config_sha256, CODE),
        ).fetchone()
        db.execute(
            """INSERT INTO nifds.trial_registry
            (run_id,protocol_sha256,split_sha256,primary_metric,comparator,locked_at,support_policy)
            VALUES (%s,%s,%s,%s,%s,clock_timestamp(),%s)""",
            (
                rid,
                body.config_sha256,
                canonical(body.config["splits"]),
                METRIC,
                COMPARATOR,
                Jsonb(SUPPORT),
            ),
        )
        audit(db, user["id"], request.state.rid, "RESEARCH_CREATE", "run", rid)
        return summary(row, request)

    result = perform(request, db, user, key, body, enqueue, 202)
    response.headers["Location"] = "/v2/research/runs/" + result["id"]
    return result


@router.get("/v2/research/runs/{run_id}", operation_id="getResearchRun")
def inspect_run(request: Request, db: DB, user: User, run_id: UUID) -> Run:
    return summary(own(db, user, run_id), request)


@router.post(
    "/v2/research/runs/{run_id}/cancel",
    operation_id="cancelResearchRun",
    status_code=202,
    response_model=Run,
)
def cancel(request: Request, db: DB, user: User, run_id: UUID, body: Version, key: Key):
    own(db, user, run_id)

    def change():
        row = own(db, user, run_id, True)
        version(row, body)
        if row["status"] not in {"QUEUED", "RUNNING"}:
            raise Failure(409, "STATE_CONFLICT", "Run cannot be cancelled.")
        updated = db.execute(
            """UPDATE nifds.research_runs SET version=version+1,
           status=CASE WHEN status='QUEUED' THEN 'CANCELLED' ELSE 'CANCEL_REQUESTED' END,
           completed_at=CASE WHEN status='QUEUED' THEN clock_timestamp() END WHERE id=%s RETURNING *""",
            (run_id,),
        ).fetchone()
        audit(db, user["id"], request.state.rid, "RESEARCH_CANCEL", "run", run_id)
        return summary(updated, request)

    return perform(request, db, user, key, body, change, 202)


@router.get("/v2/research/runs/{run_id}/export", operation_id="exportRun", response_model=Export)
def export(request: Request, response: Response, db: DB, user: User, run_id: UUID):
    run = own(db, user, run_id)
    if run["status"] != "COMPLETED":
        raise Failure(409, "STATE_CONFLICT", "Only completed runs have a report.")
    rights = {p: str(g) for p in ("DISPLAY", "EXPORT") if (g := grant(db, p))}
    result = None
    if len(rights) == 2:
        row = db.execute(
            "SELECT manifest,metrics,bundles FROM nifds.results WHERE run_id=%s", (run_id,)
        ).fetchone()
        if row and run["artifact_sha256"] in (canonical(row), fingerprint(row)):
            result = Export(
                resource_id=run_id,
                synthetic=True,
                generated_at=datetime.now(UTC),
                redactions=["weights", "principal", "free-text name", "source records"],
                manifest=row["manifest"]
                | dict(
                    run_id=str(run_id),
                    artifact_sha256=run["artifact_sha256"],
                    worker_elapsed_ms=round(
                        (run["completed_at"] - run["started_at"]).total_seconds() * 1000, 3
                    )
                    if run["started_at"]
                    else None,
                ),
                metrics=row["metrics"],
                request_id=request.state.rid,
                evidence=[],
                assumptions=[
                    "105 one-minute closes per synthetic session. Decision 5 seconds after close.",
                    "Next close after 250 ms delay, exit at target. Costs use basis points for both legs combined.",
                ],
                limitations=[
                    "Synthetic diagnostics only. Final test sealed. No production approval or live performance."
                ],
            )
            response.headers["Content-Disposition"] = f'attachment; filename="study-{run_id}.json"'
    db.execute(
        """INSERT INTO nifds.export_records
      (id,principal_id,checked_at,run_id,rights_snapshot,outcome,payload_sha256)
      VALUES (%s,%s,now(),%s,%s,%s,%s)""",
        (
            uuid4(),
            user["id"],
            run_id,
            Jsonb(rights),
            "REDACTED" if result else "DENIED",
            canonical(result.model_dump(mode="json")) if result else None,
        ),
    )
    if not result:
        return problem(
            request,
            Failure(403, "EXPORT_DENIED", "Source permission or report integrity check failed."),
        )
    return result


@router.post("/v2/models/{model_id}/promote", operation_id="promoteModel", response_model=Model)
def promote(request: Request, db: DB, user: User, model_id: UUID, body: Review, key: Key):
    require(user, "owner")
    display(db)
    if not grant(db, "TRAIN"):
        raise Failure(403, "RIGHTS_DENIED", "Training rights required.")
    if len(body.reason.strip()) < 10:
        raise Failure(422, "VALIDATION_ERROR", "Give a review reason.")

    def change():
        db.execute("SELECT nifds.lock_candidate(%s)", (model_id,))
        row = db.execute(
            """SELECT m.id,m.name,m.deployment_scope,m.status,m.version,m.reference_kind,m.horizons_minutes,
          m.manifest_sha256,m.training_cutoff,m.trained_run_id,r.artifact_sha256
          FROM nifds.model_versions m LEFT JOIN nifds.research_runs r ON r.id=m.trained_run_id WHERE m.id=%s""",
            (model_id,),
        ).fetchone()
        if not row:
            raise Failure(404, "NOT_FOUND", "Unknown model.")
        version(row, body)
        if not set(row["horizons_minutes"]) <= {5, 15}:
            raise Failure(422, "UNSUPPORTED_HORIZON", "Only 5 and 15 minute models qualify.")
        rid = row.pop("trained_run_id")
        digest = row.pop("artifact_sha256")
        artifact = db.execute(
            "SELECT manifest,metrics,bundles FROM nifds.results WHERE run_id=%s", (rid,)
        ).fetchone()
        if (
            not artifact
            or digest not in (canonical(artifact), fingerprint(artifact))
            or not any(
                row["manifest_sha256"]
                in (
                    canonical([str(rid), k, canonical(m)]),
                    fingerprint([str(rid), k, fingerprint(m)]),
                )
                for k, m in artifact["bundles"].items()
            )
            or not db.execute(
                "SELECT nifds.review(%s,%s,%s,%s,%s) ok",
                (
                    model_id,
                    body.expected_version,
                    body.expected_champion_id,
                    body.evaluation_id,
                    user["id"],
                ),
            ).fetchone()["ok"]
        ):
            raise Failure(
                409, "GATE_FAILED", "Review state, artifact or evaluation does not qualify."
            )
        row.update(
            version=row["version"] + 1,
            status="CHAMPION",
            latest_evaluation_id=body.evaluation_id,
            gate_summary=dict(outcome="PASS", research_only=False),
        )
        audit(
            db,
            user["id"],
            request.state.rid,
            "MODEL_PROMOTE",
            "model",
            model_id,
            dict(
                reason_sha256=fingerprint(body.reason),
                previous=str(body.expected_champion_id),
                version=row["version"],
            ),
        )
        return row

    return perform(request, db, user, key, body, change)

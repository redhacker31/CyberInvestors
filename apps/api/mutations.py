"""Deduplicate successful writes in the same transaction as domain changes."""

from typing import Annotated
from uuid import uuid4

from fastapi import Header
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

from apps.api.access import Failure
from nifds.research.replay import fingerprint

Key = Annotated[
    str, Header(alias="Idempotency-Key", min_length=8, max_length=128, pattern=r"^[!-~]+$")
]


def require(user, *roles):
    if not set(roles).intersection(user["roles"]):
        raise Failure(403, "FORBIDDEN", "This role cannot perform that operation.")


def version(row, body):
    if row["version"] != body.expected_version:
        raise Failure(409, "VERSION_CONFLICT", "Refresh the current version first.")


def perform(request, db, user, key, body, run, status=200):
    route = request.scope["route"].path.format(**request.path_params)
    identity = (user["id"], route, key)
    digest = fingerprint(body.model_dump(mode="json"))
    if not db.execute(
        "SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) ok", (str(identity),)
    ).fetchone()["ok"]:
        raise Failure(409, "REQUEST_IN_PROGRESS", "Retry with the same key.")
    row = db.execute(
        """SELECT * FROM nifds.idempotency_records WHERE principal_id=%s AND route=%s
        AND idempotency_key=%s AND expires_at>now()""",
        identity,
    ).fetchone()
    emergency = route == "/v2/paper/control" and getattr(body, "action", None) in ("PAUSE", "KILL")
    if not emergency:
        method = (
            ("STUDY_REPLAY" if route == "/v2/research/runs" else "REPLAY")
            if row
            else request.method
        )
        request.app.state.budget.charge(user["budget_id"], method, route)
    if row:
        if row["request_sha256"] != digest:
            raise Failure(409, "IDEMPOTENCY_CONFLICT", "Key already used for a different payload.")
        if row["status"] != "COMPLETED":
            raise Failure(409, "REQUEST_IN_PROGRESS", "Retry with the same key.")
        value = row["response_body"]
        if "request_id" in value:
            value["request_id"] = str(request.state.rid)
        return value
    value = jsonable_encoder(run())
    db.execute(
        """INSERT INTO nifds.idempotency_records VALUES
        (%s,%s,%s,%s,%s,'COMPLETED',%s,%s,now(),now()+interval '24 hours')
        ON CONFLICT (principal_id,route,idempotency_key) DO UPDATE SET
        request_sha256=excluded.request_sha256,status='COMPLETED',response_status=excluded.response_status,
        response_body=excluded.response_body,created_at=excluded.created_at,expires_at=excluded.expires_at""",
        (uuid4(), *identity, digest, status, Jsonb(value)),
    )
    return value

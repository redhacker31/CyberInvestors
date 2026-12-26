import logging
import math
from collections import deque
from contextlib import ExitStack
from hashlib import sha256
from http import HTTPStatus
from threading import Lock
from time import monotonic
from typing import Annotated

import psycopg
from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg_pool import PoolTimeout

from nifds.connectors.market import grant


class Failure(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message


def database(request: Request):
    with ExitStack() as stack:
        try:
            conn = stack.enter_context(request.app.state.pool.connection(timeout=3))
        except (psycopg.Error, PoolTimeout) as exc:
            raise Failure(503, "NOT_READY", "Database temporarily unavailable.") from exc
        try:
            yield conn
        except psycopg.Error as exc:
            logging.getLogger("uvicorn.error").error(
                "SQLSTATE=%s request_id=%s", exc.sqlstate, request.state.rid
            )
            raise


DB = Annotated[psycopg.Connection, Depends(database, scope="function")]
bearer = HTTPBearer(auto_error=False, scheme_name="BearerToken")


def authenticated(db, credentials):
    if credentials:
        digest = sha256(credentials.credentials.encode()).hexdigest()
        row = db.execute(
            """SELECT p.id,p.roles FROM nifds.api_tokens t
            JOIN nifds.principals p ON p.id=t.principal_id
            WHERE token_hash=%s AND revoked_at IS NULL AND expires_at>now() AND p.active""",
            (digest,),
        ).fetchone()
        if row:
            return row | {"budget_id": digest}
    raise Failure(401, "UNAUTHORIZED", "A valid bearer token is required.")


class Budget:
    """One local API process. Never persist raw bearer values."""

    def __init__(self):
        self.events = {}
        self.lock = Lock()

    def charge(self, principal, method, path):
        special = {
            "POST_BASE": ("submission", 240),
            "WS_AUTH": ("ws-auth", 24),
            "WS_FAIL": ("ws-failed", 8),
            "REPLAY": ("replay", 12),
            "STUDY_REPLAY": ("study-replay", 4),
        }
        category, limit = (
            ("read", 600)
            if method == "GET"
            else ("study", 2)
            if path == "/v2/research/runs"
            else ("clock", 180)
            if path == "/terminal/advance"
            else ("write", 10)
        )
        category, limit = special.get(method, (category, limit))
        with self.lock:
            now = monotonic()
            if len(self.events) > 500:
                self.events = {k: q for k, q in self.events.items() if q and now - q[-1] < 60}
            q = self.events.setdefault((principal, category), deque())
            while q and now - q[0] >= 60:
                q.popleft()
            if len(q) >= limit or (category == "read" and len(q) >= 60 and now - q[-60] < 1):
                wait = 60 - (now - q[0]) if len(q) >= limit else 1 - (now - q[-60])
                error = Failure(429, "RATE_LIMITED", "Wait before repeating this operation.")
                error.retry = max(1, math.ceil(wait))
                raise error
            q.append(now)


async def authorized(
    request: Request, db: DB, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)
):
    from starlette.concurrency import run_in_threadpool

    user = await run_in_threadpool(authenticated, db, credentials)
    path = request.url.path
    if request.method == "POST":
        if path == "/v2/paper/control":
            raw = await request.body()
            if len(raw) <= 65536:
                import json

                try:
                    body = json.loads(raw)
                except (ValueError, UnicodeDecodeError):
                    body = None
                if isinstance(body, dict) and body.get("action") in ("PAUSE", "KILL"):
                    from apps.api.paper import Control

                    try:
                        Control.model_validate(body)
                    except ValueError:
                        pass
                    else:
                        return user
        request.app.state.budget.charge(user["budget_id"], "POST_BASE", path)
    else:
        request.app.state.budget.charge(user["budget_id"], request.method, path)
    return user


User = Annotated[dict, Depends(authorized, scope="function")]


def display(db):
    if not grant(db, "DISPLAY"):
        raise Failure(403, "DISPLAY_DENIED", "Offline source unavailable for display.")


def problem(request, exc):
    body = dict(
        type="urn:nifds:problem:" + exc.code.lower().replace("_", "-"),
        title=HTTPStatus(exc.status).phrase,
        status=exc.status,
        detail=exc.message,
        code=exc.code,
        request_id=str(request.state.rid),
    )
    return JSONResponse(
        body,
        status_code=exc.status,
        media_type="application/problem+json",
        headers={"WWW-Authenticate": "Bearer"}
        if exc.status == 401
        else {"Retry-After": str(exc.retry)}
        if exc.status == 429
        else {},
    )

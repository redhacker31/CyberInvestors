"""Shared synthetic paper controls. Only the internal replay policy creates orders."""

from datetime import UTC, datetime
from functools import lru_cache
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import Field, StrictBool, StrictInt

from apps.api.access import DB, Failure, User, display
from apps.api.models import Page
from apps.api.mutations import Key, perform, require, version
from apps.api.paging import Cursor, Limit, Window
from apps.api.research import Version
from nifds.connectors.market import grant, identity
from nifds.db import ready
from nifds.domain.forecast import Strict
from nifds.domain.paper import CAPITAL, date_times, guards
from nifds.paper_store import LIMITS, POLICY, apply, consistent, money, read, replay, stress
from nifds.transport import StudyResponse

router = APIRouter()
Status = Literal[
    "CREATED",
    "ACCEPTED",
    "PARTIALLY_FILLED",
    "FILLED",
    "CANCEL_REQUESTED",
    "CANCELLED",
    "REJECTED",
    "EXPIRED",
]


class Order(Strict):
    id: UUID
    account_id: UUID
    decision_id: UUID
    instrument_id: UUID
    side: Literal["BUY", "SELL"]
    order_type: Literal["IMMEDIATE", "PASSIVE_SCENARIO"]
    quantity: int
    filled_quantity: int
    status: Status
    submitted_at: datetime
    arrival_at: datetime
    limit_price: str | None
    version: int


class Control(Version):
    action: Literal["START", "PAUSE", "KILL", "RESUME"]
    reason: str = Field(min_length=3, max_length=1000)


class Advance(Version):
    action: Literal["LIQUIDATE", "STEP", "CONFIG", "RESET", "STALE", "NEWS"]
    key: Literal["event5", "event15", "market5", "market15"] = "event15"
    cost: StrictInt = 9
    confirm: StrictBool = False


class Position(Strict):
    instrument_id: UUID
    quantity: int
    average_cost: str
    mark_price: str | None
    mark_at: datetime | None
    unrealized_pnl: str | None
    mark_status: Literal["FRESH", "STALE", "UNAVAILABLE"]


class Account(Strict):
    id: UUID
    currency: Literal["INR"]
    initial_cash: str
    cash: str
    marked_equity: str | None
    control_state: Literal["RUNNING", "PAUSED", "KILLED"]
    version: int
    positions: list[Position]
    risk_config: dict
    entry_allowed: bool
    reason_codes: list[str]
    checked_at: datetime


class Risk(Strict):
    account_id: UUID
    checked_at: datetime
    policy_version: str
    gross_fraction: float | None
    weekly_return: float | None
    drawdown: float | None
    max_correlation: float | None
    shock_loss_inr: str | None
    entry_allowed: bool
    reasons: list[str]
    request_id: UUID


def reasons(db, aid, s):
    return (
        guards(s)
        + ([] if s["status"] == "RUNNING" else [s["status"]])
        + ([] if consistent(db, aid, s) else ["RECONCILIATION_FAILED"])
        + ([] if grant(db, "TRAIN") and grant(db, "STORE") else ["PERMISSION_UNAVAILABLE"])
    )


def account(db, aid, s):
    at = date_times(replay())[s["index"]]
    quotes = replay()["candles"][at]
    codes = reasons(db, aid, s)
    stale = s["stale"] or not grant(db, "DISPLAY")
    return Account(
        id=aid,
        currency="INR",
        initial_cash=money(CAPITAL),
        cash=money(s["cash"]),
        marked_equity=None if stale else money(s["equity"]),
        control_state=s["status"],
        version=s["version"],
        positions=[
            Position(
                instrument_id=identity(n),
                quantity=p["qty"],
                average_cost=money(p["entry"]),
                mark_price=None if stale else money(quotes[n][3]),
                mark_at=None if stale else at,
                unrealized_pnl=None if stale else money((quotes[n][3] - p["entry"]) * p["qty"]),
                mark_status="STALE" if stale else "FRESH",
            )
            for n, p in s["holdings"].items()
        ],
        risk_config=LIMITS
        | dict(
            clock=at,
            study=s["key"],
            cost_bp=s["cost"],
            shocks_paise=None if stale else stress(s, replay()),
        ),
        entry_allowed=not codes,
        reason_codes=codes,
        checked_at=datetime.now(UTC),
    )


@router.get("/v2/paper/account", operation_id="getPaperAccount")
def get_account(db: DB, user: User) -> Account:
    display(db)
    return account(db, *read(db))


def _max_position_correlation(s, data, lookback=60):
    """Compute highest pairwise return correlation across currently held symbols."""
    import math

    names = sorted(s["holdings"])
    if len(names) < 2 or s["stale"]:
        return None
    times = date_times(data)
    end = s["index"]
    start = max(0, end - lookback)
    if end - start < 10:
        return None
    series = {}
    for name in names:
        closes = [data["candles"][times[i]][name][3] for i in range(start, end + 1)]
        rets = [math.log(b / a) for a, b in zip(closes, closes[1:], strict=False) if a > 0 and b > 0]
        if len(rets) < 10:
            return None
        mean = sum(rets) / len(rets)
        centered = [r - mean for r in rets]
        var = sum(c * c for c in centered)
        if var <= 0:
            continue
        series[name] = (centered, math.sqrt(var))
    pairs = list(series.values())
    if len(pairs) < 2:
        return None
    best = None
    for i in range(len(pairs)):
        a, sa = pairs[i]
        for j in range(i + 1, len(pairs)):
            b, sb = pairs[j]
            if len(a) != len(b):
                continue
            corr = sum(x * y for x, y in zip(a, b, strict=True)) / (sa * sb)
            if math.isfinite(corr):
                corr = max(-1.0, min(1.0, corr))
                best = corr if best is None else max(best, corr)
    return round(best, 4) if best is not None else None


@router.get("/v2/paper/risk", operation_id="getPaperRisk")
def risk(request: Request, db: DB, user: User) -> Risk:
    display(db)
    aid, s = read(db)
    codes = reasons(db, aid, s)
    loss = stress(s, replay())
    return Risk(
        account_id=aid,
        checked_at=datetime.now(UTC),
        policy_version=POLICY,
        request_id=request.state.rid,
        entry_allowed=not codes,
        reasons=codes,
        max_correlation=_max_position_correlation(s, replay()),
        gross_fraction=None if s["stale"] else 1 - s["cash"] / s["equity"],
        weekly_return=None if s["stale"] else s["equity"] / CAPITAL - 1,
        drawdown=None if s["stale"] else 1 - s["equity"] / s["peak"],
        shock_loss_inr=None if loss is None else money(max(loss.values())),
    )


@router.get("/v2/paper/orders", operation_id="listPaperOrders")
def orders(
    request: Request,
    db: DB,
    user: User,
    status: Status | None = None,
    cursor: Cursor = None,
    limit: Limit = 50,
) -> Page[Order]:
    display(db)
    aid, _ = read(db)
    window = Window(cursor, limit, "paper", status, aid)
    rows = db.execute(
        """SELECT id,account_id,decision_id,instrument_id,side,order_type,quantity,filled_quantity,
        status,submitted_at,arrival_at,limit_price::text,version FROM nifds.paper_orders WHERE account_id=%(account)s
        AND (%(state)s::text IS NULL OR status=%(state)s)
        AND (%(before)s::timestamptz IS NULL OR (submitted_at,id)<(%(before)s,%(key)s))
        ORDER BY submitted_at DESC,id DESC LIMIT %(limit)s""",
        dict(account=aid, state=status, before=window.time, key=window.key, limit=limit + 1),
    ).fetchall()
    return window.page(request, rows, "submitted_at")


def update(request, db, user, key, body):
    require(user, "owner", "operator")
    if body.action in ("RESUME", "RESET", "LIQUIDATE"):
        require(user, "owner")
    if body.action not in ("PAUSE", "KILL"):
        display(db)
        if not all(grant(db, p) for p in ("STORE", "TRAIN")):
            raise Failure(403, "RIGHTS_DENIED", "Replay permission unavailable.")
        try:
            ok = ready(db, request.app.state.settings)
        except OSError:
            ok = False
        if not ok:
            raise Failure(503, "NOT_READY", "The simulation is unavailable.")

    def change():
        aid, s = read(db, True)
        version(s, body)
        try:
            aid, s = apply(
                db,
                aid,
                s,
                body.action,
                body.model_dump() | {"version": s["version"]},
                user["id"],
                request.state.rid,
            )
        except ValueError as exc:
            raise Failure(409, "STATE_CONFLICT", str(exc)) from exc
        if isinstance(body, Advance):
            return s
        return account(db, aid, s)

    return perform(request, db, user, key, body, change)


@router.post("/v2/paper/control", operation_id="controlPaperAccount", response_model=Account)
def control(request: Request, db: DB, user: User, key: Key, body: Control):
    if len(body.reason.strip()) < 3:
        raise Failure(422, "INVALID_REASON", "Give a control reason.")
    return update(request, db, user, key, body)


@router.post("/terminal/advance", include_in_schema=False)
def advance(request: Request, db: DB, user: User, key: Key, body: Advance):
    return update(request, db, user, key, body)


@router.get("/terminal/state", include_in_schema=False)
def state(db: DB, user: User):
    display(db)
    aid, s = read(db)
    return dict(state=s, roles=user["roles"], reconciled=consistent(db, aid, s))


@lru_cache(maxsize=1)
def study_bytes():
    # Only the deterministic fixture is cached. Permission checks still run for every request.
    return StudyResponse(replay())


@router.get("/terminal/study", include_in_schema=False)
def study_data(request: Request, db: DB, user: User):
    display(db)
    if not grant(db, "TRAIN"):
        raise Failure(403, "RIGHTS_DENIED", "Replay permission unavailable.")
    body, headers = study_bytes().respond(request.headers.get("accept-encoding"))
    return Response(content=body, headers=headers, media_type="application/json")

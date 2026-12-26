import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from uuid import UUID, uuid4

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import AwareDatetime
from starlette.exceptions import HTTPException

from apps.api import paper, research, terminal
from apps.api.access import DB, Budget, Failure, User, display, problem
from apps.api.insights import router
from apps.api.models import BarWindow, Health, InstrumentPage, Watchlist, WatchlistUpdate
from apps.api.paging import Window
from nifds.config import Settings
from nifds.connectors.market import SOURCE
from nifds.db import ready
from nifds.domain.forecast import Forecast
from nifds.operations import audit
from nifds.paper_store import restart
from nifds.version import VERSION


def watchlist(db, principal, lock=False):
    sql = """SELECT id,name,version,updated_at FROM nifds.watchlists
    WHERE principal_id=%s AND name='default'"""
    row = db.execute(sql + (" FOR UPDATE" if lock else " FOR SHARE"), (principal,)).fetchone()
    if row is None:
        raise Failure(404, "NOT_FOUND", "No default watchlist.")
    row["instrument_ids"] = [
        r["instrument_id"]
        for r in db.execute(
            "SELECT instrument_id FROM nifds.watchlist_items WHERE watchlist_id=%s ORDER BY ordinal",
            (row["id"],),
        )
    ]
    return row


def create_app(settings: Settings | None = None):
    @asynccontextmanager
    async def lifespan(app):
        cfg = settings or Settings()
        app.state.settings = cfg
        app.state.budget = Budget()
        with ConnectionPool(
            cfg.database_url.get_secret_value(),
            min_size=1,
            max_size=6,
            kwargs={
                "row_factory": dict_row,
                "connect_timeout": 3,
                "options": "-c timezone=UTC -c statement_timeout=5000",
            },
            open=False,
        ) as pool:
            app.state.pool = pool
            app.state.stream = terminal.StreamHub(pool)
            with pool.connection(timeout=5) as db:
                restart(db)
            # Prepare the public synthetic fixture once before concurrent requests arrive.
            # Per-user display and research grants are still checked at the endpoint.
            paper.study_bytes()
            async with app.state.stream.run(cfg.database_url.get_secret_value()):
                yield

    app = FastAPI(title="CYBERINVESTORS | Offline research", version=VERSION, lifespan=lifespan)
    app.include_router(terminal.router)
    app.include_router(router)
    app.include_router(paper.router)
    app.include_router(research.router)
    app.add_exception_handler(Failure, problem)

    @app.middleware("http")
    async def trace(request, call_next):
        try:
            request.state.rid = UUID(request.headers.get("x-request-id", ""))
        except ValueError:
            request.state.rid = uuid4()
        start = time.monotonic()
        try:
            response = await call_next(request)
        except Exception as exc:
            logging.getLogger("uvicorn.error").error(
                "handler=%s request_id=%s sqlstate=%s",
                type(exc).__name,
                request.state.rid,
                getattr(exc, "sqlstate", None),
            )
            response = problem(
                request,
                Failure(
                    500,
                    "INTERNAL_ERROR",
                    "Operation failed. Check the request ID in the server log.",
                ),
            )
        route = getattr(request.scope.get("route"), "path", "unmatched")
        # Only a server-defined route template may appear in the log.
        logging.getLogger("uvicorn.error").info(
            "%s",
            json.dumps(
                dict(
                    event="request",
                    request_id=str(request.state.rid),
                    route=route,
                    status=response.status_code,
                    elapsed_ms=round((time.monotonic() - start) * 1000, 3),
                )
            ),
        )

        response.headers["X-Request-ID"] = str(request.state.rid)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-CyberInvestors-Mode"] = "offline"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return problem(
            request, Failure(422, "VALIDATION_ERROR", "Check request fields, units and timestamps.")
        )

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return problem(
            request, Failure(exc.status_code, "HTTP_ERROR", HTTPStatus(exc.status_code).phrase)
        )

    @app.get("/healthz", operation_id="healthz")
    def health(request: Request) -> Health:
        return Health(status="OK", request_id=request.state.rid)

    @app.get("/readyz", operation_id="readyz")
    def readiness(request: Request, db: DB) -> Health:
        try:
            if ready(db, request.app.state.settings):
                return health(request)
        except OSError:
            pass
        raise Failure(503, "NOT_READY", "Schema or offline artifacts unavailable.")

    @app.get("/v2/instruments", operation_id="listInstruments")
    def instruments(
        request: Request,
        db: DB,
        user: User,
        search: str = Query("", max_length=100),
        as_of: AwareDatetime | None = None,
        cursor: str | None = Query(None, max_length=512),
        limit: int = Query(50, ge=1, le=200),
    ) -> InstrumentPage:
        window = Window(cursor, limit, "instruments", search, at=as_of)
        at = window.at
        rows = db.execute(
            """SELECT i.id,i.display_name AS name,i.currency,i.isin,i.exchange,i.segment,
           a.symbol,a.tick_size::text,a.lot_size,a.valid_from AS alias_valid_from,a.valid_to AS alias_valid_to
           FROM nifds.instruments i JOIN LATERAL (
            SELECT * FROM nifds.instrument_aliases WHERE instrument_id=i.id AND provider='fixture'
            AND valid_from<=%s AND recorded_at<=%s AND (valid_to IS NULL OR valid_to>%s)
            ORDER BY valid_from DESC,recorded_at DESC,id LIMIT 1) a ON true
           WHERE (i.retired_at IS NULL OR i.retired_at>%s) AND i.id>%s
           AND strpos(lower(a.symbol||' '||i.display_name),lower(%s))>0
           ORDER BY i.id LIMIT %s""",
            (at, at, at, at, window.key, search, limit + 1),
        ).fetchall()
        return InstrumentPage(**window.page(request, rows))

    @app.get("/v2/watchlists/default", operation_id="getDefaultWatchlist")
    def get_list(db: DB, user: User) -> Watchlist:
        return Watchlist(**watchlist(db, user["id"]))

    @app.put("/v2/watchlists/default", operation_id="replaceDefaultWatchlist")
    def update_list(request: Request, db: DB, user: User, body: WatchlistUpdate) -> Watchlist:
        if not {"operator", "owner"}.intersection(user["roles"]):
            raise Failure(403, "FORBIDDEN", "Operator or owner required.")
        row = watchlist(db, user["id"], lock=True)
        if row["version"] != body.expected_version:
            raise Failure(409, "VERSION_CONFLICT", "Refresh the watchlist first.")
        ids = body.instrument_ids
        db.execute("SELECT nifds.lock_instruments(%s::uuid[])", (ids,))
        count = db.execute(
            """SELECT count(DISTINCT id) AS n FROM (SELECT i.id FROM nifds.instruments i
            JOIN nifds.instrument_aliases a ON i.id=a.instrument_id
            WHERE i.id=ANY(%s::uuid[]) AND (i.retired_at IS NULL OR i.retired_at>now())
            AND a.provider='fixture' AND a.valid_from<=now() AND a.recorded_at<=now()
            AND (a.valid_to IS NULL OR a.valid_to>now())) locked""",
            (ids,),
        ).fetchone()["n"]
        if count != len(ids):
            raise Failure(422, "UNKNOWN_INSTRUMENT", "Choose active instruments.")
        db.execute("DELETE FROM nifds.watchlist_items WHERE watchlist_id=%s", (row["id"],))
        db.execute(
            """INSERT INTO nifds.watchlist_items SELECT %s,id,ord-1
                   FROM unnest(%s::uuid[]) WITH ORDINALITY AS u(id,ord)""",
            (row["id"], ids),
        )
        db.execute(
            """UPDATE nifds.watchlists SET version=version+1,updated_at=clock_timestamp()
            WHERE id=%s""",
            (row["id"],),
        )
        details = {"version": row["version"] + 1, "count": len(ids)}
        audit(
            db, user["id"], request.state.rid, "WATCHLIST_REPLACE", "watchlist", row["id"], details
        )
        return get_list(db, user)

    @app.get("/v2/market/bars", operation_id="getBars")
    def bars(
        request: Request,
        db: DB,
        user: User,
        instrument_id: UUID,
        start: AwareDatetime,
        end: AwareDatetime,
        as_of: AwareDatetime,
    ) -> BarWindow:
        display(db)
        start, end, as_of = (t.astimezone(UTC) for t in (start, end, as_of))
        minute = timedelta(minutes=1)
        if (
            any(t.second or t.microsecond for t in (start, end))
            or not start < end <= start + 1000 * minute
            or end > as_of
        ):
            raise Failure(
                422, "INVALID_WINDOW", "Use 1–1000 whole minutes ending at or before as_of."
            )
        if not db.execute(
            "SELECT 1 FROM nifds.instruments WHERE id=%s", (instrument_id,)
        ).fetchone():
            raise Failure(404, "NOT_FOUND", "Unknown instrument.")
        results = db.execute(
            """WITH known AS (
          SELECT DISTINCT ON (bar_start) * FROM nifds.market_bars
          WHERE instrument_id=%s AND source_id=%s AND bar_start>=%s AND bar_start<%s AND available_at<=%s
          ORDER BY bar_start,revision DESC)
          SELECT bar_start AS start,bar_end AS "end",available_at,open_price::text AS open,
          high_price::text AS high,low_price::text AS low,close_price::text AS close,
          volume,revision,adjustment_version FROM known
          WHERE quality='VALID' AND is_final ORDER BY bar_start""",
            (instrument_id, SOURCE, start, end, as_of),
        ).fetchall()
        observed = {r["start"] for r in results}
        missing = [
            start + i * minute
            for i in range((end - start) // minute)
            if start + i * minute not in observed
        ]
        return BarWindow(
            instrument_id=instrument_id,
            as_of=as_of,
            bars=results,
            missing_starts=missing,
            request_id=request.state.rid,
        )

    @app.get("/v2/forecasts/latest", operation_id="getLatestForecast")
    def latest(db: DB, user: User, instrument_id: UUID, horizon_minutes: int) -> Forecast:
        display(db)
        if horizon_minutes not in (5, 15):
            raise Failure(422, "INVALID_HORIZON", "Choose 5 or 15 minutes.")
        now = datetime.now(UTC)
        row = db.execute(
            """SELECT d.payload FROM nifds.forecasts f JOIN nifds.issue_documents d
            ON f.id=d.forecast_id WHERE instrument_id=%s AND horizon_minutes=%s AND issued_at<=%s
            ORDER BY issued_at DESC,f.id DESC LIMIT 1""",
            (instrument_id, horizon_minutes, now),
        ).fetchone()
        if not row:
            raise Failure(404, "NOT_FOUND", "No issued forecast for this horizon.")
        return Forecast.model_validate(row["payload"]).delivery(now)

    @app.get("/v2/forecasts/{forecast_id}", operation_id="getForecast")
    def historical(db: DB, user: User, forecast_id: UUID) -> Forecast:
        display(db)
        row = db.execute(
            "SELECT d.payload FROM nifds.issue_documents d JOIN nifds.forecasts f ON f.id=d.forecast_id WHERE d.forecast_id=%s AND f.issued_at<=now()",
            (forecast_id,),
        ).fetchone()
        if not row:
            raise Failure(404, "NOT_FOUND", "No such issuance.")
        return Forecast.model_validate(row["payload"])

    return app


app = create_app()

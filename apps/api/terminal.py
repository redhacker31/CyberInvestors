"""Same-origin workbench with read-only, authorized stream invalidations."""

import asyncio
import json
import time
from collections import Counter
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

import psycopg
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from psycopg_pool import PoolTimeout

from apps.api.access import Failure, display
from nifds.config import ROOT

router = APIRouter()
UI = ROOT / "apps" / "desktop"
TOPICS = {"paper", "context", "forecast", "health"}


@router.get("/", include_in_schema=False)
def terminal():
    html = (
        (UI / "index.html")
        .read_text("utf-8")
        .replace("__KEY__", "api")
        .replace("__LAUNCH__", "shared")
        .replace("LOCAL EDITION", "SHARED EDITION")
    )
    html = html.replace(
        '<script defer src="/app.js">',
        '<script defer src="/shared.js"></script><script defer src="/app.js">',
    )
    return HTMLResponse(
        html,
        headers={
            "Content-Security-Policy": "default-src 'self'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        },
    )


@router.get("/performance.js", include_in_schema=False)
def performance_js():
    return FileResponse(UI / "performance.js", media_type="text/javascript")


@router.get("/app.js", include_in_schema=False)
def app_js():
    return FileResponse(UI / "app.js", media_type="text/javascript")


@router.get("/shared.js", include_in_schema=False)
def shared_js():
    return FileResponse(UI / "shared.js", media_type="text/javascript")


@router.get("/style.css", include_in_schema=False)
def styles():
    return FileResponse(UI / "style.css", media_type="text/css")


async def frame(ws):
    msg = await asyncio.wait_for(ws.receive(), timeout=5)
    raw = msg.get("text")
    if msg["type"] == "websocket.disconnect":
        raise WebSocketDisconnect()
    if not raw or len(raw.encode()) > 8192:
        raise ValueError
    d = json.loads(raw)
    if type(d) is not dict:
        raise ValueError
    return d


class StreamHub:
    """Batch token revalidation and revision reads into one snapshot per interval."""

    def __init__(self, pool):
        self.pool = pool
        self.clients = Counter()
        self.slots = 0
        self.lock = asyncio.Lock()
        self.versions = {}
        self.valid = set()
        self.until = 0.0
        self.failed = {}

        self.dirty = True
        self.listening = False
        self.resync_at = 0.0

    @asynccontextmanager
    async def run(self, dsn):
        listener = asyncio.create_task(self.listen(dsn))
        try:
            yield
        finally:
            listener.cancel()
            with suppress(asyncio.CancelledError):
                await listener

    async def listen(self, dsn):
        # Notifications are wake-up hints only. Never accept data from their payload.
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(
                    dsn, autocommit=True, connect_timeout=3
                ) as conn:
                    await conn.execute("LISTEN nifds_revision")
                    self.listening = self.dirty = True
                    async for _ in conn.notifies():
                        self.dirty = True
            except (psycopg.Error, OSError):
                pass
            finally:
                self.listening = False
            await asyncio.sleep(2)

    def poll(self, keys, revisions):
        with self.pool.connection(timeout=2) as db:
            display(db)
            valid = {
                r["token_hash"]
                for r in db.execute(
                    """SELECT t.token_hash FROM nifds.api_tokens t
              JOIN nifds.principals p ON p.id=t.principal_id WHERE t.token_hash=ANY(%s)
              AND revoked_at IS NULL AND expires_at>now() AND p.active""",
                    (keys,),
                )
            }
            versions = (
                self.versions
                if not revisions
                else {
                    r["topic"]: r["revision"]
                    for r in db.execute("SELECT * FROM nifds.stream_versions")
                }
            )
            return valid, versions

    async def check(self, digest, joining=False):
        async with self.lock:
            if time.monotonic() >= self.until or (joining and digest not in self.valid):
                revisions = self.dirty or not self.listening or time.monotonic() >= self.resync_at
                if revisions:
                    self.dirty = False
                    self.resync_at = time.monotonic() + 5
                try:
                    self.valid, self.versions = await asyncio.to_thread(
                        self.poll, list(self.clients), revisions
                    )
                except BaseException:
                    self.dirty = True
                    raise
                self.until = time.monotonic() + 0.45
            if digest not in self.valid:
                raise Failure(401, "UNAUTHORIZED", "Session ended.")
            return self.versions


@router.websocket("/v2/stream")
async def stream(ws: WebSocket):
    hub = ws.app.state.stream
    if hub.slots >= 32:
        return await ws.close(1013)
    hub.slots += 1
    try:
        await handle_stream(ws, hub)
    finally:
        hub.slots -= 1


async def handle_stream(ws, hub):
    host = ws.headers.get("host", "")
    if (
        ws.url.query
        or host.split(":")[0] not in ("127.0.0.1", "localhost")
        or ws.headers.get("origin") != ("https://" if ws.url.scheme == "wss" else "http://") + host
    ):
        return await ws.close(1008)
    await ws.accept()
    session = str(uuid4())
    seq = 0

    async def send(kind, topic="system"):
        nonlocal seq
        seq += 1
        await ws.send_json(
            dict(
                type=kind,
                session_id=session,
                sequence=seq,
                topic=topic,
                resource_id=None,
                sent_at=datetime.now(UTC).isoformat(),
            )
        )

    digest = None
    verified = False
    peer = ws.client.host if ws.client else "local"
    try:
        if hub.failed.get(peer, 0) > time.monotonic():
            return await ws.close(1008)
        ws.app.state.budget.charge(peer, "WS_AUTH", "/v2/stream")
        auth = await frame(ws)
        if (
            set(auth) != {"type", "token"}
            or auth["type"] != "AUTH"
            or not isinstance(auth["token"], str)
            or not auth["token"]
        ):
            raise ValueError
        digest = sha256(auth["token"].encode()).hexdigest()
        del auth
        hub.clients[digest] += 1

        async def check():
            return await hub.check(digest)

        await hub.check(digest, True)
        verified = True
        sub = await frame(ws)
        topics = sub.get("topics")
        if (
            set(sub) != {"type", "topics"}
            or sub["type"] != "SUBSCRIBE"
            or type(topics) is not list
            or not topics
            or not set(topics) <= TOPICS
            or len(topics) != len(set(topics))
        ):
            raise ValueError
        seen = await check()
        await send("SYNC")
        beat = time.monotonic()
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive(), timeout=0.5)
                if msg["type"] == "websocket.disconnect":
                    return
                raise ValueError
            except TimeoutError:
                current = await check()
                if any(current[t] < seen[t] for t in topics):
                    await send("RESET")
                    return await ws.close(1000)
                for topic in topics:
                    if current[topic] != seen[topic]:
                        await send("INVALIDATE", topic)
                seen = current
                if time.monotonic() - beat >= 5:
                    await send("HEARTBEAT")
                    beat = time.monotonic()
    except (ValueError, TypeError, Failure, RecursionError, TimeoutError):
        if not verified:
            try:
                ws.app.state.budget.charge(peer, "WS_FAIL", "/v2/stream")
            except Failure as exc:
                now_mono = time.monotonic()
                if len(hub.failed) > 128:
                    hub.failed = {k: v for k, v in hub.failed.items() if v > now_mono}
                hub.failed[peer] = now_mono + exc.retry
        await ws.close(1008)
    except (psycopg.Error, PoolTimeout):
        await ws.close(1013)
    except WebSocketDisconnect:
        return
    finally:
        if digest:
            hub.clients[digest] -= 1
            if not hub.clients[digest]:
                del hub.clients[digest]
                hub.valid.discard(digest)

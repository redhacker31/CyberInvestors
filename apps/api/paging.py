"""Keyset pagination with a fixed cutoff and filter-bound continuation."""

import base64
import hmac
import json
import secrets
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import Query

from apps.api.access import Failure
from nifds.research.replay import fingerprint

KEY = secrets.token_bytes(32)


def scoped(v):
    return [type(v).__name__, v.astimezone(UTC).isoformat() if isinstance(v, datetime) else str(v)]


Limit = Annotated[int, Query(ge=1, le=200)]
Cursor = Annotated[str | None, Query(max_length=512)]


class Window:
    def __init__(self, cursor, limit, resource, *filters, at=None):
        self.scope = fingerprint([resource, limit, scoped(at), *map(scoped, filters)])
        self.limit = limit
        self.at = at or datetime.now(UTC)
        self.time = None
        self.key = UUID(int=0)
        if cursor is None:
            return
        try:
            wire = base64.b64decode(cursor, altchars=b"-_", validate=True)
            raw, mac = wire[:-32], wire[-32:]
            if not hmac.compare_digest(hmac.digest(KEY, raw, "sha256"), mac):
                raise ValueError
            scope, cutoff, time, key = json.loads(raw)
            self.at = datetime.fromisoformat(cutoff)
            self.time = datetime.fromisoformat(time)
            self.key = UUID(key)
            if (
                self.scope != scope
                or not self.at.tzinfo
                or not self.time.tzinfo
                or (at and self.at != at)
                or (at is None and self.at > datetime.now(UTC))
            ):
                raise ValueError
        except (ValueError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
            raise Failure(400, "INVALID_CURSOR", "Restart with the same filters.") from exc

    def page(self, request, rows, stamp=None):
        nxt = None
        if len(rows) > self.limit:
            last = rows[self.limit - 1]
            time = last[stamp] if stamp else self.at
            raw = json.dumps([self.scope, self.at.isoformat(), time.isoformat(), str(last["id"])])
            nxt = base64.urlsafe_b64encode(
                raw.encode() + hmac.digest(KEY, raw.encode(), "sha256")
            ).decode()
        return dict(items=rows[: self.limit], next_cursor=nxt, request_id=request.state.rid)

"""Portable offline candle replay. Synthetic sessions only. All clocks are UTC."""

import csv
import hashlib
import io
import json
import math
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from nifds.research.actions import normalize_window

MINUTE = timedelta(minutes=1)
DELAY = timedelta(seconds=3)
SYMBOLS = ("SIM.A", "SIM.B", "SIM.C", "SIM.D", "SIM.E")
COLUMNS = ("symbol", "end", "available_at", "revision", "open", "high", "low", "close", "volume")
FEATURES = ("ret_5", "rv_15", "vwap_gap")
CLASSES = ("UP", "FLAT", "DOWN")


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def synthetic_csv(minutes=75, *, seed=42):
    rng = random.Random(seed)  # noqa: S311
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for day in (1, 2, 3, 4, 7, 8, 9, 10):
        first = datetime(2026, 12, day, 3, 46, tzinfo=UTC)
        for index, symbol in enumerate(SYMBOLS):
            price = 50000 + index * 25000
            for m in range(minutes):
                at = first + m * MINUTE
                opening = price
                price += round(price * rng.gauss(0, 0.00085))
                high = max(opening, price) + rng.randint(1, 20)
                low = min(opening, price) - rng.randint(1, 20)
                writer.writerow(
                    [
                        symbol,
                        at.isoformat(),
                        (at + timedelta(seconds=2)).isoformat(),
                        1,
                        *(f"{v / 100:.2f}" for v in (opening, high, low, price)),
                        rng.randint(100, 10000),
                    ]
                )
    return out.getvalue()


@dataclass(frozen=True)
class Bar:
    symbol: str
    end: datetime
    available: datetime
    revision: int
    opening: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    adjustment: str = "sim-raw"


def parse(data):
    reader = csv.DictReader(io.StringIO(data))
    if tuple(reader.fieldnames or []) not in (COLUMNS, COLUMNS + ("adjustment_version",)):
        raise ValueError("Unexpected CSV header")
    seen = {}
    for i, r in enumerate(reader, 2):
        try:
            end, available = (datetime.fromisoformat(r[k]) for k in ("end", "available_at"))
            if end.utcoffset() is None or available.utcoffset() is None:
                raise ValueError
            b = Bar(
                r["symbol"],
                end.astimezone(UTC),
                available.astimezone(UTC),
                int(r["revision"]),
                *(Decimal(r[k]) for k in ("open", "high", "low", "close")),
                int(r["volume"]),
                r.get("adjustment_version", "sim-raw"),
            )
            if (
                None in r
                or b.symbol not in SYMBOLS
                or b.end.second
                or b.end.microsecond
                or b.available < b.end
                or not b.adjustment
                or len(b.adjustment) > 80
                or b.revision < 1
                or b.volume < 0
                or any(not x.is_finite() or x <= 0 for x in (b.opening, b.high, b.low, b.close))
                or not b.low <= min(b.opening, b.close) <= max(b.opening, b.close) <= b.high
            ):
                raise ValueError
        except (TypeError, ValueError, ArithmeticError) as error:
            raise ValueError(f"Invalid minute bar at line {i}") from error
        key = b.symbol, b.end, b.revision
        if seen.setdefault(key, b) != b:
            raise ValueError(f"Conflicting revision at line {i}")
    return list(seen.values())


def known(versions, cutoff):
    return max(
        (b for b in versions if b.available <= cutoff), key=lambda b: b.revision, default=None
    )


def snapshots(bars, minutes_per_day=75, *, anchor=None, actions=()):
    """Produce features before joining labels. A gap invalidates cumulative session VWAP."""
    sessions = defaultdict(lambda: defaultdict(list))
    for b in bars:
        sessions[b.end.date(), b.symbol][b.end].append(b)
    for (day, symbol), minutes in sorted(sessions.items()):
        start = datetime(day.year, day.month, day.day, 3, 46, tzinfo=UTC)
        for at in sorted(minutes) if anchor is None else (anchor,):
            if at not in minutes:
                continue
            n = (at - start) // MINUTE
            if not 15 <= n < minutes_per_day:
                continue
            cutoff = at + DELAY
            window = [known(minutes.get(start + j * MINUTE, ()), cutoff) for j in range(n + 1)]
            if None in window:
                continue
            evidence = []
            if len({b.adjustment for b in window}) != 1:
                adjusted = normalize_window(window, actions, cutoff)
                if adjusted is None:
                    continue
                window, evidence, _ = adjusted
            vol = sum(b.volume for b in window)
            if not vol:
                continue
            vwap = sum((b.high + b.low + b.close) * b.volume for b in window) / (3 * vol)
            prices = [b.close for b in window[-16:]]
            rv = math.sqrt(
                sum(
                    math.log(float(p / q)) ** 2
                    for p, q in zip(prices[1:], prices[:-1], strict=True)
                )
            )
            x = (float(prices[-1] / prices[-6] - 1), rv, float(prices[-1] / vwap - 1))
            snapshot = {
                "symbol": symbol,
                "adjustment": window[-1].adjustment,
                "at": at.isoformat(),
                "cutoff": cutoff.isoformat(),
                "close": str(prices[-1]),
                "x": x,
                "revisions": [b.revision for b in window],
            }
            if evidence:
                snapshot["adjustments"] = evidence
            snapshot["hash"] = fingerprint(snapshot)
            yield snapshot, minutes


def examples(bars, horizons=(5, 15), minutes_per_day=75, exclusions=None, *, actions=()):
    def exclude(reason):
        if exclusions is not None:
            exclusions[reason] = exclusions.get(reason, 0) + 1

    result = {h: [] for h in horizons}
    for snap, minutes in snapshots(bars, minutes_per_day, actions=actions):
        at = datetime.fromisoformat(snap["at"])
        for horizon, rows in result.items():
            target = at + horizon * MINUTE
            if target > at.replace(hour=3, minute=45) + minutes_per_day * MINUTE:
                exclude("SESSION_BOUNDARY")
                continue
            maturity = target + DELAY
            future = [
                known(minutes.get(at + j * MINUTE, ()), maturity) for j in range(1, horizon + 1)
            ]
            if None in future:
                exclude("MISSING_OR_LATE")
                continue
            ratio = 1
            applied = []
            if any(b.adjustment != snap["adjustment"] for b in future):
                origin = known(minutes[at], at + DELAY)
                adjusted = normalize_window([origin, *future], actions, at + DELAY)
                if adjusted is None:
                    exclude("ADJUSTMENT_BOUNDARY")
                    continue
                _, applied, ratio = adjusted
            band = max(0.0002, 0.25 * snap["x"][1] * math.sqrt(horizon / 15))
            change = future[-1].close * ratio / Decimal(snap["close"]) - 1
            threshold = Decimal(str(band))
            label = 0 if change > threshold else 2 if change < -threshold else 1
            rows.append(
                {
                    **snap,
                    **({"label_adjustments": applied} if applied else {}),
                    "y": label,
                    "realized_return": float(change),
                    "band": band,
                    "matured": maturity.isoformat(),
                    "target_revision": future[-1].revision,
                }
            )
    return result

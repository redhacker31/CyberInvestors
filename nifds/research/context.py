"""Five-minute SIM basket. Rule thresholds use only the five training sessions."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from functools import lru_cache
from math import isfinite, sqrt
from statistics import fmean, median, quantiles

from nifds.research.events import SECTORS
from nifds.research.replay import DELAY, MINUTE, SYMBOLS, fingerprint, parse, synthetic_csv

RULE = "sim-matched-rv-3"
TRAIN_END = "2026-12-07"


def volatility(paths):
    # Equal-weight, rebalanced each minute, same constituents for all five steps.
    increments = [fmean(float(p[i] / p[i - 1] - 1) for p in paths) for i in range(1, 6)]
    return sqrt(sum(r * r for r in increments))


@lru_cache(maxsize=1)
def limits():
    history = defaultdict(dict)
    for b in parse(synthetic_csv()):
        if b.end.date().isoformat() <= TRAIN_END and b.available <= b.end + DELAY:
            history[b.end][b.symbol] = b.close
    scales = []
    for at in sorted(history):
        window = [history.get(at - i * MINUTE, {}) for i in reversed(range(6))]
        if all(len(m) == len(SYMBOLS) for m in window):
            scales.append(volatility([[m[s] for m in window] for s in SYMBOLS]))
    thresholds = quantiles(scales, n=10, method="inclusive")
    return thresholds[0], thresholds[-1], fingerprint(scales)


def regime(anchor, paths, total, *, abnormal=False, material=False):
    eligible = [
        p for p in paths if len(p) == 6 and all(v is not None and isfinite(v) and v > 0 for v in p)
    ]
    covered = len(eligible) >= 2 and 5 * len(eligible) >= 4 * total
    ready = covered and anchor.date() >= date.fromisoformat(TRAIN_END) + timedelta(days=2)
    rv = volatility(eligible) if ready else None
    move = fmean(float(p[-1] / p[0] - 1) for p in eligible) if ready else None
    score = move / rv if rv else None
    low, high, digest = limits() if ready else (None, None, None)
    flags = dict(
        ABNORMAL=abnormal,
        MATERIAL_EVENT=material,
        HIGH_VOLATILITY=bool(rv and rv > high),
        LOW_VOLATILITY=bool(rv is not None and rv < low),
        BULLISH=score is not None and score > 1,
        BEARISH=score is not None and score < -1,
    )
    label = next((k for k, v in flags.items() if v), "SIDEWAYS") if rv is not None else "UNKNOWN"
    return dict(
        label=label,
        flags=flags,
        volatility=rv,
        market_return=move,
        score=score,
        low=low,
        high=high,
        training_hash=digest,
        matched=len(eligible),
        total=total,
        anchor=anchor.isoformat(),
        rule_version=RULE,
    )


def relative_volume(volume, previous):
    if len(previous) < 20 or any(
        v is None or not isfinite(v) or v < 0 for v in [volume, *previous[-20:]]
    ):
        return None
    scale = median(previous[-20:])
    return volume / scale if scale > 0 else None


def portable_context(bars, events, dates):
    """Use the fixed, single-vintage laptop fixture only."""
    minutes = defaultdict(dict)
    for b in bars:
        if b.end.date().isoformat() in dates and b.available <= b.end + DELAY:
            minutes[b.end][b.symbol] = b
    result = {}
    for at in sorted(minutes):
        window = [minutes.get(at - i * MINUTE, {}) for i in reversed(range(6))]
        paths = {
            s: [m[s].close for m in window]
            for s in SYMBOLS
            if all(s in m for m in window) and len({m[s].adjustment for m in window}) == 1
        }
        moves = {s: float(p[-1] / p[0] - 1) for s, p in paths.items()}
        active = {
            e["id"]: e
            for e in events
            if e["relation"] != "Duplicate"
            and e["available"][:10] == at.date().isoformat()
            and datetime.fromisoformat(e["available"]) <= at + DELAY
        }
        material = any((e["annual_scale"] or 0) >= 0.03 for e in active.values())
        rows = {}
        for s, move in moves.items():
            peers = [v for other, v in moves.items() if other != s and SECTORS[s] == SECTORS[other]]
            rows[s] = [fmean(peers), move - fmean(peers)] if peers else [None, None]
        result[at.isoformat()] = dict(
            market=regime(at, paths.values(), len(SYMBOLS)),
            event=regime(at, paths.values(), len(SYMBOLS), material=material),
            breadth=sum(v > 0 for v in moves.values()) / len(moves)
            if 5 * len(moves) >= 4 * len(SYMBOLS)
            else None,
            rows=rows,
        )
    return result

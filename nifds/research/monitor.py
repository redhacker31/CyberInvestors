"""Replay-time monitoring of already matured paper forecasts. No model mutation."""

from datetime import datetime
from math import isclose, isfinite, log
from statistics import fmean


def stamp(value):
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def monitor(issued, clock, expected, *, limit=1.5):
    if type(expected) is not int or expected < 0 or not isfinite(limit) or limit <= 0:
        raise ValueError("Invalid monitoring policy")
    errors = 0
    pending = 0
    valid = []
    for item in issued:
        if stamp(item["issued"]) > stamp(clock):
            continue
        p = item["p"]
        if len(p) != 3 or not all(isfinite(x) and 0 <= x <= 1 for x in p) or not isclose(sum(p), 1):
            errors += 1
            continue
        if stamp(item["matured"]) > stamp(clock):
            pending += 1
            continue
        if stamp(item["matured"]) <= stamp(item["issued"]) or item["y"] not in (0, 1, 2):
            errors += 1
            continue
        valid.append((item["matured"], -log(max(1e-15, p[item["y"]]))))
    n = len(valid) + pending
    if n + errors > expected:
        raise ValueError("Observed more forecasts than expected")
    recent = sorted(valid, key=lambda pair: stamp(pair[0]))[-60:]
    loss = fmean(x for _, x in recent) if recent else None
    alerts = []
    if errors:
        alerts.append("NUMERICAL_FAILURE")
    if n < expected:
        alerts.append("COVERAGE_LOSS")
    if len(recent) == 60 and loss > limit:
        alerts.append("OUTCOME_REVIEW")
    return dict(
        start=recent[0][0] if recent else None,
        end=recent[-1][0] if recent else None,
        window=len(recent),
        log_loss=loss,
        threshold=limit,
        alerts=alerts,
        pending=pending,
        matured=len(valid),
        errors=errors,
        coverage=n / expected if expected else None,
        as_of=clock,
    )

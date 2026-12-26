"""Synthetic workload shared by the Windows self-check and disposable backend probe."""

import math
from dataclasses import replace

from nifds.research.calibration import predict
from nifds.research.replay import parse, snapshots, synthetic_csv


def p95(rows):
    return round(sorted(rows)[math.ceil(0.95 * len(rows)) - 1] * 1000, 3)


def reference_session():
    """Generate four independent five-stock panels without expanding the import allowlist."""
    return [
        replace(b, symbol=f"LOAD{group}.{b.symbol[-1]}")
        for group in range(4)
        for b in parse(synthetic_csv(minutes=90, seed=100 + group))
        if b.end.date().isoformat() == "2026-12-09"
    ]


def at_minute(bars, anchor):
    rows = [row for row, _ in snapshots((b for b in bars if b.end <= anchor), anchor=anchor)]
    if len(rows) != 20 or len({r["symbol"] for r in rows}) != 20:
        raise ValueError("Incomplete 20-stock snapshot")
    return rows


def score_batch(rows, models):
    outputs = {
        (row["symbol"], h): predict(models[f"market{h}"]["model"], row)
        for row in rows
        for h in (5, 15)
    }
    if len(outputs) != 40 or any(
        not math.isclose(sum(p), 1)
        or min(p) < 0
        or not all(map(math.isfinite, [mean, *q]))
        or q != sorted(q)
        for p, mean, q in outputs.values()
    ):
        raise ValueError("Expected 40 valid forecasts")
    return outputs

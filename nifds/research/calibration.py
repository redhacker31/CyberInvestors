"""Fit temperature and empirical residual intervals on a later complete session."""

import math
from statistics import fmean

from nifds.research.baseline import normalize, probabilities, score, softmax


def adjust(p, temperature):
    return softmax([math.log(max(v, 1e-15)) / temperature for v in p])


def mean_prediction(model, row):
    return math.sumprod(normalize(row, model), model["mean_coefficients"])


def frozen_calibration(model, rows):
    raw = [probabilities(model, r) for r in rows]
    temperature = min(
        (0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0),
        key=lambda t: score(rows, [adjust(p, t) for p in raw])["log_loss"],
    )
    residuals = sorted(r["realized_return"] - mean_prediction(model, r) for r in rows)
    return dict(
        temperature=temperature,
        residuals=[residuals[round(q * (len(rows) - 1))] for q in (0.1, 0.5, 0.9)],
        count=len(rows),
        method="temperature-residual-v1",
    )


def calibrate(model, rows):
    """Continuous log temperature fit and finite-sample symmetric split-conformal bounds."""
    if not rows:
        raise ValueError("Missing calibration rows")
    scores = [
        (tuple(math.log(max(v, 1e-15)) for v in probabilities(model, r)), r["y"]) for r in rows
    ]

    def loss(z):
        inverse = math.exp(-z)
        return sum(
            math.log(sum(math.exp((v - logits[y]) * inverse) for v in logits))
            for logits, y in scores
        )

    left, right = math.log(0.25), math.log(10)
    for _ in range(26):
        a, b = (2 * left + right) / 3, (left + 2 * right) / 3
        if loss(a) < loss(b):
            right = b
        else:
            left = a
    residuals = sorted(r["realized_return"] - mean_prediction(model, r) for r in rows)
    rank = math.ceil((len(rows) + 1) * 0.8)
    if rank > len(rows) or not all(map(math.isfinite, residuals)):
        raise ValueError("Insufficient finite calibration residuals")
    width = sorted(map(abs, residuals))[rank - 1]
    return dict(
        temperature=math.exp((left + right) / 2),
        residuals=[-width, 0.0, width],
        count=len(rows),
        method="temperature-conformal-v2",
        rank=rank,
    )


def predict(model, row):
    c = model["calibration"]
    mean = mean_prediction(model, row)
    return (
        adjust(probabilities(model, row), c["temperature"]),
        mean,
        [mean + r for r in c["residuals"]],
    )


def diagnostics(model, rows):
    results = [predict(model, r) for r in rows]
    targets = [r["realized_return"] for r in rows]
    qs = [v[2] for v in results]
    bins = []
    for i in range(10):
        group = [
            (max(p), p.index(max(p)) == r["y"])
            for (p, _, _), r in zip(results, rows, strict=True)
            if min(9, int(max(p) * 10)) == i
        ]
        if group:
            bins.append(
                dict(
                    lower=i / 10,
                    n=len(group),
                    confidence=fmean(x for x, _ in group),
                    accuracy=fmean(y for _, y in group),
                )
            )
    return dict(
        reliability=bins,
        **score(rows, [v[0] for v in results]),
        n=len(rows),
        coverage_80=fmean(q[0] <= y <= q[2] for q, y in zip(qs, targets, strict=True)),
        pinball=[
            fmean(
                max(t * (y - q[i]), (t - 1) * (y - q[i])) for q, y in zip(qs, targets, strict=True)
            )
            for i, t in enumerate((0.1, 0.5, 0.9))
        ],
        mean_error=fmean(v[1] - y for v, y in zip(results, targets, strict=True)),
    )

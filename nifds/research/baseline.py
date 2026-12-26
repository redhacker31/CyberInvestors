"""Small dependency-free multinomial logistic baseline, for laptop smoke testing."""

import math
from statistics import fmean, pstdev

from nifds.research.replay import CLASSES, FEATURES, fingerprint


def softmax(scores):
    peak = max(scores)
    weights = [math.exp(score - peak) for score in scores]
    total = sum(weights)
    return [w / total for w in weights]


def normalize(row, model):
    return (
        1.0,
        *((v - m) / s for v, m, s in zip(row["x"], model["mean"], model["scale"], strict=True)),
    )


def probabilities(model, row):
    x = normalize(row, model)
    return softmax([math.sumprod(w, x) for w in model["weights"]])


def fit(rows, epochs=40, features=FEATURES):
    if not rows or {r["y"] for r in rows} != {0, 1, 2}:
        raise ValueError("Training needs all three classes")
    cols = list(zip(*(r["x"] for r in rows), strict=True))
    model = {
        "mean": [fmean(col) for col in cols],
        "scale": [pstdev(col) or 1.0 for col in cols],
        "features": features,
        "classes": CLASSES,
        "epochs": epochs,
        "l2": 0.01,
        "learning_rate": 0.4,
    }
    data = [(normalize(r, model), r["y"]) for r in rows]
    weights = [[0.0] * (len(cols) + 1) for _ in CLASSES]
    for _ in range(epochs):
        grad = [[0.0] * len(weights[0]) for _ in CLASSES]
        for x, y in data:
            p = softmax([math.sumprod(w, x) for w in weights])
            for k, g in enumerate(grad):
                error = p[k] - (k == y)
                for j, v in enumerate(x):
                    g[j] += error * v
        for w, g in zip(weights, grad, strict=True):
            for j, derivative in enumerate(g):
                penalty = model["l2"] * w[j] if j else 0.0
                w[j] -= model["learning_rate"] * (derivative / len(rows) + penalty)
    model["weights"] = weights
    return model


def score(rows, predictions):
    losses = []
    brier = []
    correct = 0
    for row, p in zip(rows, predictions, strict=True):
        y = row["y"]
        if (
            len(p) != 3
            or not all(math.isfinite(v) and 0 <= v <= 1 for v in p)
            or not math.isclose(sum(p), 1, abs_tol=1e-8)
        ):
            raise ValueError("Invalid probability vector")
        losses.append(-math.log(max(1e-12, p[y])))
        brier.append(sum((v - (i == y)) ** 2 for i, v in enumerate(p)))
        correct += p.index(max(p)) == y
    return {"log_loss": fmean(losses), "brier": fmean(brier), "accuracy": correct / len(rows)}


def evaluate(rows, features=FEATURES):
    # Whole sessions are shared across stocks. Never train on labels unavailable at split.
    dates = sorted({r["at"][:10] for r in rows})
    if len(dates) < 4:
        raise ValueError("Need at least four sessions")
    first_test = dates[-2]
    train = [r for r in rows if r["matured"][:10] < first_test]
    test = [r for r in rows if r["at"][:10] >= first_test]
    model = fit(train, features=features)
    priors = [sum(r["y"] == i for r in train) / len(train) for i in range(3)]
    predictions = [probabilities(model, r) for r in test]
    latest = max(r["at"] for r in test)
    return {
        "train_sessions": dates[:-2],
        "validation_sessions": dates[-2:],
        "train_count": len(train),
        "validation_count": len(test),
        "model": model,
        "training_hash": fingerprint(train),
        "model_hash": fingerprint(model),
        "logistic": score(test, predictions),
        "frequencies": score(test, [priors] * len(test)),
        "examples": [
            {"symbol": r["symbol"], "at": r["at"], "p": p, "outcome": CLASSES[r["y"]]}
            for r, p in zip(test, predictions, strict=True)
            if r["at"] == latest
        ],
    }

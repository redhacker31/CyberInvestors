"""Build matched validation replays. Outcome fields stay separate from live inputs."""

from datetime import datetime
from math import sqrt

from nifds.connectors.sequence import validate_replay
from nifds.research.assurance import demo_analogues, drift
from nifds.research.baseline import CLASSES, evaluate, normalize
from nifds.research.calibration import calibrate, diagnostics, predict
from nifds.research.events import EVENT_FEATURES, SECTORS, disclosures, enrich
from nifds.research.liquidity import quote_study
from nifds.research.monitor import monitor
from nifds.research.replay import FEATURES, SYMBOLS, examples, fingerprint, parse, synthetic_csv


def fit_mean(rows, model):
    """Standardized ridge regression. Intercept is unpenalized."""
    data = [(normalize(r, model), r["realized_return"]) for r in rows]
    weights = [0.0] * (len(model["features"]) + 1)
    for _ in range(50):
        grad = [0.0] * len(weights)
        for x, y in data:
            err = sum(w * v for w, v in zip(weights, x, strict=True)) - y
            for j, v in enumerate(x):
                grad[j] += err * v
        for j, g in enumerate(grad):
            weights[j] -= 0.15 * (g / len(data) + (0.02 * weights[j] if j else 0))
    return weights


def study():
    data = synthetic_csv()
    bars = parse(data)
    quality = validate_replay(bars, SYMBOLS)
    days = sorted({b.end.date().isoformat() for b in bars})
    events = disclosures(days)
    frames = {}
    runs = {}
    for horizon, rows in examples(bars).items():
        for family, inputs, features in [
            ("market", rows, FEATURES),
            ("event", enrich(rows, events), FEATURES + EVENT_FEATURES),
        ]:
            key = f"{family}{horizon}"
            run = evaluate([r for r in inputs if r["at"][:10] != days[-3]], features)
            train = [r for r in inputs if r["matured"][:10] < days[-3]]
            calibration = [r for r in inputs if r["at"][:10] == days[-3]]
            validation = [r for r in inputs if r["at"][:10] >= days[-2]]
            model = run["model"]
            run.update(
                model=model,
                train_count=len(train),
                train_sessions=days[:-3],
                calibration_session=days[-3],
                training_hash=fingerprint(train),
            )
            mean = fit_mean(train, model)
            model["mean_coefficients"] = mean
            model["calibration"] = calibrate(model, calibration)
            run["logistic"] = diagnostics(model, validation)
            # This panel describes a completed historical study, independent of the account clock.
            history = sorted(validation, key=lambda r: (r["at"], r["symbol"]))
            run["monitor"] = monitor(
                [
                    dict(issued=r["cutoff"], matured=r["matured"], p=predict(model, r)[0], y=r["y"])
                    for r in history
                ],
                max(r["matured"] for r in history),
                len(SYMBOLS) * len(days[-2:]) * (75 - 15 - horizon),
            )
            run["drift"] = drift(history, model)
            latest = max(r["at"] for r in validation)
            run["examples"] = [
                dict(
                    symbol=r["symbol"], at=r["at"], p=predict(model, r)[0], outcome=CLASSES[r["y"]]
                )
                for r in validation
                if r["at"] == latest
            ]
            run["model_hash"] = fingerprint(model)
            runs[key] = run
            for r in inputs:
                if r["at"][:10] < days[-2]:
                    continue
                forecast = frames.setdefault(r["at"], {}).setdefault(r["symbol"], {})
                x = normalize(r, model)
                effects = [w * v for w, v in zip(mean, x, strict=True)]
                prob, _, qs = predict(model, r)
                forecast[key] = dict(
                    p=prob,
                    quantiles=qs,
                    gross=sum(effects),
                    band=r["band"],
                    rv=r["x"][1] * sqrt(horizon / 15),
                    components=effects,
                    explanation_method="ridge-standardized-v1",
                    background_id=run["training_hash"],
                    cutoff=r["cutoff"],
                    event_version=r.get("event_version"),
                    snapshot=r["hash"],
                )
    candles = {}
    for b in bars:
        if b.end.date().isoformat() >= days[-2]:
            candles.setdefault(b.end.isoformat(), {})[b.symbol] = [
                int(x * 100) for x in (b.opening, b.high, b.low, b.close)
            ] + [b.volume]
    analogues = demo_analogues(events, bars)
    return dict(
        synthetic=True,
        validated_feed=quality,
        quote_study=quote_study(),
        dates=days[-2:],
        symbols=SYMBOLS,
        sectors=SECTORS,
        runs=runs,
        candles=candles,
        frames=frames,
        events=[
            dict(e, analogue=analogues.get(e["id"] + e["available"]))
            for e in events
            if datetime.fromisoformat(e["available"]).date().isoformat() >= days[-2]
        ],
        input_hash=fingerprint(data),
        event_hash=fingerprint(events),
    )

"""Frozen, reproducible synthetic protocols. No arbitrary code or provider uploads."""

import math
import platform
from functools import lru_cache
from hashlib import sha256

import rfc8785

from nifds.config import ROOT
from nifds.connectors.market import identity
from nifds.domain.paper import backtest
from nifds.research.baseline import fit, probabilities, score
from nifds.research.calibration import calibrate, diagnostics, predict
from nifds.research.events import EVENT_FEATURES, SECTORS, disclosures, enrich
from nifds.research.replay import FEATURES, SYMBOLS, examples, fingerprint, parse, synthetic_csv
from nifds.research.study import fit_mean
from nifds.research.windows import partition
from nifds.version import VERSION

DATASET = identity("laboratory-105-v1")
CODE = f"cyberinvestors-{VERSION}"
SUPPORT = {"days": 60, "clusters": 100, "paired_coverage": 0.95}
METRIC = "log_loss"
COMPARATOR = "market / training frequencies"
DAYS = [f"2026-12-{d:02}" for d in (1, 2, 3, 4, 7, 8, 9, 10)]
HORIZONS = (5, 15, 30, 60)
FAMILIES = ("MARKET_BASELINE", "EVENT_ADJUSTMENT")


def canonical(value):
    return sha256(rfc8785.dumps(value)).hexdigest()


def window(a, b):
    return {"start_at": DAYS[a] + "T03:45:00Z", "end_at": DAYS[b] + "T05:31:00Z"}


@lru_cache(maxsize=1)
def source():
    csv = synthetic_csv(105)
    events = disclosures(DAYS)
    return csv, events, fingerprint([csv, events, SECTORS])


def template(kind="ABLATION", horizons=(5, 15), family="EVENT_ADJUSTMENT"):
    schema = list(FEATURES) + (list(EVENT_FEATURES) if family == FAMILIES[1] else [])
    cfg = dict(
        schema_version="2.0",
        name="SIM chronological study",
        model_family=family,
        reference_kind="CANDLE_CLOSE",
        horizons_minutes=list(horizons),
        instrument_ids=[str(identity(s)) for s in SYMBOLS],
        seed=42,
        feature_manifest_sha256=canonical({"features": schema, "version": CODE}),
        splits=dict(
            train=window(0, 3),
            validation=window(4, 4),
            calibration=window(5, 5),
            final_test=window(7, 7),
            purge_seconds=3700,
        ),
        availability=dict(basis="OBSERVED", news_delay_seconds=0, market_delay_seconds=0),
        anchor_policy=dict(
            version="candle-close-v1", max_reference_age_seconds=90, min_remaining_seconds=60
        ),
        execution=dict(
            delay_milliseconds=250,
            round_trip_fee_fraction=0.0004,
            spread_proxy_fraction=0.0003,
            slippage_proxy_fraction=0.0002,
            impact_proxy_fraction=0,
        ),
    )
    return dict(
        dataset_id=str(DATASET),
        kind=kind,
        config=cfg,
        config_sha256=canonical(cfg),
        code_version=CODE,
    )


def valid(config, digest):
    hs = config.get("horizons_minutes")
    family = config.get("model_family")
    name = config.get("name")
    if (
        not isinstance(hs, list)
        or not 1 <= len(hs) <= 4
        or any(type(h) is not int or h not in HORIZONS for h in hs)
        or len(hs) != len(set(hs))
        or family not in FAMILIES
        or not isinstance(name, str)
        or not 1 <= len(name.strip()) <= len(name) <= 120
    ):
        return False
    expected = template(horizons=hs, family=family)["config"]
    expected["name"] = name
    try:
        return expected == config and canonical(config) == digest == canonical(expected)
    except (ValueError, TypeError, OverflowError, UnicodeError):
        return False


def seed_protocol(db):
    csv, events, digest = source()
    db.execute(
        """INSERT INTO nifds.datasets VALUES
        (%s,'SIM extended sessions',now(),'db:synthetic_sources/105',%s,
        '2026-12-01T03:45Z','2026-12-10T05:31Z','SIM-v1','OBSERVED','{"synthetic":true}')
        ON CONFLICT (id) DO NOTHING""",
        (DATASET, digest),
    )
    from psycopg.types.json import Jsonb

    db.execute(
        """INSERT INTO nifds.synthetic_sources VALUES (%s,%s,%s)
        ON CONFLICT DO NOTHING""",
        (DATASET, csv, Jsonb(events)),
    )
    if dataset(db)[2] != digest:
        raise ValueError("Unexpected dataset")


def dataset(db):
    r = db.execute(
        """SELECT s.candles,s.events,d.manifest_sha256 FROM nifds.synthetic_sources s
      JOIN nifds.datasets d ON d.id=s.dataset_id WHERE d.id=%s""",
        (DATASET,),
    ).fetchone()
    if (
        not r
        or r["manifest_sha256"] != source()[2]
        or fingerprint([r["candles"], r["events"], SECTORS]) != source()[2]
    ):
        raise ValueError("Original dataset hash mismatch")
    return r["candles"], r["events"], r["manifest_sha256"]


def stress(model, rows, bars, h):
    candles = {}
    frames = {}
    for b in bars:
        if b.end.date().isoformat() == DAYS[6]:
            candles.setdefault(b.end.isoformat(), {})[b.symbol] = [
                int(v * 100) for v in (b.opening, b.high, b.low, b.close)
            ] + [b.volume]
    key = "market" + str(h)
    for r in rows:
        frames.setdefault(r["at"], {})[r["symbol"]] = {
            key: dict(gross=predict(model, r)[1], rv=r["x"][1] * math.sqrt(h / 15))
        }
    results = {}
    for cost in (1, 9, 18):
        a = backtest(dict(candles=candles, frames=frames, sectors=SECTORS), key, cost)
        peak = 0
        drawdown = 0.0
        for value in a["history"]:
            peak = max(peak, value)
            drawdown = max(drawdown, 1 - value / peak)
        results[str(cost)] = dict(
            max_drawdown=drawdown,
            turnover_paise=sum(f["price"] * f["qty"] for f in a["fills"]),
            fills=len(a["fills"]),
            closing_paise=a["equity"],
            friction_paise=a["fees"],
            journal_sha256=fingerprint(a["fills"]),
            open_positions=len(a["holdings"]),
        )
    return results


def cases(rows):
    """A comparison uses precisely the same origins, outcomes and maturity dates."""
    keys = [(r["symbol"], r["at"], r["matured"], r["y"], r["realized_return"]) for r in rows]
    if not keys or len({(r[0], r[1]) for r in keys}) != len(keys):
        raise ValueError("Missing or duplicate comparison cases")
    return dict(
        count=len(keys), days=len({r[1][:10] for r in keys}), sha256=fingerprint(sorted(keys))
    )


def comparison(spec, metrics):
    """Enforce all registered arms within a run, including unsuccessful arms."""
    cfg = spec["config"]
    arms = (
        ["market", "event"]
        if spec["kind"] == "ABLATION"
        else ["market" if cfg["model_family"] == FAMILIES[0] else "event"]
    )
    expected = {f"{arm}{h}" for arm in arms for h in cfg["horizons_minutes"]}
    if set(metrics) != expected or any(m.get("status") != "COMPLETED" for m in metrics.values()):
        raise ValueError("Missing or failed trial arm")
    paired = {}
    for h in cfg["horizons_minutes"]:
        results = [metrics[f"{arm}{h}"] for arm in arms]
        evidence = results[0]["cases"]
        if any(m["cases"] != evidence for m in results):
            raise ValueError("Comparison periods or outcomes differ")
        if spec["kind"] != "TRAIN" and any(
            m["diagnostic"]["n"] != evidence["diagnostic"]["count"] for m in results
        ):
            raise ValueError("Diagnostic support differs")
        paired[str(h)] = evidence
    return dict(
        arms=sorted(expected),
        seed=cfg["seed"],
        cases=paired,
        status="MATCHED" if len(arms) > 1 else "SINGLE_FAMILY",
    )


def experiment(spec, inputs, checkpoint=lambda fraction: None):
    cfg = spec["config"]
    if spec["code_version"] != CODE or not valid(cfg, spec["config_sha256"]):
        raise ValueError("Protocol or code changed")
    csv, events, digest = inputs
    hs = cfg["horizons_minutes"]
    bars = [b for b in parse(csv) if b.end.date().isoformat() < DAYS[7]]
    excluded = {}
    matrix = examples(bars, hs, 105, exclusions=excluded)
    families = FAMILIES if spec["kind"] == "ABLATION" else (cfg["model_family"],)
    metrics = {}
    bundles = {}
    split = cfg["splits"] | {"diagnostic": window(6, 6)}
    purge = {}
    for h, rows in matrix.items():
        for family in families:
            checkpoint(0.1 + 0.8 * len(metrics) / (len(hs) * len(families)))
            enhanced = family == FAMILIES[1]
            x = enrich(rows, events) if enhanced else rows
            parts, counts = partition(
                x,
                split,
                purge_seconds=split["purge_seconds"],
                delay_ms=cfg["execution"]["delay_milliseconds"],
            )
            if purge.setdefault(str(h), counts) != counts:
                raise ValueError("Unequal exclusions across families")
            train, val, cal, probe = (
                parts[k] for k in ("train", "validation", "calibration", "diagnostic")
            )
            m = fit(train, features=FEATURES + EVENT_FEATURES if enhanced else FEATURES)
            m["mean_coefficients"] = fit_mean(train, m)
            checkpoint(0.1 + 0.8 * (len(metrics) + 0.5) / (len(hs) * len(families)))
            m["calibration"] = calibrate(m, cal)
            key = ("event" if enhanced else "market") + str(h)
            bundles[key] = m
            prior = [sum(r["y"] == c for r in train) / len(train) for c in range(3)]
            evidence = dict(validation=cases(val), calibration=cases(cal))
            if spec["kind"] != "TRAIN":
                evidence["diagnostic"] = cases(probe)
            result = dict(
                status="COMPLETED",
                cases=evidence,
                training_count=len(train),
                training_sha256=fingerprint(train),
                validation=score(val, [probabilities(m, r) for r in val]),
                calibration=m["calibration"],
                model_sha256=canonical(m),
            )
            if spec["kind"] != "TRAIN":
                result.update(
                    diagnostic=diagnostics(m, probe),
                    frequency_control=score(probe, [prior] * len(probe)),
                    uncalibrated=score(probe, [probabilities(m, r) for r in probe]),
                )
            if spec["kind"] in ("BACKTEST", "ABLATION"):
                result["round_trip_bp"] = stress(m, probe, bars, h)
            metrics[key] = result
    checkpoint(0.95)
    paths = sorted((ROOT / "nifds").rglob("*.py"))
    code_hash = fingerprint(
        {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths}
    )
    manifest = dict(
        synthetic=True,
        dataset_id=str(DATASET),
        dataset_sha256=digest,
        kind=spec["kind"],
        config_sha256=spec["config_sha256"],
        model_sha256=canonical(bundles),
        split_sha256=canonical(cfg["splits"]),
        policy_sha256=canonical(cfg["execution"]),
        timing_sha256=canonical([cfg["anchor_policy"], cfg["availability"]]),
        code_version=CODE,
        source_sha256=code_hash,
        python=platform.python_version(),
        lock_sha256=sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        diagnostic_date=DAYS[6],
        final_test_opened=False,
        split_exclusions=purge,
        decision_gate=dict(
            status="INCONCLUSIVE",
            eligible=False,
            reasons=["SYNTHETIC_ONLY", "NO_FINAL_EVALUATION", "INSUFFICIENT_DAYS"],
            interval="empirical calibration residuals",
            observed_coverage="diagnostic.coverage_80",
            economic_evidence=False,
        ),
        support_policy=SUPPORT,
        primary_metric=METRIC,
        comparator=COMPARATOR,
        comparison=comparison(spec, metrics),
        excluded=excluded,
        protocol={k: v for k, v in cfg.items() if k != "name"},
    )
    return dict(manifest=manifest, metrics=metrics, bundles=bundles)

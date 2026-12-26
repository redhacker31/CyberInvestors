import json
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from nifds.research.baseline import evaluate
from nifds.research.demo import build
from nifds.research.replay import examples, parse, snapshots, synthetic_csv


def test_invalid_csv_and_duplicates():
    header, row, *_ = synthetic_csv().splitlines()
    assert len(parse("\n".join([header, row, row]))) == 1
    with pytest.raises(ValueError, match="Conflicting"):
        parse("\n".join([header, row, row.rsplit(",", 1)[0] + ",0"]))
    with pytest.raises(ValueError, match="Invalid"):
        parse(header + "\n" + row.rsplit(",", 1)[0] + ",-1")


def test_late_revision_and_gap():
    sample = parse(synthetic_csv())[:25]
    b = sample[14]
    late = replace(b, revision=2, available=sample[18].available, close=b.close + Decimal(".01"))
    old = [r for r, _ in snapshots(sample)]
    new = [r for r, _ in snapshots([late, *sample])]
    assert old[:3] == new[:3]
    assert old[3]["hash"] != new[3]["hash"]
    assert not list(snapshots(sample[:8] + sample[9:]))
    assert not examples(sample[:18] + sample[19:])[5]
    assert not examples(
        sample[:20] + [replace(sample[20], available=sample[20].end + timedelta(seconds=10))]
    )[5]


def test_validation_labels_never_fit_model():
    rows = examples(parse(synthetic_csv()))[15]
    original = evaluate(rows)
    changed = evaluate(
        [dict(r, y=0) if r["at"][:10] in original["validation_sessions"] else r for r in rows]
    )
    assert changed["model_hash"] == original["model_hash"]
    assert changed["training_hash"] == original["training_hash"]
    assert changed["logistic"] != original["logistic"]


def test_laptop_report(tmp_path):
    report = build(tmp_path)
    data = json.loads((tmp_path / "run.json").read_text())
    assert data["bars"] == 3000
    assert data["synthetic"] and "SYNTHETIC DATA" in report.read_text(encoding="utf-8")
    for horizon, count in [("5", 2200), ("15", 1800)]:
        run = data["runs"][horizon]
        assert run["train_count"] + run["validation_count"] == count
        assert max(run["train_sessions"]) < min(run["validation_sessions"])
        assert len(run["examples"]) == 5
        assert all(sum(r["p"]) == pytest.approx(1) for r in run["examples"])
    previous = (tmp_path / "run.json").read_bytes()
    build(tmp_path)
    assert previous == (tmp_path / "run.json").read_bytes()


def test_adjustment_boundary_and_samples(tmp_path):
    from nifds.research.local_sample import analyze

    sample = tmp_path / "permitted.csv"
    sample.write_text(synthetic_csv(), encoding="utf8")
    report = analyze(sample, tmp_path / "runs")
    raw = report.parent / "bars.csv"
    assert raw.read_bytes() == sample.read_bytes()
    assert (
        json.loads((report.parent / "run.json").read_text())["excluded_labels"]["SESSION_BOUNDARY"]
        > 0
    )
    data = parse(synthetic_csv())[:42]
    changed = [replace(b, adjustment="after") if i >= 20 else b for i, b in enumerate(data)]
    counts = {}
    assert not examples(changed, exclusions=counts)[5]
    assert counts["ADJUSTMENT_BOUNDARY"] > 0
    sample.write_text("invalid\n", encoding="utf8")
    with pytest.raises(ValueError):
        analyze(sample, tmp_path / "runs")
    assert len(list((tmp_path / "runs").glob("*/quarantine.json"))) == 1


def test_calibration_and_diagnostic_window():
    from nifds.research.study import study

    d = study()
    for run in d["runs"].values():
        assert (
            max(run["train_sessions"])
            < run["calibration_session"]
            < min(run["validation_sessions"])
        )
        assert 0 <= run["logistic"]["coverage_80"] <= 1
        assert len(run["logistic"]["pinball"]) == 3
    for rows in d["frames"].values():
        for scores in rows.values():
            for score in scores.values():
                assert score["quantiles"] == sorted(score["quantiles"])
                assert abs(sum(score["components"]) - score["gross"]) < 1e-9
                assert sum(score["p"]) == pytest.approx(1)


def test_context_gate_and_volume():
    from datetime import datetime

    from nifds.research.context import regime, relative_volume

    anchor = datetime.fromisoformat("2026-12-09T04:01:00Z")
    paths = [[100, 101, 102, 103, 104, 105]] * 4
    assert regime(anchor, paths[:3], 5, material=True)["label"] == "UNKNOWN"
    assert regime(anchor, paths, 5)["label"] == "HIGH_VOLATILITY"
    assert regime(anchor, paths, 5, material=True)["label"] == "MATERIAL_EVENT"
    abnormal = regime(anchor, paths, 5, abnormal=True, material=True)
    assert abnormal["label"] == "ABNORMAL"
    assert abnormal["flags"]["HIGH_VOLATILITY"] and abnormal["flags"]["BULLISH"]
    flat = [[100] * 6] * 5
    assert regime(anchor, flat, 5)["label"] == "LOW_VOLATILITY"
    assert regime(anchor, flat, 5, abnormal=True)["label"] == "ABNORMAL"
    assert regime(anchor, flat, 5, material=True)["label"] == "MATERIAL_EVENT"
    assert relative_volume(250, [float("nan")] + [100] * 20) == 2.5
    assert regime(anchor.replace(day=2), paths, 5)["label"] == "UNKNOWN"
    assert regime(anchor, [p[:5] for p in paths], 5)["label"] == "UNKNOWN"
    assert relative_volume(250, [100] * 20) == 2.5
    assert relative_volume(250, [100] * 19) is None
    assert relative_volume(250, [0] * 20) is None


def test_import_excludes_tampered_archive_on_retry(tmp_path):
    from nifds.research.local_sample import analyze

    path = tmp_path / "retry.csv"
    path.write_text(synthetic_csv())
    report = analyze(path, tmp_path / "reports")
    archive = report.parent / "bars.csv"
    archive.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        analyze(path, tmp_path / "reports")
    assert archive.read_bytes() == b"changed"

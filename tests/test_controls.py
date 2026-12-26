"""Offline acceptance cases against the same controls the packaged study uses."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from nifds.connectors.sequence import ReplayFeed, availability, freshness
from nifds.research.actions import Split
from nifds.research.monitor import monitor
from nifds.research.replay import examples, parse, snapshots, synthetic_csv
from nifds.research.windows import partition

T = datetime(2026, 12, 9, 4, tzinfo=UTC)
SECOND = timedelta(seconds=1)


def test_gap_recovery_rebuild_is_atomic():
    bars = parse(synthetic_csv())[:20]
    feed = ReplayFeed(bars[0].symbol, bars[0].end)

    def current():
        clock = bars[-1].end + 3 * SECOND
        return feed.ready(clock, quote=clock, heartbeat=clock, opened=True)

    assert feed.push(1, bars[0])
    assert not feed.push(1, bars[0])
    assert not feed.push(3, bars[2])
    assert feed.incidents[-1]["reason"] == "GAP"
    assert not feed.push(2, bars[1])
    assert current() == ("GAP", None)
    assert not feed.rebuild(bars[:2])
    assert not feed.rebuild([replace(bars[0], volume=5), *bars[1:]])
    assert not feed.rebuild([*bars[:10], None])
    assert len(feed.bars) == 1
    assert feed.rebuild(bars)
    assert current()[1] == list(snapshots(bars))[-1][0]
    assert not feed.push(18, replace(bars[17], volume=0))
    assert current()[1] is None and feed.incidents[-1]["reason"] == "CONFLICT"
    assert feed.rebuild(bars)
    assert not feed.push(21, None)
    assert current()[1] is None and feed.incidents[-1]["reason"] == "MALFORMED"


def test_availability_does_not_mask_provider_outages():
    args = dict(
        heartbeat=T - 15 * SECOND, quote=T - 10 * SECOND, candle=T - 90 * SECOND, opened=True
    )
    assert freshness(T, **args) == "FRESH"
    for k, label in [
        ("quote", "STALE_QUOTE"),
        ("heartbeat", "HEARTBEAT_LOST"),
        ("candle", "LATE_CANDLE"),
    ]:
        for bad in (args[k] - timedelta(microseconds=1), None, T + SECOND):
            assert freshness(T, **(args | {k: bad})) == label
    assert freshness(T, **(args | dict(opened=False))) == "CLOSED"
    assert availability([])["meets_target"] is None
    minutes = [(True, True)] * 198 + [(True, False), (False, None)]
    stat = availability(minutes)
    assert stat["meets_target"] and stat["application"] == 0.995 and stat["provider"] == 0.99
    assert not availability([*minutes, (None, False)])["meets_target"]


def test_split_adjusts_only_with_known_unambiguous_evidence():
    raw = parse(synthetic_csv())[:35]
    changed = [
        replace(
            b,
            opening=b.opening / 2,
            high=b.high / 2,
            low=b.low / 2,
            close=b.close / 2,
            volume=b.volume * 2,
            adjustment="after",
        )
        if i >= 20
        else b
        for i, b in enumerate(raw)
    ]
    split = Split(raw[0].symbol, raw[20].end, raw[14].end, "sim-raw", "after", 2)
    before = examples(raw)[5]
    known = examples(changed, actions=[split])[5]
    assert len(known) == len(before)
    assert [(r["y"], r["realized_return"], r["x"]) for r in before] == [
        (r["y"], r["realized_return"], r["x"]) for r in known
    ]
    assert known[0]["label_adjustments"][0][0] == "sim-split-v1"
    assert known[-1]["adjustments"][0][-1] == 2
    late = replace(split, available=raw[20].end)
    for actions in ([], [late], [split, split], [replace(split, symbol="OTHER")]):
        excluded = {}
        observed = examples(changed, actions=actions, exclusions=excluded)
        assert not any(r["at"] < raw[20].end.isoformat() for r in observed[5])
        assert excluded["ADJUSTMENT_BOUNDARY"] >= 5
    with pytest.raises(ValueError):
        replace(split, shares=0)
    assert raw[20].close == changed[20].close * Decimal(2)


def test_all_stocks_share_purged_windows_and_sealed_final():
    def stamp(seconds):
        return (T + seconds * SECOND).isoformat()

    keys = ["train", "validation", "calibration", "diagnostic", "final_test"]
    bounds = {
        k: dict(start_at=stamp(i * 3600), end_at=stamp((i + 1) * 3600)) for i, k in enumerate(keys)
    }
    rows = []
    for symbol in ["A", "B", "C"]:
        for h in [300, 900]:
            for end in (3599, 3599.75, 3601):
                rows.append(
                    dict(
                        at=stamp(end - h - 3),
                        cutoff=stamp(end - h),
                        matured=stamp(end),
                        symbol=symbol,
                    )
                )
    rows.append(dict(at=stamp(14400)))
    out, report = partition(rows, bounds, purge_seconds=0, delay_ms=250)
    assert len(out["train"]) == 6 and report == dict(outside=0, overlap=12, sealed=1)
    assert "final_test" not in out
    assert partition(rows, bounds, purge_seconds=901, delay_ms=250)[0]["train"] == []
    bad = bounds | dict(train=bounds["calibration"])
    with pytest.raises(ValueError, match="shuffled"):
        partition(rows, bad, purge_seconds=0, delay_ms=250)


def test_maturity_coverage_and_review_never_change_the_model():
    p = [0.03, 0.5, 0.47]
    items = [dict(issued=i, matured=i + 5, p=p, y=0) for i in range(66)]
    result = monitor(items, 64, 65)
    assert result["window"] == 60 and result["pending"] == 5
    assert result["start"] == 5 and result["end"] == 64
    assert result["alerts"] == ["OUTCOME_REVIEW"] and p == [0.03, 0.5, 0.47]
    assert monitor(items, 63, 64)["alerts"] == []
    items[60].pop("y")
    assert monitor(items, 64, 65) == result
    bad = monitor([dict(issued=0, matured=1, p=[float("nan")] * 3, y=1)], 4, 2)
    assert bad["coverage"] == 0 and bad["alerts"] == ["NUMERICAL_FAILURE", "COVERAGE_LOSS"]


def test_desktop_requires_complete_contiguous_inputs():
    from nifds.connectors.sequence import validate_replay
    from nifds.research.replay import SYMBOLS

    bars = parse(synthetic_csv())
    assert validate_replay(bars, SYMBOLS)["accepted"] == 3000
    for invalid in [bars[1:], bars[:-1], bars[75:], bars[:4] + bars[5:], bars[::-1]]:
        with pytest.raises(ValueError):
            validate_replay(invalid, SYMBOLS)
    with pytest.raises(ValueError):
        validate_replay([replace(bars[0], available=bars[0].end + 4 * SECOND), *bars[1:]], SYMBOLS)

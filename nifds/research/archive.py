"""Reproducible historical study. The public dataset is pinned and never shipped."""

import csv
import io
import math
import time
from collections import defaultdict
from datetime import UTC, date, timedelta
from decimal import Decimal
from statistics import fmean, pstdev, quantiles
from zipfile import ZipFile

from nifds.connectors.private import ARCHIVE_SHA, digest, number, timestamp
from nifds.research.assurance import block_interval, drift, regime
from nifds.research.baseline import fit, score
from nifds.research.calibration import calibrate, diagnostics, frozen_calibration, predict
from nifds.research.replay import FEATURES, Bar, examples, fingerprint
from nifds.research.study import fit_mean

UNIVERSE = "HDFCBANK RELIANCE TCS INFY ICICIBANK SBIN AXISBANK ITC MARUTI KOTAKBANK LT ASIANPAINT SUNPHARMA WIPRO NTPC TITAN HINDUNILVR BAJFINANCE HCLTECH CIPLA".split()
DAILY = ("within_session", "range", "average_5")
PERIODS = [
    ("2018-01-01", "2019-12-31"),
    ("2020-01-01", "2020-06-30"),
    ("2020-07-01", "2020-12-31"),
    ("2021-01-01", "2021-04-30"),
]


def read_archive(payload):
    if digest(payload) != ARCHIVE_SHA:
        raise ValueError("Archive checksum changed. Review the data release.")
    bars = {}
    with ZipFile(io.BytesIO(payload)) as z:
        profiles = {
            r["Symbol"]: r
            for r in csv.DictReader(io.StringIO(z.read("stock_metadata.csv").decode()))
        }
        for symbol in UNIVERSE:
            rows = {}
            for r in csv.DictReader(io.StringIO(z.read(symbol + ".csv").decode())):
                d = date.fromisoformat(r["Date"]).isoformat()
                if d < "2018-01-01":
                    continue
                o, h, lo, c = (number(float(r[k])) for k in ("Open", "High", "Low", "Close"))
                v = int(r["Volume"])
                if (
                    d in rows
                    or d > "2021-04-30"
                    or r["Symbol"] != symbol
                    or r["Series"] != "EQ"
                    or v < 0
                    or not lo <= min(o, c) <= max(o, c) <= h
                ):
                    raise ValueError("Archive failed bar validation")
                rows[d] = [o, h, lo, c, v]
            bars[symbol] = rows
    return bars, profiles


def intraday(r):
    return r[3] / r[0] - 1


def period(bars, days):
    rows = []
    for name, prices in bars.items():
        for i in range(4, len(days) - 1):
            at, target = days[i], days[i + 1]
            r = prices[at]
            y = intraday(prices[target])
            rows.append(
                dict(
                    symbol=name,
                    at=at,
                    matured=target,
                    x=[
                        intraday(r),
                        (r[1] - r[2]) / r[0],
                        fmean(intraday(prices[t]) for t in days[i - 4 : i + 1]),
                    ],
                    realized_return=y,
                    y=0 if y > 0.002 else 2 if y < -0.002 else 1,
                )
            )
    return sorted(rows, key=lambda r: (r["at"], r["symbol"]))


def train(rows, calibration, features):
    model = fit(rows, epochs=20, features=features)
    model["mean_coefficients"] = fit_mean(rows, model)
    model["calibration"] = (frozen_calibration if features == DAILY else calibrate)(
        model, calibration
    )
    return model


def compare(model, prior, rows):
    times = []
    days = defaultdict(list)
    for row in rows:
        t = time.perf_counter()
        proba = predict(model, row)[0]
        times.append(time.perf_counter() - t)
        y = row["y"]
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in (*prior, *proba)):
            raise ValueError("Invalid study scores")
        days[row["at"][:10]].append(math.log(max(1e-12, proba[y])) - math.log(max(1e-12, prior[y])))
    paired = [fmean(days[d]) for d in sorted(days)]
    return dict(
        n=len(rows),
        days=len(days),
        control=score(rows, [prior] * len(rows)),
        candidate=diagnostics(model, rows),
        difference=fmean(paired),
        intervals={str(k): block_interval(paired, k) for k in (5, 10)},
        case_hash=fingerprint([(r["symbol"], r["at"], r["matured"]) for r in rows]),
        p95_ms=round(1000 * sorted(times)[math.ceil(0.95 * len(times)) - 1], 5),
    )


def study_archive(payload):
    bars, profiles = read_archive(payload)
    common = sorted(set.intersection(*(set(v) for v in bars.values())))
    if any(set(rows) != set(common) for rows in bars.values()) or len(common) != 823:
        raise ValueError("Incomplete basket")
    splits = [[d for d in common if a <= d <= b] for a, b in PERIODS]
    manifest = dict(
        protocol="22A",
        dataset=ARCHIVE_SHA,
        universe=UNIVERSE,
        split_hash=fingerprint(splits),
        metric="daily paired log loss reduction",
        comparator="fit class frequencies",
        required_days=60,
        required_coverage=0.95,
        features=DAILY,
        epochs=20,
        seed=42,
    )
    trial = fingerprint(manifest)
    if trial != "053430657a4e3ce2b8f1e8a5954de1a3a815fc66452fba875f9eb3ebd071463a":
        raise ValueError("Retired trial definition changed")
    fitrows, cal, dev = [period(bars, ds) for ds in splits[:3]]
    model = train(fitrows, cal, DAILY)
    prior = [sum(r["y"] == k for r in fitrows) / len(fitrows) for k in range(3)]
    development = compare(model, prior, dev)
    final = period(bars, splits[3])
    coverage = len(final) / ((len(splits[3]) - 5) * len(UNIVERSE))
    if coverage < 0.95 or len(splits[3]) - 5 < 60:
        raise ValueError("Insufficient final coverage")
    result = compare(model, prior, final)

    def moves(d):
        return [intraday(prices[d]) for prices in bars.values()]

    thresholds = quantiles([pstdev(moves(day)) for day in splits[0]], n=10, method="inclusive")
    last = common[-1]
    label = regime(moves(last), len(bars), thresholds[0], thresholds[-1])
    cards = []
    for name, prices in bars.items():
        cards.append(
            dict(
                symbol=name,
                name=profiles[name]["Company Name"],
                isin=profiles[name]["ISIN Code"],
                sector=profiles[name]["Industry"],
                close=prices[last][3],
                move=intraday(prices[last]),
                trend=[prices[d][3] for d in common[-60:]],
                volume=prices[last][4],
                drift=drift([r for r in final if r["symbol"] == name], model),
            )
        )
    return dict(
        trial=trial,
        manifest=manifest,
        model_hash=fingerprint(model),
        training_hash=fingerprint(fitrows),
        train=len(fitrows),
        calibration=len(cal),
        start=common[0],
        end=last,
        days=len(common),
        bars=len(bars) * len(common),
        profile=cards,
        regime=label,
        development=development,
        final=result,
        coverage=coverage,
        intervals=PERIODS,
        status="RETIRED_EXPLORATORY",
        approved=False,
    )


def minute_study(key, rows):
    """Use only complete regular sessions. Modelled receipt lags, never claimed observed."""
    sessions = defaultdict(list)
    seen = {}
    for r in rows:
        if len(r) < 6 or type(r[5]) is not int or r[5] < 0:
            raise ValueError("Invalid minute volume")
        at = timestamp(r[0]).astimezone(UTC)
        if at.second or at.microsecond or not 226 <= at.hour * 60 + at.minute <= 600:
            raise ValueError("Outside regular minute grid")
        try:
            prices = [Decimal(str(v)) for v in r[1:5]]
        except ArithmeticError as e:
            raise ValueError("Malformed candle") from e
        opening, high, low, close = prices
        if (
            not all(v.is_finite() for v in prices)
            or not 0 < low <= min(opening, close) <= max(opening, close) <= high
        ):
            raise ValueError("Invalid OHLC")
        bar = Bar(
            key, at, at + timedelta(seconds=2), 1, *prices, r[5], adjustment="provider-as-delivered"
        )
        if at in seen:
            if seen[at] != bar:
                raise ValueError("Conflicting minute")
            continue
        seen[at] = bar
        sessions[at.date()].append(bar)
    valid = [d for d in sorted(sessions) if len(sessions[d]) == 375]
    if len(valid) < 6:
        raise ValueError("At least six complete sessions required")
    by_horizon = examples([b for d in valid for b in sessions[d]], minutes_per_day=375)
    trials = []
    for h, samples in by_horizon.items():
        training = [s for s in samples if s["matured"][:10] < valid[-3].isoformat()]
        cal = [s for s in samples if s["at"][:10] == valid[-3].isoformat()]
        checks = [s for s in samples if s["at"][:10] >= valid[-2].isoformat()]
        if not training or not cal or not checks or {r["y"] for r in training} != {0, 1, 2}:
            raise ValueError("Insufficient classes or sessions")
        model = train(training, cal, FEATURES)
        prior = [sum(r["y"] == k for r in training) / len(training) for k in range(3)]
        trials.append(
            dict(
                horizon=h,
                model_hash=fingerprint(model),
                training=len(training),
                drift=drift(checks, model),
                evaluation=compare(model, prior, checks),
            )
        )
    return dict(
        symbol=key,
        days=len(valid),
        incomplete=len(sessions) - len(valid),
        start=valid[0].isoformat(),
        end=valid[-1].isoformat(),
        trials=trials,
        status="EXPLORATORY",
    )

"""Price-only directional research. No broker, clock, paper-account or network dependencies."""

from bisect import bisect_left
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from math import isclose, log, sqrt
from statistics import fmean, median

VERSION = "direction-3.3.0"
IST = timezone(timedelta(hours=5, minutes=30))
INTRADAY = (5, 15)
MONTHS = (1, 2, 3)
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)


def anniversary(d, months):
    """Calendar month addition. Cap month-end days and roll to the first observed session in training."""
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    return date(y, m + 1, min(d.day, monthrange(y, m + 1)[1]))


@dataclass(frozen=True, slots=True)
class Case:
    start: date | datetime
    end: date | datetime
    features: tuple
    change: float
    label: int


def features(prices, daily):
    # Keep magnitudes comparable across instruments. All inputs end at the origin.
    windows = (5, 20, 60) if daily else (1, 5, 14)
    returns = [log(b / a) for a, b in zip(prices, prices[1:], strict=False)]
    vol = max(0.002 if daily else 0.0002, sqrt(sum(v * v for v in returns) / len(returns)))
    # Disjoint windows avoid counting the most recent return three times.
    trend = [
        log(prices[-a - 1] / prices[-b - 1]) / (vol * sqrt(b - a))
        for a, b in zip((0, *windows[:-1]), windows, strict=True)
    ]
    return (*trend, log(vol))


def direction(change, band):
    if isclose(abs(change), band, rel_tol=0, abs_tol=1e-12):
        return 1
    return 0 if change > band else 2 if change < -band else 1


def make_case(start, end, x, ref, close, daily):
    change = close / ref - 1
    return Case(start, end, x, change, direction(change, 0.005 if daily else 0.0005))


def minute_cases(bars):
    """Closed, ordered one-minute prices. Never bridge a missing bar or cross a session."""
    out = {h: [] for h in INTRADAY}
    start = 0
    for i, (stamp, price) in enumerate(bars):
        if i and (stamp - bars[i - 1][0] != MINUTE or abs(price / bars[i - 1][1] - 1) > 0.10):
            start = i
        for h in INTRADAY:
            origin = i - h
            if origin - start >= 14:
                window = bars[origin - 14 : origin + 1]
                x = features([p for _, p in window], False)
                out[h].append(make_case(window[-1][0], stamp, x, window[-1][1], price, False))
    return out


class DailySeries(list):
    """Reviewed discontinuities belong to the supplied series, never to a global price feed."""

    def __init__(self, bars, reviewed=()):
        super().__init__(bars)
        self.reviewed = frozenset(reviewed)

    def __add__(self, extra):
        return DailySeries(super().__add__(extra), self.reviewed)


def day_cases(bars):
    out = {h: [] for h in MONTHS}
    dates = [t for t, _ in bars]
    start = 0
    origins = {}
    for i, (d, price) in enumerate(bars):
        if i and (
            d - dates[i - 1] > 7 * DAY
            or (abs(price / bars[i - 1][1] - 1) > 0.25 and d not in getattr(bars, "reviewed", ()))
        ):
            start = i
        if i - start >= 60:
            origins[i] = (start, features([p for _, p in bars[i - 60 : i + 1]], True))
    for i, (start, x) in origins.items():
        for h in MONTHS:
            target = anniversary(dates[i], h)
            j = bisect_left(dates, target)
            if j in origins and origins[j][0] == start and dates[j] <= target + 7 * DAY:
                out[h].append(make_case(dates[i], dates[j], x, bars[i][1], bars[j][1], True))
    return out


def reference_features(bars, daily):
    window = bars[-61:] if daily else bars[-15:]
    if len(window) < (61 if daily else 15):
        return None
    for (a, old), (b, new) in zip(window, window[1:], strict=False):
        if (b - a > 7 * DAY if daily else b - a != MINUTE) or (
            abs(new / old - 1) > (0.25 if daily else 0.10)
            and not (daily and b in getattr(bars, "reviewed", ()))
        ):
            return None
    return features([p for _, p in window], daily)


def estimate(cases, x, at, daily):
    """Only matured labels can enter the neighbour set, including during historical checks."""
    eligible = [r for r in cases if r.end < at]
    return _estimate_eligible(eligible, x, at, daily)


def _estimate_eligible(eligible, x, at, daily):
    if len(eligible) < (160 if daily else 500):
        return None
    if not daily and len({r.start.date() for r in eligible}) < 5:
        return None
    # Fit four inverse variances exclusively on outcomes known before this origin.
    weights = []
    for values in zip(*(row.features for row in eligible), strict=True):
        mean = fmean(values)
        weights.append(1 / max(0.01, fmean(v * v for v in values) - mean * mean))
    w1, w2, w3, w4 = weights
    a, b, c, d = x
    if not daily:
        at = at.astimezone(IST)
        minutes = at.hour * 60 + at.minute

    def distance(row):
        p, q, r, s = row.features
        dist = w1 * (a - p) ** 2 + w2 * (b - q) ** 2 + w3 * (c - r) ** 2 + w4 * (d - s) ** 2
        if not daily:
            origin = row.start.astimezone(IST)
            dist += ((origin.hour * 60 + origin.minute - minutes) / 120) ** 2
        return dist

    # Avoid counting many copies of a single move as close neighbours.
    chosen = []
    occupied = set()
    for row in sorted(eligible, key=distance):
        if row.start in occupied or (
            daily and any(row.start < peer.end and peer.start < row.end for peer in chosen)
        ):
            continue
        chosen.append(row)
        if len(chosen) == (32 if daily else 100):
            break
        if not daily:
            span = (row.end - row.start) // MINUTE
            occupied.update(row.start + i * MINUTE for i in range(-span + 1, span))
    if len(chosen) < (6 if daily else 30):
        return None
    prior = [(1 + sum(r.label == k for r in eligible)) / (len(eligible) + 3) for k in range(3)]
    prior_weight = min(12, len(chosen) * 0.5) if daily else 12
    probs = [
        (sum(r.label == k for r in chosen) + prior_weight * p) / (len(chosen) + prior_weight)
        for k, p in enumerate(prior)
    ]
    return probs, prior, chosen, len(eligible)


def _top_class_hit(probs, label):
    """Return (hit, tied) without silently awarding ties to Rise over Flat/Fall."""
    peak = max(probs)
    winners = [k for k, v in enumerate(probs) if isclose(v, peak, rel_tol=0, abs_tol=1e-12)]
    return (label in winners and len(winners) == 1), len(winners) > 1


def validate(cases, daily):
    """Check selected recent historical origins with chronological training and a frequency comparator."""
    selected = []
    for case in reversed(cases[int(len(cases) * 0.65) :]):
        if not selected or case.end <= selected[-1].start:
            selected.append(case)
        if len(selected) >= (32 if daily else 20):
            break
    # Sweep chronologically so eligible history grows incrementally instead of rescanning all cases.
    ordered = sorted(cases, key=lambda r: r.end)
    eligible = []
    cursor = 0
    trials = []
    losses = []
    briers = []
    confidence = []
    strict_hits = 0
    ties = 0
    for case in reversed(selected):
        while cursor < len(ordered) and ordered[cursor].end < case.start:
            eligible.append(ordered[cursor])
            cursor += 1
        result = _estimate_eligible(eligible, case.features, case.start, daily)
        if result:
            p, base, _, _ = result
            losses.append(-log(max(1e-12, p[case.label])))
            briers.append(sum((v - int(k == case.label)) ** 2 for k, v in enumerate(p)))
            confidence.append(max(p))
            unambiguous, is_tie = _top_class_hit(p, case.label)
            strict_hits += int(unambiguous)
            ties += int(is_tie)
            trials.append(
                (
                    max(range(3), key=p.__getitem__) == case.label,
                    max(range(3), key=base.__getitem__) == case.label,
                )
            )
    bins = []
    for idx in range(5):
        low = idx * 20
        group = [
            (c, hit)
            for c, (hit, _) in zip(confidence, trials, strict=True)
            if min(4, int(c * 5)) == idx
        ]
        if group:
            bins.append(
                dict(
                    n=len(group),
                    bucket=f"{low}-{low + 20}%",
                    confidence=round(fmean(c for c, _ in group), 4),
                    accuracy=round(fmean(h for _, h in group), 4),
                )
            )
    return dict(
        n=len(trials),
        hits=sum(x for x, _ in trials),
        strict_hits=strict_hits,
        ties=ties,
        baseline=sum(y for _, y in trials),
        log_loss=round(fmean(losses), 4) if trials else None,
        brier=round(fmean(briers), 4) if trials else None,
        reliability=bins,
    )


def distribution(prob):
    parts = [int(v * 100) for v in prob]
    for k in sorted(range(3), key=lambda i: prob[i] * 100 - parts[i], reverse=True)[
        : 100 - sum(parts)
    ]:
        parts[k] += 1
    return parts


def forecast(cases, bars, h, daily, metrics):
    unit = "mo" if daily else "min"
    row = dict(h=h, unit=unit)
    x = reference_features(bars, daily)
    if x is None:
        return dict(
            row,
            reason="Need 61 continuous daily prices without a large jump."
            if daily
            else "Need 15 consecutive closed minutes without a gap or large jump.",
        )
    at, price = bars[-1]
    if daily:
        due = anniversary(at, h)
    else:
        if not at.tzinfo:
            raise ValueError("Minute prices require a time zone")
        at = at.astimezone(IST)
        due = at + h * MINUTE
        if due > at.replace(hour=15, minute=30, second=0, microsecond=0):
            return dict(row, reason="Target is after the regular session.")
    result = estimate(cases, x, at, daily)
    if not result:
        return dict(row, reason="Insufficient comparable history. No estimate.")
    p, _, peers, count = result
    pct = distribution(p)
    rank = sorted(range(3), key=pct.__getitem__, reverse=True)
    signal = ("Rise", "Flat", "Fall")[rank[0]] if pct[rank[0]] - pct[rank[1]] >= 5 else "Mixed"
    return dict(
        row,
        asof=at.isoformat(),
        price=price,
        due=due.isoformat(),
        percent=pct,
        signal=signal,
        neutral_pct=0.5 if daily else 0.05,
        history=count,
        peers=len(peers),
        median_pct=round(100 * median(c.change for c in peers), 3),
        checks=metrics,
    )

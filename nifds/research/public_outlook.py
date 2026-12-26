"""Fixed momentum arithmetic for a personal educational display. No fitting or persistence."""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from nifds.research.direction import DAY, INTRADAY, IST, MINUTE, MONTHS, anniversary

MAX_DELAY = 3 * MINUTE
MAX_GAP = timedelta(seconds=150)
CLOSE = time(15, 30)
OPEN = time(9, 15)
METHOD = "momentum-1"


def in_session(at):
    return at.weekday() < 5 and OPEN <= at.time() < CLOSE


def reading(h, unit, window, due, issued):
    """Average two trailing percentage moves. This score is neither a probability nor a target return."""
    start, first = window[0]
    origin, price = window[-1]
    if unit == "min":
        center = start + (origin - start) / 2
        mid, middle = min(window[1:-1], key=lambda pair: abs(pair[0] - center))
    else:
        mid, middle = window[len(window) // 2]
    full = 100 * (price / first - 1)
    half = 100 * (price / middle - 1)
    score = (full + half) / 2
    band = 0.05 if unit == "min" else 0.5
    signal = "Flat" if abs(score) < 1e-10 else "Rise" if score > 0 else "Fall"
    return dict(
        h=h,
        unit=unit,
        signal=signal,
        price=price,
        asof=origin.isoformat(),
        due=due.isoformat(),
        issued=issued.isoformat(),
        method=METHOD,
        score=score,
        weak=abs(score) < band,
        split=full * half < 0,
        start=start.isoformat(),
        mid=mid.isoformat(),
        points=len(window),
        full=full,
        half=half,
    )


def month_window(bars, h):
    needed = 15 * h + 1
    window = bars[-needed:]
    if len(window) < needed:
        return [], f"Needs {needed} daily closes"
    for (a, x), (b, y) in zip(window, window[1:], strict=False):
        if not a < b <= a + 7 * DAY or abs(y / x - 1) > 0.25:
            return [], "Gap or large price change"
    return window, ""


@dataclass
class Track:
    """Per-instrument, per-session references. Drop duplicate or out-of-sequence observations."""

    samples: list = field(default_factory=list)
    frozen: dict = field(default_factory=dict)
    blocked: datetime | None = None

    def observe(self, at, price, now):
        if not in_session(now) or not in_session(at) or at.date() != now.date():
            return
        if not timedelta(0) <= now - at < MAX_DELAY or (self.blocked and at <= self.blocked):
            return
        if self.samples:
            old, last = self.samples[-1]
            if at < old:
                return
            if at == old:
                if price != last:
                    self.samples.clear()
                    self.blocked = at
                return
            if at - old > MAX_GAP or abs(price / last - 1) > 0.10:
                self.samples.clear()
        self.samples.append((at, price))
        self.samples = [p for p in self.samples[-32:] if at - p[0] <= 9 * MINUTE]

    def freeze(self, h, unit, window, due, now, expiry):
        key = (h, unit)
        previous = self.frozen.get(key)
        anchor = window[-1][0]
        if previous and previous[0] >= anchor:
            if previous[0] == anchor and previous[1] == window:
                return previous[2].copy()
            return dict(h=h, unit=unit, reason="Reference changed · waiting")
        row = reading(h, unit, window, due, now)
        row["expires"] = expiry.isoformat()
        self.frozen[key] = (anchor, window, row)
        return row.copy()

    def minute(self, h, quote, now):
        def missing(reason, **details):
            return dict(h=h, unit="min", reason=reason, **details)

        if not in_session(now):
            return missing("Outside regular hours")
        if not quote:
            return missing("Quote unavailable")
        at = datetime.fromisoformat(quote["asof"])
        if at.date() != now.date() or not in_session(at):
            return missing("No regular-session quote")
        if not timedelta(0) <= now - at < MAX_DELAY:
            return missing("Quote too old or clock mismatch")
        due = at + h * MINUTE
        if due.time() > CLOSE:
            return missing("Target after market close")
        if (
            not self.samples
            or self.samples[-1] != (at, quote["last"])
            or (self.blocked and at <= self.blocked)
        ):
            return missing("Waiting for a new quote")
        span, minimum = (3, 3) if h == 5 else (6, 4)
        # Include the nearest available observation at or before the left edge.
        pos = next(
            (
                i
                for i in range(len(self.samples) - 1, -1, -1)
                if self.samples[i][0] <= at - span * MINUTE
            ),
            None,
        )
        if pos is None or len(self.samples) - pos < minimum:
            elapsed = int((at - self.samples[0][0]).total_seconds())
            return missing(
                f"Collecting · {elapsed // 60}/{span} min", count=len(self.samples), need=minimum
            )
        expiry = min(at + MAX_DELAY, datetime.combine(at.date(), CLOSE, IST), due)
        return self.freeze(h, "min", self.samples[pos:], due, now, expiry)

    def monthly(self, h, bars, now):
        def missing(reason):
            return dict(h=h, unit="month", reason=reason)

        if not bars:
            return missing("Daily history unavailable")
        anchor = bars[-1][0]
        if anchor > now.date() or now.date() - anchor > 5 * DAY:
            return missing("Daily close out of date")
        if anchor == now.date() and now.time() < time(15, 35):
            return missing("Awaiting the final close")
        window, why = month_window(bars, h)
        if why:
            return missing(why)
        expiry = datetime.combine(anchor + 6 * DAY, time(), IST)
        return self.freeze(h, "month", window, anniversary(anchor, h), now, expiry)

    def view(self, quote, daily, now):
        bars = [(date.fromisoformat(row[0]), row[1]) for row in daily]
        return [self.minute(h, quote, now) for h in INTRADAY] + [
            self.monthly(h, bars, now) for h in MONTHS
        ]

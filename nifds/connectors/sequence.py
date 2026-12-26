"""Synthetic one-symbol feed. A gap needs an authoritative full replay, never a later tick."""

from datetime import timedelta

from nifds.research.replay import DELAY, MINUTE, Bar, snapshots


def freshness(clock, *, heartbeat, quote, candle, opened):
    if not opened:
        return "CLOSED"
    for name, value, seconds in (
        ("HEARTBEAT_LOST", heartbeat, 15),
        ("STALE_QUOTE", quote, 10),
        ("LATE_CANDLE", candle, 90),
    ):
        if value is None or not timedelta(0) <= clock - value <= timedelta(seconds=seconds):
            return name
    return "FRESH"


def availability(minutes):
    """Count one observation per scheduled minute. Missing observations count as unavailable."""
    if not minutes:
        return dict(scheduled=0, application=None, provider=None, meets_target=None)
    n = len(minutes)
    app = sum(x is True for x, _ in minutes)
    provider = sum(y is True for _, y in minutes)
    return dict(
        scheduled=n, application=app / n, provider=provider / n, meets_target=app * 1000 >= 995 * n
    )


class ReplayFeed:
    def __init__(self, symbol, first):
        self.symbol = symbol
        self.first = first
        self.bars = []
        self.incidents = []
        self.required = 0
        self.blocked = False

    def _stop(self, reason, seq):
        self.blocked = True
        self.incidents.append(
            dict(
                reason=reason,
                expected=len(self.bars) + 1,
                received=seq if type(seq) is int else None,
            )
        )
        return False

    def push(self, seq, bar):
        if type(seq) is not int or seq < 1:
            return self._stop("MALFORMED", seq)
        if seq <= len(self.bars):
            if bar == self.bars[seq - 1]:
                return False
            return self._stop("CONFLICT", seq)
        try:
            if (
                not isinstance(bar, Bar)
                or bar.symbol != self.symbol
                or bar.revision != 1
                or bar.end != self.first + (seq - 1) * MINUTE
                or bar.available < bar.end
                or type(bar.volume) is not int
                or bar.volume < 0
                or not bar.adjustment
                or not all(
                    v.is_finite() and v > 0 for v in (bar.low, bar.opening, bar.close, bar.high)
                )
                or not bar.low
                <= min(bar.opening, bar.close)
                <= max(bar.opening, bar.close)
                <= bar.high
            ):
                return self._stop("MALFORMED", seq)
        except (ArithmeticError, AttributeError, TypeError, ValueError):
            return self._stop("MALFORMED", seq)
        self.required = max(seq, self.required)
        if self.blocked:
            return self._stop("REBUILD_REQUIRED", seq)
        if seq != len(self.bars) + 1:
            return self._stop("GAP", seq)
        self.bars.append(bar)
        return True

    def rebuild(self, history):
        candidate = ReplayFeed(self.symbol, self.first)
        for i, b in enumerate(history, 1):
            if not candidate.push(i, b):
                return self._stop("BAD_REBUILD", i)
        if (
            len(candidate.bars) < max(1, self.required)
            or candidate.bars[: len(self.bars)] != self.bars
        ):
            return self._stop("INCONSISTENT_REBUILD", len(candidate.bars))
        self.bars = candidate.bars
        self.required = len(self.bars)
        self.blocked = False
        self.incidents.append(dict(reason="REBUILT", received=len(self.bars)))
        return True

    def ready(self, clock, *, quote, heartbeat, opened):
        if not self.bars or self.blocked:
            return "GAP", None
        last = self.bars[-1]
        status = freshness(clock, opened=opened, quote=quote, heartbeat=heartbeat, candle=last.end)
        if status != "FRESH":
            return status, None
        if clock < last.end + DELAY or any(b.available > clock for b in self.bars):
            return "NOT_AVAILABLE", None
        pair = next(snapshots(self.bars, 375, anchor=last.end), None)
        return ("FRESH", pair[0]) if pair else ("INCOMPLETE", None)


def validate_replay(bars, symbols, session_count=8, minutes=75):
    """Validate every expected opening and minute before a bundled simulation can start."""
    sessions = {}
    for b in bars:
        first = b.end.replace(hour=3, minute=46, second=0, microsecond=0)
        key = (b.symbol, first)
        if key not in sessions:
            sessions[key] = ReplayFeed(*key)
        feed = sessions[key]
        seq = (b.end - first) // MINUTE + 1
        if not feed.push(seq, b) or b.available > b.end + DELAY:
            raise ValueError("Out-of-order, incomplete or late replay")
    dates = {first for _, first in sessions}
    if len(dates) != session_count or set(sessions) != {(s, t) for s in symbols for t in dates}:
        raise ValueError("Missing replay session")
    if any(len(feed.bars) != minutes for feed in sessions.values()):
        raise ValueError("Incomplete replay window")
    return dict(sessions=len(dates), instruments=len(symbols), minutes=minutes, accepted=len(bars))

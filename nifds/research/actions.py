"""Pinned sim-split-v1. Confirmed whole-share splits only. Never infer a ratio from a return."""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class Split:
    symbol: str
    first_bar: datetime
    available: datetime
    before: str
    after: str
    shares: int
    policy: str = "sim-split-v1"

    def __post_init__(self):
        if (
            self.first_bar.utcoffset() is None
            or self.available.utcoffset() is None
            or self.policy != "sim-split-v1"
            or type(self.shares) is not int
            or not 2 <= self.shares <= 100
            or not self.before
            or not self.after
            or self.before == self.after
        ):
            raise ValueError("Unsupported split policy or factor")


def normalize_window(bars, actions, cutoff):
    """Return prices/volumes in the last bar's units, plus the applied point-in-time evidence."""
    if not bars:
        raise ValueError("An adjustment needs a window")
    result = []
    used = []
    factor = 1
    next_bar = None
    for bar in reversed(bars):
        if bar.symbol != bars[-1].symbol:
            return None
        if next_bar and bar.adjustment != next_bar.adjustment:
            matches = [
                a
                for a in actions
                if a.symbol == bar.symbol
                and a.first_bar == next_bar.end
                and a.before == bar.adjustment
                and a.after == next_bar.adjustment
                and a.available <= cutoff
            ]
            if len(matches) != 1:
                return None
            action = matches[0]
            factor *= action.shares
            used.append(
                [
                    action.policy,
                    action.first_bar.isoformat(),
                    action.available.isoformat(),
                    action.before,
                    action.after,
                    action.shares,
                ]
            )
        if factor != 1:
            ratio = Decimal(factor)
            result.append(
                replace(
                    bar,
                    opening=bar.opening / ratio,
                    close=bar.close / ratio,
                    high=bar.high / ratio,
                    low=bar.low / ratio,
                    volume=bar.volume * factor,
                    adjustment=bars[-1].adjustment,
                )
            )
        else:
            result.append(bar)
        next_bar = bar
    return result[::-1], used[::-1], factor

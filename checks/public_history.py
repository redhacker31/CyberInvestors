"""Frozen, untrained monthly rule. Descriptive check on a pre-2021 archive only."""

import os
from bisect import bisect_left
from collections import Counter
from datetime import date, datetime, time
from pathlib import Path

from nifds.research.archive import read_archive
from nifds.research.direction import DAY, IST, MONTHS, anniversary
from nifds.research.public_outlook import Track


def compare(raw):
    # Use non-overlapping outcomes within an instrument and horizon.
    # Use the same realised dates for an always-Rise comparator.
    results = {h: Counter() for h in MONTHS}
    for history in raw.values():
        bars = sorted(
            (date.fromisoformat(s), item[3]) for s, item in history.items() if s < "2021-01-01"
        )
        dates = [p[0] for p in bars]
        for h in MONTHS:
            track = Track()
            count = results[h]
            i = 45
            while i < len(dates):
                d, price = bars[i]
                target = anniversary(d, h)
                j = bisect_left(dates, target)
                if j == len(dates):
                    break
                row = track.monthly(h, bars[: i + 1], datetime.combine(d, time(18), IST))
                if "signal" not in row or dates[j] - target > 7 * DAY:
                    count["skipped"] += 1
                    i = j
                    continue
                if row["asof"] != d.isoformat() or row["due"] != target.isoformat():
                    raise ValueError("Reference or target changed")
                close = bars[j][1]
                actual = "Rise" if close > price else "Fall" if close < price else "Flat"
                count["tested"] += 1
                count["hits"] += row["signal"] == actual
                count["base"] += actual == "Rise"
                i = j
    return results


if __name__ == "__main__":
    data, _ = read_archive(Path(os.environ["ARCHIVE_INPUT"]).read_bytes())
    for horizon, row in compare(data).items():
        if not row["tested"]:
            raise ValueError("Missing historical observations")
        print(
            f"Fixed rule, {horizon} mo. {row['hits']}/{row['tested']} exact signs, always rise {row['base']}, skipped {row['skipped']}."
        )

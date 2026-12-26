"""Common UTC windows for the registered multi-instrument experiment."""

from datetime import UTC, datetime, timedelta


def instant(text):
    value = datetime.fromisoformat(text)
    if value.utcoffset() is None:
        raise ValueError("An explicit UTC offset is required")
    return value.astimezone(UTC)


def partition(rows, boundaries, *, purge_seconds, delay_ms):
    """Half-open intervals. Never load the sealed window, even when input includes it."""
    if (
        type(purge_seconds) is not int
        or purge_seconds < 0
        or type(delay_ms) is not int
        or delay_ms < 0
    ):
        raise ValueError("Negative or fractional time margin")
    names = ("train", "validation", "calibration", "diagnostic", "final_test")
    bounds = [(instant(boundaries[k]["start_at"]), instant(boundaries[k]["end_at"])) for k in names]
    if any(a >= b for a, b in bounds) or any(
        left[1] > right[0] for left, right in zip(bounds[:-1], bounds[1:], strict=True)
    ):
        raise ValueError("Overlapping or shuffled split")
    parts = {k: [] for k in names[:-1]}
    excluded = {"outside": 0, "overlap": 0, "sealed": 0}
    margin = timedelta(seconds=purge_seconds)
    delay = timedelta(milliseconds=delay_ms)
    for row in rows:
        anchor = instant(row["at"])
        if anchor >= bounds[-1][0]:
            excluded["sealed"] += 1
            continue
        for i, k in enumerate(parts):
            start, end = bounds[i]
            if start <= anchor < end:
                ready = instant(row["cutoff"])
                matured = instant(row["matured"])
                if not anchor <= ready < matured:
                    raise ValueError("Invalid label clock")
                if (
                    matured + delay >= end
                    or max(ready + margin, matured + delay) >= bounds[i + 1][0]
                ):
                    excluded["overlap"] += 1
                else:
                    parts[k].append(row)
                break
        else:
            excluded["outside"] += 1
    return parts, excluded

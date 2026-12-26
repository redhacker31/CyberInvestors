"""Optional, fixed engineering smoke test on pre-2021 prices from the authorized archive.

Only verifies that the new monthly code runs on dated equities. No tuning,
validation claim, new access to retired holdout labels or archived prices shipped.
"""

import os
from collections import Counter
from datetime import date
from pathlib import Path

from apps.outlook.service import train
from nifds.research.archive import read_archive
from nifds.research.direction import MONTHS, forecast


def run(archive):
    raw, _ = read_archive(archive)
    counts = Counter()
    comparisons = Counter()
    baseline = Counter()
    samples = Counter()
    for rows in raw.values():
        prices = sorted((date.fromisoformat(d), v[3]) for d, v in rows.items() if d < "2021-01-01")
        if prices[-1][0] != date(2020, 12, 31):
            raise ValueError("Unexpected cutoff")
        for h, (cases, checks) in train(prices, True).items():
            if not all(row.end <= prices[-1][0] for row in cases):
                raise ValueError("Future outcome")
            result = forecast(cases, prices, h, True, checks)
            if "reason" in result:
                continue
            if not sum(result["percent"]) == 100 or result["asof"] != "2020-12-31":
                raise ValueError("Bad distribution or origin")
            counts[h] += 1
            comparisons[h] += checks["hits"]
            baseline[h] += checks["baseline"]
            samples[h] += checks["n"]
    for h in MONTHS:
        print(
            f"Historical smoke test {h} mo, {counts[h]} of {len(raw)} reports, historical matches {comparisons[h]}/{samples[h]}, frequency baseline {baseline[h]}/{samples[h]}."
        )
        if counts[h] < 1:
            raise ValueError("No historical outputs")


if __name__ == "__main__":
    run(Path(os.environ["ARCHIVE_INPUT"]).read_bytes())

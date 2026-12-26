from dataclasses import replace
from datetime import timedelta

import pytest

from nifds.research.replay import snapshots
from nifds.research.workload import at_minute, reference_session


def test_reference_panel():
    bars = reference_session()
    times = sorted({b.end for b in bars})
    assert len(times[15:-15]) == 60
    at = times[20]
    rows = at_minute(bars, at)
    assert len({r["x"] for r in rows}) == 20
    assert rows == [r for r, _ in snapshots(bars) if r["at"] == at.isoformat()]
    assert rows == at_minute([b for b in bars if b.end <= at], at)
    late = replace(bars[20], available=at + timedelta(seconds=4))
    with pytest.raises(ValueError, match="Incomplete"):
        at_minute([*bars[:20], late, *bars[21:]], at)

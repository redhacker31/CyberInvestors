from nifds.research.events import disclosures, enrich, extract


def test_availability_duplicates_and_correction():
    events = disclosures(["2026-12-09"])
    news = [e for e in events if e["symbol"] == "SIM.A"]
    base = dict(symbol="SIM.A", at="2026-12-09T04:01:00+00:00", x=())
    rows = [dict(base, cutoff=t) for t in [news[0]["received"], *(e["available"] for e in news)]]
    result = enrich(rows, events[::-1])
    assert [r["x"][0] for r in result] == [0, 0.04, 0.04, 0.02]
    assert result[1]["event_version"] == result[2]["event_version"]
    assert result[0]["event_version"] is None
    assert extract("Supply agreement of INR 100 crore")["annual_scale"] is None

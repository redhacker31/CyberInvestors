"""Timestamped synthetic disclosures with explicit availability and corrections."""

import re
from datetime import datetime, timedelta

from nifds.research.replay import SYMBOLS

SECTORS = dict(
    zip(SYMBOLS, ["Industrials", "Technology", "Banks", "Industrials", "Banks"], strict=True)
)
EVENT_FEATURES = ("annual_scale", "outlook", "event_present")


def extract(text):
    match = re.fullmatch(r"Supply agreement of INR (\d+) crore over ([1-9]\d*) years", text)
    if match:
        amount, years = map(int, match.groups())
        return dict(
            kind="Contract",
            amount=amount,
            years=years,
            annual_scale=amount / years / 25000,
            outlook=0,
            unknown="Payment terms, execution schedule and margins",
        )
    tone = {"Guidance raised": 1, "Guidance reduced": -1}.get(text)
    if tone is not None:
        return dict(
            kind="Guidance", annual_scale=None, outlook=tone, unknown="Magnitude and consensus"
        )
    return dict(kind="Unclassified", annual_scale=None, outlook=0, unknown="Manual review required")


def disclosures(days):
    items = []
    for i, day in enumerate(days):
        for j, symbol in enumerate(SYMBOLS):
            event_id = f"{day}-{symbol}"
            origin = datetime.fromisoformat(day + "T03:46:00+00:00") + timedelta(minutes=9 + 4 * j)
            value = 5000 if j == 0 else 1000 * (1 + (i + j) % 6)
            headline = (
                f"Supply agreement of INR {value} crore over 5 years"
                if j % 2 == 0
                else ("Guidance raised" if (i + j) % 3 else "Guidance reduced")
            )
            editions = [("Original", 0, headline), ("Duplicate", 1, headline)]
            if j == 0:
                editions.append(
                    ("Correction", 26, "Supply agreement of INR 2500 crore over 5 years")
                )
            for relation, delta, title in editions:
                published = origin + timedelta(minutes=delta)
                received = published + timedelta(seconds=12)
                available = received + timedelta(seconds=34)
                items.append(
                    dict(
                        id=event_id,
                        symbol=symbol,
                        relation=relation,
                        title=title,
                        published=published.isoformat(),
                        received=received.isoformat(),
                        available=available.isoformat(),
                        **extract(title),
                    )
                )
    return sorted(items, key=lambda e: datetime.fromisoformat(e["available"]))


def enrich(rows, events):
    enriched = []
    for row in rows:
        key = row["at"][:10] + "-" + row["symbol"]
        eligible = [
            e
            for e in events
            if e["id"] == key
            and datetime.fromisoformat(e["available"]) <= datetime.fromisoformat(row["cutoff"])
            and e["relation"] != "Duplicate"
        ]
        active = max(eligible, key=lambda e: datetime.fromisoformat(e["available"]), default=None)
        x = (active["annual_scale"] or 0, active["outlook"], 1) if active else (0, 0, 0)
        enriched.append(
            dict(row, x=(*row["x"], *x), event_version=active["available"] if active else None)
        )
    return enriched

"""Optional local records of forecasts, with outcomes added only after the target."""

import json
import sqlite3
from bisect import bisect_left
from contextlib import closing
from datetime import date, datetime, timedelta

from nifds.research.direction import VERSION, direction
from nifds.version import canonical_provider, provider_aliases


class Journal:
    def __init__(self, root, provider):
        root.mkdir(exist_ok=True, parents=True)
        self.path = root / "forecast-journal.sqlite3"
        self.provider = canonical_provider(provider)
        self.aliases = provider_aliases(provider)
        with closing(sqlite3.connect(self.path, timeout=4)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS calls(
                  id INTEGER PRIMARY KEY,provider TEXT, instrument TEXT,model TEXT,
                  unit TEXT,h INTEGER,origin TEXT,target TEXT,issued TEXT,forecast TEXT,
                  UNIQUE(provider,instrument,model,unit,h,origin));
                CREATE TABLE IF NOT EXISTS outcomes(
                  call_id INTEGER PRIMARY KEY REFERENCES calls(id),observed TEXT,recorded TEXT,
                  price REAL,actual INTEGER,hit INTEGER,brier REAL);
                CREATE TRIGGER IF NOT EXISTS keep_calls BEFORE UPDATE ON calls
                  BEGIN SELECT RAISE(ABORT,'Immutable forecast'); END;
                CREATE TRIGGER IF NOT EXISTS keep_results BEFORE UPDATE ON outcomes
                  BEGIN SELECT RAISE(ABORT,'Immutable outcome'); END;
                CREATE TRIGGER IF NOT EXISTS keep_call_rows BEFORE DELETE ON calls
                  BEGIN SELECT RAISE(ABORT,'Immutable forecast'); END;
                CREATE TRIGGER IF NOT EXISTS keep_result_rows BEFORE DELETE ON outcomes
                  BEGIN SELECT RAISE(ABORT,'Immutable outcome'); END;
            """)

    def process(self, key, rows, minute, daily, now):
        identity = (self.provider, key, VERSION)
        marks = ",".join("?" for _ in self.aliases)
        scope = (*self.aliases, key, VERSION)
        dates = [d for d, _ in daily]
        minutes = dict(minute)
        with closing(sqlite3.connect(self.path, timeout=4)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for r in rows:
                if "signal" not in r:
                    continue
                issued = datetime.fromisoformat(r["issued"])
                if r["unit"] == "min" and issued >= datetime.fromisoformat(r["due"]):
                    continue
                existing = db.execute(
                    f"""SELECT forecast FROM calls WHERE provider IN ({marks}) AND instrument=? AND model=?
                    AND unit=? AND h=? AND origin=? ORDER BY CASE WHEN provider=? THEN 0 ELSE 1 END LIMIT 1""",
                    (*scope, r["unit"], r["h"], r["asof"], self.provider),
                ).fetchone()
                if existing is None:
                    db.execute(
                        """INSERT OR IGNORE INTO calls(provider,instrument,model,unit,h,origin,target,issued,forecast)
                        VALUES(?,?,?,?,?,?,?,?,?)""",
                        (
                            *identity,
                            r["unit"],
                            r["h"],
                            r["asof"],
                            r["due"],
                            r["issued"],
                            json.dumps(r, allow_nan=False),
                        ),
                    )
                    original = db.execute(
                        """SELECT forecast FROM calls WHERE provider=? AND instrument=? AND model=?
                        AND unit=? AND h=? AND origin=?""",
                        (*identity, r["unit"], r["h"], r["asof"]),
                    ).fetchone()
                else:
                    original = existing
                frozen = json.loads(original[0])
                if frozen["origin_hash"] != r["origin_hash"]:
                    raise ValueError("Revised origin")
                r.update(frozen)
            pending = db.execute(
                f"""SELECT id,forecast FROM calls WHERE provider IN ({marks}) AND instrument=? AND model=?
                AND NOT EXISTS(SELECT FROM_OUT.call_id FROM outcomes FROM_OUT WHERE FROM_OUT.call_id=calls.id)""",
                scope,
            ).fetchall()
            for uid, payload in pending:
                r = json.loads(payload)
                if r["unit"] == "min":
                    t = datetime.fromisoformat(r["due"])
                    if t > now or t not in minutes:
                        continue
                    price = minutes[t]
                else:
                    due = date.fromisoformat(r["due"])
                    i = bisect_left(dates, due)
                    if i >= len(dates) or dates[i] > min(now.date(), due + timedelta(days=7)):
                        continue
                    t, price = daily[i]
                    if any(
                        date.fromisoformat(r["asof"][:10]) < d <= t
                        for d in getattr(daily, "reviewed", ())
                    ):
                        continue
                label = direction(price / r["price"] - 1, r["neutral_pct"] / 100)
                probs = r["percent"]
                peak = max(probs)
                # Do not silently award a tie to Rise when multiple classes share the maximum.
                is_hit = int(probs.count(peak) == 1 and label == probs.index(peak))
                brier = sum((v / 100 - (i == label)) ** 2 for i, v in enumerate(probs))
                db.execute(
                    "INSERT INTO outcomes VALUES(?,?,?,?,?,?,?)",
                    (
                        uid,
                        t.isoformat(),
                        now.isoformat(),
                        price,
                        label,
                        is_hit,
                        brier,
                    ),
                )
            return [
                dict(unit=unit, h=h, total=total, scored=n, hits=hits or 0, brier=brier)
                for unit, h, total, n, hits, brier in db.execute(
                    f"""SELECT unit,h,count(*),count(o.actual),sum(o.hit),avg(o.brier)
                  FROM calls c LEFT JOIN outcomes o ON o.call_id=c.id WHERE provider IN ({marks}) AND instrument=? AND model=?
                  GROUP BY unit,h ORDER BY unit,h""",
                    scope,
                )
            ]

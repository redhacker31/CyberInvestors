"""Load the portable replay and its disclosures into the same offline source."""

from hashlib import sha256
from uuid import UUID, uuid5

from psycopg.types.json import Jsonb

from nifds.research.events import SECTORS, disclosures, extract
from nifds.research.replay import MINUTE, SYMBOLS, fingerprint, parse, synthetic_csv

SOURCE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
UNIVERSE = "SIM"


def identity(key):
    return uuid5(UUID(SOURCE), key)


def grant(db, purpose):
    row = db.execute(
        """SELECT g.id FROM nifds.source_grants g JOIN nifds.sources s
        ON s.id=g.source_id WHERE s.id=%s AND s.kind='FIXTURE' AND s.enabled
        AND g.purpose=%s AND g.valid_from<=statement_timestamp() AND g.expires_at>statement_timestamp()
        AND g.revoked_at IS NULL ORDER BY g.valid_from DESC LIMIT 1""",
        (SOURCE, purpose),
    ).fetchone()
    return row["id"] if row else None


def load_market(db):
    csv = synthetic_csv()
    bars = parse(csv)
    days = sorted({b.end.date().isoformat() for b in bars})
    events = disclosures(days)
    batch = identity("replay-v1")
    digest = fingerprint([csv, events, SECTORS])
    inserted = db.execute(
        """INSERT INTO nifds.ingestion_batches
        (id,source_id,started_at,completed_at,status,raw_uri,raw_sha256,record_count)
        VALUES (%s,%s,now(),now(),'COMPLETED','fixture:replay-v1',%s,%s)
        ON CONFLICT(id) DO NOTHING RETURNING id""",
        (batch, SOURCE, digest, len(bars) + len(events)),
    ).fetchone()
    if not inserted:
        if not db.execute(
            """SELECT 1 FROM nifds.ingestion_batches
              WHERE id=%s AND raw_sha256=%s AND status='COMPLETED'""",
            (batch, digest),
        ).fetchone():
            raise ValueError("Synthetic replay changed under existing batch ID")
        return
    for symbol in SYMBOLS:
        instrument = identity(symbol)
        db.execute(
            """INSERT INTO nifds.instruments(id,exchange,segment,display_name)
            VALUES (%s,'NSE','CASH',%s)""",
            (instrument, "Synthetic " + symbol),
        )
        db.execute(
            """INSERT INTO nifds.instrument_aliases
           (id,instrument_id,provider,provider_token,symbol,valid_from,tick_size,recorded_at)
           VALUES (%s,%s,'fixture',%s,%s,'2026-01-01',0.01,'2026-01-01')""",
            (identity("alias:" + symbol), instrument, symbol, symbol),
        )
        db.execute(
            """INSERT INTO nifds.universe_history VALUES
            (%s,%s,'2026-01-01','2026-01-01',true,%s,%s)""",
            (UNIVERSE, instrument, SECTORS[symbol], SOURCE),
        )
    with db.cursor().copy("""COPY nifds.market_bars
        (id,instrument_id,source_id,batch_id,bar_start,bar_end,received_at,available_at,
        open_price,high_price,low_price,close_price,volume,revision,is_final,quality,
        adjustment_version,payload_sha256) FROM STDIN""") as stream:
        for b in bars:
            stream.write_row(
                (
                    identity(f"{b.symbol}:{b.end.isoformat()}:{b.revision}"),
                    identity(b.symbol),
                    SOURCE,
                    batch,
                    b.end - MINUTE,
                    b.end,
                    b.available,
                    b.available,
                    b.opening,
                    b.high,
                    b.low,
                    b.close,
                    b.volume,
                    b.revision,
                    True,
                    "VALID",
                    "sim-raw",
                    fingerprint([str(v) for v in vars(b).values()]),
                )
            )
    for e in events:
        add_version(
            db,
            e["id"],
            identity(e["symbol"]),
            e["title"],
            e["relation"],
            e["published"],
            e["received"],
            e["available"],
        )


def add_version(db, key, instrument, title, relation, published, received, available, version=None):
    event = identity("event:" + key)
    item = identity("item:" + key)
    original = identity("Original:" + key)
    version = version or identity(relation + ":" + key)
    facts = extract(title)
    if relation == "Original":
        db.execute(
            """INSERT INTO nifds.event_clusters VALUES
           (%s,%s,%s,%s,%s,%s,'synthetic-v1',%s) ON CONFLICT(id) DO NOTHING""",
            (event, instrument, facts["kind"].upper(), available, available, title, key),
        )
    if relation == "Duplicate":
        item = identity("duplicate:" + key)
    if relation != "Correction":
        db.execute(
            """INSERT INTO nifds.news_items(id,source_id,provider_item_id,first_received_at)
            VALUES (%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
            (item, SOURCE, str(item), received),
        )
    link = {"Original": "SUPPORT", "Duplicate": "DUPLICATE", "Correction": "UPDATE"}[relation]
    db.execute(
        """INSERT INTO nifds.news_versions
        (id,news_item_id,revision,published_at,received_at,processed_at,available_at,headline,
         body_sha256,extraction,extractor_version,availability_basis,quality,supersedes_id)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'template-v1',%s,'VALID',%s)
        ON CONFLICT(id) DO NOTHING""",
        (
            version,
            item,
            2 if link == "UPDATE" else 1,
            published,
            received,
            available,
            available,
            title,
            sha256(title.encode()).hexdigest(),
            Jsonb(facts),
            "OBSERVED" if published else "ASSUMED_DELAY",
            original if link == "UPDATE" else None,
        ),
    )
    db.execute(
        """INSERT INTO nifds.event_links VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
        (event, version, link, available),
    )


def link_example(db, issue):
    # Only availability is known in the frozen example. Use it as the receipt upper bound.
    (evidence,) = issue.evidence
    title = "Supply agreement of INR 5000 crore over 5 years"
    add_version(
        db,
        "DEMO.A",
        issue.instrument_id,
        title,
        "Original",
        None,
        evidence.available_at,
        evidence.available_at,
        evidence.source_id,
    )
    db.execute(
        """INSERT INTO nifds.forecast_evidence
        (id,forecast_id,news_version_id,evidence_role,observation,available_at)
        VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
        (
            evidence.id,
            issue.id,
            evidence.source_id,
            evidence.role,
            evidence.observation,
            evidence.available_at,
        ),
    )

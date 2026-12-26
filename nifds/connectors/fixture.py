"""Only bundled synthetic observations are eligible in the offline profile."""

import json
from hashlib import sha256
from uuid import uuid4

from psycopg.types.json import Jsonb

from nifds.connectors.market import SOURCE, grant, link_example, load_market
from nifds.domain.forecast import Forecast

BATCH = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def digest(data):
    return sha256(data).hexdigest()


def seed(db, settings):
    bars = (settings.artifact_dir / "revisions.json").read_bytes()
    observations = json.loads(bars)
    raw = (settings.artifact_dir / "forecast_example.json").read_bytes()
    issue = Forecast.model_validate_json(raw)
    if observations["synthetic"] is not True or "ILLUSTRATIVE_FIXTURE" not in issue.reason_codes:
        raise ValueError("Expected synthetic data")
    db.execute("SELECT pg_advisory_xact_lock(942814)")
    if not all(grant(db, p) for p in ("INGEST", "STORE")):
        raise ValueError("Offline source unavailable for ingestion or storage")
    db.execute(
        """INSERT INTO nifds.instruments(id,exchange,segment,display_name)
           VALUES (%s,'NSE','CASH','Synthetic company A') ON CONFLICT(id) DO NOTHING""",
        (issue.instrument_id,),
    )
    db.execute(
        """INSERT INTO nifds.instrument_aliases
        (id,instrument_id,provider,provider_token,symbol,valid_from,tick_size,recorded_at)
        VALUES (%s,%s,'fixture','A','DEMO.A','2026-01-01',0.05,'2026-01-01') ON CONFLICT DO NOTHING""",
        (uuid4(), issue.instrument_id),
    )
    db.execute(
        """INSERT INTO nifds.sources(id,name,kind,config_version)
               VALUES (%s,'Offline sample','FIXTURE','2') ON CONFLICT(id) DO NOTHING""",
        (SOURCE,),
    )
    db.execute(
        """INSERT INTO nifds.ingestion_batches
        (id,source_id,started_at,completed_at,status,raw_uri,raw_sha256,record_count)
        VALUES (%s,%s,now(),now(),'COMPLETED','fixture:revisions.json',%s,2)
        ON CONFLICT DO NOTHING""",
        (BATCH, SOURCE, digest(bars)),
    )
    stored = db.execute(
        "SELECT raw_sha256 FROM nifds.ingestion_batches WHERE id=%s AND source_id=%s",
        (BATCH, SOURCE),
    ).fetchone()
    if not stored or stored["raw_sha256"] != digest(bars):
        raise ValueError("Fixture changed under existing ingestion batch")
    for key in ("original", "revision"):
        b = observations[key]
        db.execute(
            """INSERT INTO nifds.market_bars
          (id,instrument_id,source_id,batch_id,bar_start,bar_end,received_at,available_at,
          open_price,high_price,low_price,close_price,volume,revision,is_final,quality,adjustment_version,payload_sha256)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,'VALID',%s,%s)
          ON CONFLICT(instrument_id,source_id,bar_start,revision) DO NOTHING""",
            (
                uuid4(),
                issue.instrument_id,
                SOURCE,
                BATCH,
                b["start"],
                b["end"],
                b["available_at"],
                b["available_at"],
                b["open"],
                b["high"],
                b["low"],
                b["close"],
                b["volume"],
                b["revision"],
                b["adjustment_version"],
                digest(json.dumps(b, sort_keys=True).encode()),
            ),
        )
    # The model and snapshot IDs describe the example only. No bundle can be served.
    p = issue.prediction
    if not p or not issue.decision or issue.decision.action != "WATCH":
        raise ValueError("Expected a valid WATCH fixture")
    db.execute(
        """INSERT INTO nifds.model_versions
        (id,name,deployment_scope,status,reference_kind,horizons_minutes,manifest_uri,
         manifest_sha256,training_cutoff,created_at)
        VALUES (%s,'Synthetic example','demo','CANDIDATE','CANDLE_CLOSE',ARRAY[15],
        'fixture:forecast_example.json',%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
        (p.model_id, digest(raw), issue.reference_at, issue.issued_at),
    )
    db.execute(
        """INSERT INTO nifds.feature_snapshots
        (id,instrument_id,as_of,max_input_available_at,feature_version,payload_uri,payload_sha256,lineage)
        VALUES (%s,%s,%s,%s,'demo','fixture:revisions.json',%s,%s) ON CONFLICT(id) DO NOTHING""",
        (
            p.snapshot_id,
            issue.instrument_id,
            issue.as_of,
            observations["original"]["available_at"],
            digest(bars),
            Jsonb({"batch": BATCH, "revision": 1}),
        ),
    )
    db.execute(
        """INSERT INTO nifds.forecasts
        (id,instrument_id,model_id,snapshot_id,as_of,issued_at,reference_at,target_at,horizon_minutes,
        reference_kind,reference_price,status,p_up,p_flat,p_down,expected_return,q10,q50,q90,neutral_band,
        reason_codes,payload_sha256)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(id) DO NOTHING""",
        (
            issue.id,
            issue.instrument_id,
            p.model_id,
            p.snapshot_id,
            issue.as_of,
            issue.issued_at,
            issue.reference_at,
            issue.target_at,
            issue.horizon_minutes,
            issue.reference_kind,
            issue.reference_price,
            issue.status,
            p.probabilities.up,
            p.probabilities.flat,
            p.probabilities.down,
            p.expected_return,
            p.quantiles.q10,
            p.quantiles.q50,
            p.quantiles.q90,
            p.neutral_band,
            issue.reason_codes,
            digest(raw),
        ),
    )
    db.execute(
        """INSERT INTO nifds.issue_documents VALUES (%s,%s) ON CONFLICT DO NOTHING""",
        (issue.id, Jsonb(json.loads(raw))),
    )
    saved = db.execute(
        "SELECT payload_sha256 FROM nifds.forecasts WHERE id=%s", (issue.id,)
    ).fetchone()
    if saved["payload_sha256"] != digest(raw):
        raise ValueError("Fixture changed under existing forecast ID")
    load_market(db)
    link_example(db, issue)
    from nifds.paper_store import initialize
    from nifds.research.protocol import seed_protocol

    seed_protocol(db)
    initialize(db)

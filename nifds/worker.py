"""Single-flight, fenced PostgreSQL worker. No transaction remains open while fitting."""

import argparse
import logging
import signal
import time
from contextlib import contextmanager
from threading import Event
from uuid import uuid4

from psycopg import Error, OperationalError
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from nifds.config import Settings
from nifds.connectors.market import SOURCE, grant
from nifds.db import connect
from nifds.operations import audit
from nifds.research.protocol import (
    CODE,
    COMPARATOR,
    METRIC,
    SUPPORT,
    canonical,
    dataset,
    experiment,
)


class Interrupted(Exception):
    pass


_pool = None


@contextmanager
def session(cfg):
    with _pool.connection(timeout=3) if _pool else connect(cfg) as db:
        yield db


def retry(fn, *args, **kwargs):
    # Only fenced operations are safe to repeat after a disconnect.
    for delay in (0.25, 1):
        try:
            return fn(*args, **kwargs)
        except OperationalError:
            time.sleep(delay)
    return fn(*args, **kwargs)


def claim(cfg):
    with session(cfg) as db:
        if not db.execute("SELECT pg_try_advisory_xact_lock(942817) ok").fetchone()["ok"]:
            return None
        db.execute("UPDATE nifds.worker_health SET last_seen=clock_timestamp()")
        db.execute("SELECT nifds.expire_requests()")
        for row in db.execute("""UPDATE nifds.research_runs SET
            status=CASE WHEN status='CANCEL_REQUESTED' THEN 'CANCELLED' ELSE 'FAILED' END,
            failure_code=CASE WHEN status='RUNNING' THEN 'LEASE_EXPIRED' END,
            completed_at=now(),version=version+1,lease_owner=NULL,lease_expires_at=NULL
            WHERE status IN ('RUNNING','CANCEL_REQUESTED') AND lease_expires_at<=now()
            RETURNING id""").fetchall():
            audit(db, None, uuid4(), "LEASE_EXPIRED", "run", row["id"], outcome="FAILED")
        if db.execute(
            "SELECT 1 FROM nifds.research_runs WHERE status IN ('RUNNING','CANCEL_REQUESTED')"
        ).fetchone():
            return None
        return db.execute(
            """UPDATE nifds.research_runs SET status='RUNNING',version=version+1,
            heartbeat_at=now(),lease_owner=%s,started_at=now(),lease_expires_at=now()+interval '45 seconds'
            WHERE id=(SELECT id FROM nifds.research_runs WHERE status='QUEUED' ORDER BY created_at,id
            LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *""",
            (str(uuid4()),),
        ).fetchone()


def eligible(db, job):
    return (
        all(grant(db, p) for p in ("TRAIN", "STORE"))
        and db.execute(
            """SELECT 1 FROM nifds.principals WHERE id=%s AND active AND roles && ARRAY['researcher','owner']""",
            (job["requested_by"],),
        ).fetchone()
    )


def registered(db, job):
    record = db.execute(
        """SELECT protocol_sha256,split_sha256,primary_metric,comparator,support_policy
        FROM nifds.trial_registry WHERE run_id=%s AND first_opened_at IS NULL
        AND retired_at IS NULL""",
        (job["id"],),
    ).fetchone()
    return job["code_version"] == CODE and record == dict(
        protocol_sha256=job["config_sha256"],
        split_sha256=canonical(job["config"]["splits"]),
        primary_metric=METRIC,
        comparator=COMPARATOR,
        support_policy=SUPPORT,
    )


def pulse(cfg, job, progress, stopping=None):
    if stopping is not None and stopping.is_set():
        raise Interrupted
    with session(cfg) as db:
        db.execute("UPDATE nifds.worker_health SET last_seen=clock_timestamp()")
        if (
            not eligible(db, job)
            or not db.execute(
                """UPDATE nifds.research_runs SET heartbeat_at=now(),
          lease_expires_at=now()+interval '45 seconds',progress_fraction=%s
          WHERE id=%s AND status='RUNNING' AND lease_owner=%s AND version=%s AND lease_expires_at>now() RETURNING id""",
                (progress, job["id"], job["lease_owner"], job["version"]),
            ).fetchone()
        ):
            raise Interrupted


def finish(cfg, job, result=None, error=None):
    rid = job["id"]
    with session(cfg) as db:
        current = db.execute(
            """SELECT status,version FROM nifds.research_runs WHERE id=%s AND lease_owner=%s
                AND lease_expires_at>clock_timestamp() FOR UPDATE""",
            (rid, job["lease_owner"]),
        ).fetchone()
        if not current:
            return
        uri = digest = None
        if current["status"] == "CANCEL_REQUESTED":
            status, error = "CANCELLED", None
        elif current["version"] != job["version"] or current["status"] != "RUNNING":
            return
        elif not eligible(db, job):
            status, error = "FAILED", "RIGHTS_DENIED"
        elif not registered(db, job):
            status, error = "FAILED", "PROTOCOL_CHANGED"
        elif error or not result:
            status = "FAILED"
        else:
            status = "COMPLETED"
            digest = canonical(result)
            uri = f"db:results/{rid}"
            db.execute(
                "INSERT INTO nifds.results VALUES (%s,%s,%s,%s)",
                (
                    rid,
                    Jsonb(result["manifest"]),
                    Jsonb(result["metrics"]),
                    Jsonb(result["bundles"]),
                ),
            )
            for key in result["bundles"]:
                h = int(key.removeprefix("event").removeprefix("market"))
                mid = uuid4()
                metrics = result["metrics"][key]
                manifest = canonical([str(rid), key, metrics["model_sha256"]])
                db.execute(
                    """INSERT INTO nifds.model_versions (id,name,deployment_scope,status,trained_run_id,reference_kind,
                    horizons_minutes,manifest_uri,manifest_sha256,training_cutoff,created_at)
                    VALUES (%s,%s,%s,'CANDIDATE',%s,'CANDLE_CLOSE',%s,%s,%s,%s,now())""",
                    (
                        mid,
                        "SIM " + key,
                        "research-sim-" + str(h),
                        rid,
                        [h],
                        uri + "#" + key,
                        manifest,
                        job["config"]["splits"]["train"]["end_at"],
                    ),
                )
                db.execute(
                    """INSERT INTO nifds.model_evaluations VALUES
                    (%s,%s,%s,%s,now(),'VALIDATION',%s,%s,%s,%s,'INCONCLUSIVE')""",
                    (
                        uuid4(),
                        mid,
                        rid,
                        job["dataset_id"],
                        Jsonb(metrics),
                        Jsonb(dict(approved=False, synthetic=True, final_test=False)),
                        uri,
                        digest,
                    ),
                )
        # A grant may have expired during serialization. Roll back all unpublished
        # results and mark the failure in a fresh transaction.
        if status == "COMPLETED" and not eligible(db, job):
            raise Interrupted
        db.execute(
            """UPDATE nifds.research_runs SET status=%s,completed_at=clock_timestamp(),version=version+1,
           lease_owner=NULL,lease_expires_at=NULL,failure_code=%s,artifact_uri=%s,artifact_sha256=%s,
           progress_fraction=CASE WHEN %s THEN 1 ELSE progress_fraction END WHERE id=%s""",
            (status, error, uri, digest, status == "COMPLETED", rid),
        )
        audit(
            db,
            None,
            uuid4(),
            "RESEARCH_" + status,
            "run",
            rid,
            details=dict(
                source=SOURCE,
                dataset=str(job["dataset_id"]),
                failure=error,
                publication="BLOCKED" if status != "COMPLETED" else "SIM_ONLY",
            ),
            outcome="FAILED" if status == "FAILED" else "SUCCESS",
        )


def once(cfg, stopping=None):
    job = claim(cfg)
    if not job:
        return False
    try:
        retry(pulse, cfg, job, 0.02, stopping)
        with session(cfg) as db:
            if not registered(db, job):
                raise Interrupted
            inputs = dataset(db)
        result = experiment(job, inputs, lambda f: retry(pulse, cfg, job, f, stopping))
        retry(finish, cfg, job, result)
    except OperationalError:
        raise
    except Interrupted:
        retry(finish, cfg, job, error="INTERRUPTED")
    except Error as exc:
        logging.error("Study %s database error (%s)", job["id"], getattr(exc, "sqlstate", type(exc).__name__))
        retry(finish, cfg, job, error="DB_ERROR")
    except Exception as exc:
        logging.error("Study %s failed (%s)", job["id"], type(exc).__name__)
        retry(finish, cfg, job, error="EXPERIMENT_FAILED")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    stopping = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())
    with ConnectionPool(
        settings.database_url.get_secret_value(),
        min_size=1,
        max_size=2,
        kwargs={
            "connect_timeout": 3,
            "row_factory": dict_row,
            "options": "-c timezone=UTC -c statement_timeout=10000",
        },
    ) as _pool:
        while not stopping.is_set():
            try:
                if not once(settings, stopping) and not args.once:
                    stopping.wait(1)
            except Error:
                if args.once:
                    raise
                logging.warning("Worker waiting for database")
                stopping.wait(3)
            if args.once:
                break

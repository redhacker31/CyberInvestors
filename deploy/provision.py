"""Provision a restricted API role on the dedicated local development cluster."""

import os

from psycopg import sql

from nifds.config import Settings
from nifds.db import connect


def provision(db, password):
    if len(password) < 20:
        raise ValueError("Generate a strong local API password")
    db.execute("SELECT pg_advisory_xact_lock(942815)")
    if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='nifds_api'").fetchone():
        db.execute("CREATE ROLE nifds_api LOGIN")
    db.execute(
        sql.SQL("ALTER ROLE nifds_api PASSWORD {}").format(
            sql.Literal(
                db.pgconn.encrypt_password(
                    password.encode(), b"nifds_api", b"scram-sha-256"
                ).decode()
            )
        )
    )
    db.execute("""GRANT USAGE ON SCHEMA nifds TO nifds_api;
        GRANT SELECT ON public.nifds_migrations,nifds.instruments,nifds.instrument_aliases,
            nifds.forecasts,nifds.issue_documents,nifds.market_bars,nifds.watchlists,
            nifds.watchlist_items,nifds.universe_history,
            nifds.event_clusters,nifds.event_links,
            nifds.forecast_evidence,
            nifds.audit_events TO nifds_api;
        GRANT SELECT (id,kind,enabled) ON nifds.sources TO nifds_api;
        GRANT SELECT (id,source_id,purpose,valid_from,expires_at,revoked_at)
            ON nifds.source_grants TO nifds_api;
        GRANT SELECT (id,source_id) ON nifds.news_items TO nifds_api;
        GRANT SELECT (id,news_item_id,revision,published_at,received_at,processed_at,
            available_at,headline,availability_basis,quality,extraction)
            ON nifds.news_versions TO nifds_api;
        GRANT SELECT (id,name,deployment_scope,status,version,reference_kind,horizons_minutes,
            manifest_sha256,training_cutoff,created_at) ON nifds.model_versions TO nifds_api;
        GRANT SELECT (id,model_id,evaluated_at,outcome) ON nifds.model_evaluations TO nifds_api;
        GRANT SELECT (id,roles,active) ON nifds.principals TO nifds_api;
        GRANT SELECT (principal_id,token_hash,revoked_at,expires_at) ON nifds.api_tokens TO nifds_api;
        GRANT UPDATE (version,updated_at) ON nifds.watchlists TO nifds_api;
        GRANT INSERT,DELETE ON nifds.watchlist_items TO nifds_api;
        GRANT INSERT ON nifds.audit_events,nifds.export_records TO nifds_api;""")

    db.execute("""GRANT SELECT ON nifds.worker_health,nifds.stream_versions,nifds.replay,nifds.paper_accounts,nifds.paper_cash,
       nifds.paper_positions,nifds.paper_ledger,nifds.paper_orders,nifds.paper_fills,
       nifds.research_runs,nifds.results,nifds.idempotency_records TO nifds_api;
       GRANT INSERT ON nifds.context_snapshots,nifds.paper_accounts,nifds.paper_orders,nifds.paper_ledger,nifds.paper_fills,
       nifds.forecasts,nifds.issue_documents,nifds.forecast_evidence,nifds.feature_snapshots,
       nifds.decisions,nifds.risk_checks,nifds.model_versions,nifds.research_runs,
       nifds.trial_registry,nifds.idempotency_records,nifds.replay TO nifds_api;
       GRANT UPDATE (state,account_id) ON nifds.replay TO nifds_api;
       GRANT UPDATE (version,control_state,updated_at) ON nifds.paper_accounts TO nifds_api;
       GRANT UPDATE (version,status) ON nifds.paper_orders TO nifds_api;
       GRANT UPDATE (status,version,completed_at) ON nifds.research_runs TO nifds_api;
       GRANT UPDATE (request_sha256,status,response_status,response_body,created_at,expires_at) ON nifds.idempotency_records TO nifds_api;
       GRANT SELECT(id,instrument_id,payload_sha256,as_of,lineage) ON nifds.feature_snapshots TO nifds_api;
       GRANT SELECT (trained_run_id) ON nifds.model_versions TO nifds_api;
       GRANT EXECUTE ON FUNCTION nifds.lock_candidate(uuid),nifds.lock_instruments(uuid[]) TO nifds_api;
       GRANT EXECUTE ON FUNCTION nifds.review(uuid,bigint,uuid,uuid,uuid) TO nifds_api""")


def worker_role(db, password):
    if len(password) < 20:
        raise ValueError("Generate a strong worker password")
    db.execute("SELECT pg_advisory_xact_lock(942816)")
    if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='nifds_worker'").fetchone():
        db.execute("CREATE ROLE nifds_worker LOGIN")
    db.execute(
        sql.SQL("ALTER ROLE nifds_worker PASSWORD {}").format(
            sql.Literal(
                db.pgconn.encrypt_password(
                    password.encode(), b"nifds_worker", b"scram-sha-256"
                ).decode()
            )
        )
    )
    db.execute("""GRANT USAGE ON SCHEMA nifds TO nifds_worker;
       GRANT EXECUTE ON FUNCTION nifds.expire_requests() TO nifds_worker;
       GRANT SELECT(last_seen),UPDATE(last_seen) ON nifds.worker_health TO nifds_worker;
       GRANT SELECT ON nifds.trial_registry,nifds.research_runs,nifds.datasets,nifds.synthetic_sources TO nifds_worker;
       GRANT SELECT(id,active,roles) ON nifds.principals TO nifds_worker;
       GRANT SELECT(id,kind,enabled) ON nifds.sources TO nifds_worker;
       GRANT SELECT(id,source_id,purpose,valid_from,expires_at,revoked_at) ON nifds.source_grants TO nifds_worker;
       GRANT UPDATE(status,version,started_at,heartbeat_at,lease_owner,lease_expires_at,completed_at,
        progress_fraction,failure_code,artifact_uri,artifact_sha256) ON nifds.research_runs TO nifds_worker;
       GRANT INSERT ON nifds.model_versions,nifds.model_evaluations,nifds.results,nifds.audit_events TO nifds_worker""")


if __name__ == "__main__":
    with connect(Settings()) as db:
        provision(db, os.environ["API_PASSWORD"])
        worker_role(db, os.environ["WORKER_PASSWORD"])

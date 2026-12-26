from functools import lru_cache
from hashlib import sha256

import psycopg
from psycopg.rows import dict_row

from nifds.config import ROOT, Settings


def connect(settings: Settings):
    return psycopg.connect(
        settings.database_url.get_secret_value(),
        connect_timeout=3,
        row_factory=dict_row,
        options="-c timezone=UTC -c statement_timeout=10000",
    )


def migrations():
    return _migrations(
        tuple(
            (p, p.stat().st_mtime_ns, p.stat().st_size)
            for p in sorted((ROOT / "migrations").glob("*.sql"))
        )
    )


@lru_cache(maxsize=2)
def _migrations(files):
    return {
        p.name: (
            p.read_text(encoding="utf-8"),
            sha256(p.read_text(encoding="utf8").encode()).hexdigest(),
        )
        for p, _, _ in files
    }


def migrate(db):
    # One transaction including the version ledger. Serialize concurrent bootstraps.
    db.execute("SELECT pg_advisory_xact_lock(942813)")
    db.execute("""CREATE TABLE IF NOT EXISTS public.nifds_migrations (
                 name text PRIMARY KEY, digest text NOT NULL,
                 applied_at timestamptz NOT NULL DEFAULT now())""")
    seen = {
        r["name"]: r["digest"]
        for r in db.execute("SELECT * FROM public.nifds_migrations ORDER BY name")
    }
    files = migrations()
    if list(seen) != list(files)[: len(seen)]:
        raise RuntimeError("Unexpected migration history")
    for name, (sql, digest) in files.items():
        if name in seen:
            if seen[name] != digest:
                raise RuntimeError(f"Migration drift: {name}")
            continue
        db.execute(sql)
        db.execute(
            "INSERT INTO public.nifds_migrations(name,digest) VALUES (%s,%s)", (name, digest)
        )


def ready(db, settings):
    applied = {r["name"]: r["digest"] for r in db.execute("SELECT * FROM public.nifds_migrations")}
    return (
        applied == {name: d for name, (_, d) in migrations().items()}
        and all(
            (settings.artifact_dir / name).stat().st_size
            for name in ("forecast_example.json", "revisions.json")
        )
        and db.execute("SELECT to_regclass('nifds.issue_documents') AS tbl").fetchone()["tbl"]
        is not None
        and db.execute("SELECT EXISTS(SELECT 1 FROM nifds.replay WHERE singleton) ok").fetchone()[
            "ok"
        ]
    )

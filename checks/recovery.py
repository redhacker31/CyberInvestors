"""Validate a restored copy against its source. Both must be dedicated offline databases."""

import os
from hashlib import sha256

from psycopg import sql

from nifds.config import Settings
from nifds.db import connect, ready
from nifds.paper_store import consistent
from nifds.research.protocol import canonical, dataset
from nifds.research.replay import fingerprint


def snapshot(cfg):
    with connect(cfg) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        if not ready(db, cfg):
            raise RuntimeError("Incompatible migrations or fixtures")
        aid, s = read_without_lock(db)
        if not consistent(db, aid, s):
            raise RuntimeError("Ledger mismatch")
        dataset(db)
        tables = [
            r["tablename"]
            for r in db.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='nifds' ORDER BY tablename"
            )
        ]
        if db.execute("""WITH chain AS (SELECT c.*,lag(chain_sha256,1,repeat('0',64)) OVER(ORDER BY ordinal) previous FROM nifds.audit_chain c)
        SELECT 1 FROM nifds.audit_events e FULL JOIN chain c ON c.event_id=e.id
        WHERE e.id IS NULL OR c.event_id IS NULL OR prev_sha256<>previous OR
        chain_sha256<>encode(sha256(convert_to(prev_sha256||to_jsonb(e)::text,'UTF8')),'hex') LIMIT 1""").fetchone():
            raise RuntimeError("Audit chain mismatch")
        result = {
            "state": fingerprint(s),
            "control": s["status"],
            "orders": len(s["fills"]),
            "account": str(aid),
        }
        for name in tables:
            digest = sha256()
            with db.cursor(name="table_check") as cursor:
                cursor.execute(
                    sql.SQL("SELECT to_jsonb(t)::text AS doc FROM nifds.{} t ORDER BY 1").format(
                        sql.Identifier(name)
                    )
                )
                for row in cursor:
                    digest.update(row["doc"].encode() + b"\n")
            result[name] = digest.hexdigest()
        for r in db.execute("""SELECT run_id,artifact_sha256,metrics,bundles,manifest FROM nifds.results x
            JOIN nifds.research_runs r ON r.id=x.run_id"""):
            digest = r.pop("artifact_sha256")
            run = r.pop("run_id")
            if digest not in (canonical(r), fingerprint(r)):
                raise RuntimeError("Corrupted research bundle")
            result[str(run)] = digest
        return result


def read_without_lock(db):
    row = db.execute("SELECT account_id,state FROM nifds.replay").fetchone()
    return row["account_id"], row["state"]


if __name__ == "__main__":
    original, restored = Settings(), Settings(database_url=os.environ["RESTORE_URL"])
    if original.database_url == restored.database_url:
        raise ValueError("Separate databases required")
    reference = snapshot(original)
    if reference != snapshot(restored):
        raise RuntimeError("Source and restored state differ")
    print(
        "Verified database restore",
        reference["control"],
        "fills",
        reference["orders"],
        "digest",
        fingerprint(reference),
    )

from nifds.config import Settings
from nifds.db import connect

if __name__ == "__main__":
    with connect(Settings()) as db:
        if not db.execute(
            "SELECT last_seen>now()-interval '60 seconds' ok FROM nifds.worker_health"
        ).fetchone()["ok"]:
            raise SystemExit(1)

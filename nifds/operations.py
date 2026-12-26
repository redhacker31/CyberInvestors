from uuid import uuid4

from psycopg.types.json import Jsonb

from nifds.research.protocol import canonical


def audit(db, actor, rid, action, kind, resource, details=None, outcome="SUCCESS"):
    record = details or {}
    db.execute(
        """INSERT INTO nifds.audit_events VALUES
        (%s,%s,%s,%s,%s,%s,clock_timestamp(),%s,%s,%s)""",
        (
            uuid4(),
            actor,
            rid,
            action,
            kind,
            resource,
            outcome,
            Jsonb(record),
            canonical([str(actor), str(rid), action, kind, str(resource), outcome, record]),
        ),
    )

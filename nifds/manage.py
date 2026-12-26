import argparse
import secrets
from hashlib import sha256
from uuid import uuid4

from nifds.config import Settings
from nifds.connectors.fixture import seed
from nifds.connectors.market import identity
from nifds.db import connect, migrate
from nifds.operations import audit


def issue_token(db, role, *, laptop=False):
    if role not in {"viewer", "researcher", "owner", "operator"}:
        raise ValueError("Unknown role")
    if laptop and role != "owner":
        raise ValueError("The local launcher profile is reserved for the owner")
    principal = identity("local-launcher-owner") if laptop else uuid4()
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO nifds.principals(id,display_name,roles) VALUES (%s,%s,%s) ON CONFLICT(id) DO NOTHING",
        (principal, f"Offline {role}", [role]),
    )
    if laptop:
        row = db.execute(
            "SELECT active,roles FROM nifds.principals WHERE id=%s FOR UPDATE", (principal,)
        ).fetchone()
        if not row["active"] or row["roles"] != ["owner"]:
            raise ValueError("Launcher profile unavailable")
        db.execute(
            "UPDATE nifds.api_tokens SET revoked_at=now() WHERE principal_id=%s AND revoked_at IS NULL",
            (principal,),
        )
    db.execute(
        "INSERT INTO nifds.watchlists(id,principal_id) VALUES(%s,%s) ON CONFLICT(principal_id,name) DO NOTHING",
        (uuid4(), principal),
    )
    db.execute(
        """INSERT INTO nifds.api_tokens(id,principal_id,token_prefix,token_hash,expires_at)
                  VALUES (%s,%s,%s,%s,now()+interval '24 hours')""",
        (uuid4(), principal, token[:8], sha256(token.encode()).hexdigest()),
    )
    return token


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["migrate", "seed", "token", "revoke"])
    parser.add_argument(
        "--role", choices=["owner", "operator", "researcher", "viewer"], default="viewer"
    )
    parser.add_argument(
        "--launcher",
        action="store_true",
        help="Rotate the local owner token and keep its watchlist and history",
    )
    args = parser.parse_args()
    settings = Settings()
    with connect(settings) as db:
        match args.command:
            case "migrate":
                migrate(db)
            case "seed":
                seed(db, settings)
            case "token":
                token = issue_token(db, args.role, laptop=args.launcher)
            case "revoke":
                from getpass import getpass

                value = getpass("Token to revoke: ")
                row = db.execute(
                    "UPDATE nifds.api_tokens SET revoked_at=now() WHERE token_hash=%s AND revoked_at IS NULL RETURNING principal_id",
                    (sha256(value.encode()).hexdigest(),),
                ).fetchone()
                if not row:
                    raise SystemExit("No matching active token.")
                audit(db, None, uuid4(), "TOKEN_REVOKED", "principal", row["principal_id"])
    if args.command == "token":
        print(token)


if __name__ == "__main__":
    main()

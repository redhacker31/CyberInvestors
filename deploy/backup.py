"""Encrypted snapshots of small, offline PostgreSQL installations. Restore into a new DB only."""

import argparse
import base64
import os
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from psycopg.conninfo import conninfo_to_dict

from deploy.secure_file import publish
from nifds.config import ROOT, Settings
from nifds.db import connect, ready


def pg_env(cfg):
    options = conninfo_to_dict(cfg.database_url.get_secret_value())
    accepted = {"host", "port", "user", "password", "dbname", "sslmode", "sslrootcert"}
    if set(options) - accepted or not options.get("dbname"):
        raise ValueError("Use a named local database with standard connection options")
    return {
        **{k: v for k, v in os.environ.items() if not k.upper().startswith("PG")},
        **{("PGDATABASE" if k == "dbname" else "PG" + k.upper()): v for k, v in options.items()},
    }


def create(path, payload):
    with publish(path) as f:
        f.write(payload)


HEADER = b"CYBERINVESTORS-PG-V2\n"
BLOCK = 1024 * 1024


def authenticated_dump(archive, key, target):
    with archive.open("rb") as f:
        if f.read(len(HEADER)) != HEADER:
            if archive.stat().st_size > 256 * BLOCK:
                raise InvalidToken
            target.write(Fernet(key).decrypt(archive.read_bytes()))
            return
        nonce = f.read(12)
        remaining = archive.stat().st_size - len(HEADER) - 12 - 16
        if remaining <= 0:
            raise InvalidToken
        crypt = Cipher(algorithms.AES(base64.urlsafe_b64decode(key)), modes.GCM(nonce)).decryptor()
        crypt.authenticate_additional_data(HEADER)
        while remaining:
            raw = f.read(min(BLOCK, remaining))
            if not raw:
                raise InvalidToken
            target.write(crypt.update(raw))
            remaining -= len(raw)
        try:
            target.write(crypt.finalize_with_tag(f.read(16)))
        except (InvalidTag, ValueError) as e:
            raise InvalidToken from e


def save(cfg, archive, key):
    with connect(cfg) as db:
        if not ready(db, cfg):
            raise RuntimeError("Check database migrations first")
    with publish(archive) as out:
        nonce = os.urandom(12)
        crypt = Cipher(
            algorithms.AES(base64.urlsafe_b64decode(key.read_bytes())), modes.GCM(nonce)
        ).encryptor()
        crypt.authenticate_additional_data(HEADER)
        out.write(HEADER + nonce)
        with subprocess.Popen(
            ["pg_dump", "--format=custom", "--no-owner", "--no-acl"],  # noqa: S607
            stdout=subprocess.PIPE,
            env=pg_env(cfg),
        ) as process:
            while raw := process.stdout.read(BLOCK):
                out.write(crypt.update(raw))
            if process.wait():
                raise RuntimeError("pg_dump failed")
        out.write(crypt.finalize())
        out.write(crypt.tag)


def restore(cfg, archive, key):
    env = pg_env(cfg)
    if not env["PGDATABASE"].endswith("_restore"):
        raise ValueError("Restore requires a new, empty database ending in _restore")
    with connect(cfg) as db:
        if db.execute("""SELECT 1 FROM pg_namespace WHERE nspname NOT LIKE 'pg_%'
        AND nspname NOT IN ('information_schema','public')
        UNION ALL SELECT 1 FROM pg_class WHERE relnamespace='public'::regnamespace""").fetchone():
            raise ValueError("Restore target is not empty")
    # Never send unverified plaintext to PostgreSQL.
    with tempfile.TemporaryFile() as dump:
        authenticated_dump(archive, key.read_bytes(), dump)
        dump.seek(0)
        subprocess.run(  # noqa: S603
            [  # noqa: S607
                "pg_restore",
                "--no-owner",
                "--no-acl",
                "--exit-on-error",
                "--single-transaction",
                "-d",
                env["PGDATABASE"],
            ],
            stdin=dump,
            env=env,
            check=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["keygen", "save", "nightly", "restore"])
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--folder", type=Path)
    args = parser.parse_args()
    if args.key.resolve().is_relative_to(ROOT):
        parser.error("Keep keys outside the project.")
    if args.action == "nightly":
        if not args.folder or args.archive:
            parser.error("Nightly backups require --folder and no --archive")
        args.folder.mkdir(exist_ok=True, parents=True, mode=0o700)
        args.archive = args.folder / (
            "shared-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + ".enc"
        )
    if args.action == "keygen":
        create(args.key, Fernet.generate_key())
    elif not args.archive or args.archive.resolve().parent == args.key.resolve().parent:
        parser.error("Supply an archive path in a different folder from the key.")
    elif args.action in ("save", "nightly"):
        save(Settings(), args.archive, args.key)
        print("Encrypted archive", args.archive.name)
    else:
        restore(Settings(database_url=os.environ["RESTORE_URL"]), args.archive, args.key)
    print("Completed", args.action)


if __name__ == "__main__":
    main()

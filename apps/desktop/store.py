"""Atomic offline checkpoints. No provider credentials or brokerage connection."""

import json
import sqlite3
import zlib
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from threading import Lock

from nifds.domain.paper import command, date_times, initial, reconcile


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def projection(data):
    # Only inputs consumed by the paper policy. Exclude labels, diagnostics and display data.
    return dict(
        candles=data["candles"],
        sectors=data["sectors"],
        runs=list(data["runs"]),
        frames={
            t: {
                n: {k: dict(gross=x["gross"], rv=x["rv"]) for k, x in scores.items()}
                for n, scores in frame.items()
            }
            for t, frame in data["frames"].items()
        },
    )


def freeze(db, data):
    raw = encoded(projection(data))
    db.execute(
        "CREATE TABLE IF NOT EXISTS study_snapshot(version INTEGER PRIMARY KEY,digest TEXT,body BLOB)"
    )
    db.execute(
        "INSERT OR IGNORE INTO study_snapshot VALUES(1,?,?)",
        (sha256(raw).hexdigest(), zlib.compress(raw)),
    )


def pinned(db, default):
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='study_snapshot'"
    ).fetchone():
        row = db.execute("SELECT version,digest,body FROM study_snapshot").fetchone()
        if not row or row[0] != 1:
            raise ValueError("Missing paper study snapshot")
        reader = zlib.decompressobj()
        raw = reader.decompress(row[2], 32 * 1024**2)
        if not reader.eof or reader.unused_data or sha256(raw).hexdigest() != row[1]:
            raise ValueError("Invalid paper study digest")
        return json.loads(raw)
    return default


def checkpoint(action, state):
    if (
        state["version"] <= 4
        or state["version"] % 32 == 0
        or action in {"RESET", "CONFIG", "RESTART"}
    ):
        return state
    return dict(
        format="action-v1",
        key=state["key"],
        cost=state["cost"],
        sha256=sha256(encoded(state)).hexdigest(),
    )


class Store:
    def __init__(self, path, data):
        self.path = Path(path)
        self._prep_lock = Lock()
        self.prepared = False
        if not self.path.exists():
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA journal_mode=WAL")
        self.data = data
        with self.transaction() as db:
            fresh = not db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone()
            db.execute(
                "CREATE TABLE IF NOT EXISTS account(id INTEGER PRIMARY KEY,payload TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS audit(version INTEGER PRIMARY KEY,action TEXT,payload TEXT)"
            )
            if fresh:
                db.execute("INSERT INTO account VALUES(1,?)", (json.dumps(initial()),))
            if fresh:
                freeze(db, data)
                self.prepared = True
            state = verify_history(db, data)
            self.data = pinned(db, data)
            if not fresh and state["status"] == "RUNNING":
                freeze(db, data)
            if state["status"] == "RUNNING":
                self.save(db, "RESTART", command(state, self.data, "PAUSE", state))

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def read(db):
        row = db.execute("SELECT payload FROM account WHERE id=1").fetchone()
        if row is None:
            raise ValueError("Missing paper account")
        state = json.loads(row[0])
        if not reconcile(state):
            raise ValueError("Invalid ledger")
        return state

    @staticmethod
    def save(db, action, state):
        payload = json.dumps(state, allow_nan=False)
        db.execute(
            "INSERT INTO audit VALUES(?,?,?)",
            (state["version"], action, encoded(checkpoint(action, state)).decode()),
        )
        db.execute("UPDATE account SET payload=? WHERE id=1", (payload,))

    @contextmanager
    def reader(self):
        with closing(
            sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        ) as db:
            db.execute("BEGIN")
            yield db

    def get(self):
        with self.reader() as db:
            return self.read(db)

    def verify(self):
        with self.reader() as db:
            state = verify_history(db, self.data)
            return dict(
                version=state["version"],
                actions=state["version"] - 1,
                fills=len(state["fills"]),
                status=state["status"],
                verified=True,
            )

    def act(self, request):
        with self._prep_lock:
            if not self.prepared:
                with closing(sqlite3.connect(self.path, timeout=5)) as setup, setup:
                    setup.execute("PRAGMA journal_mode=WAL")
                    if not setup.execute(
                        "SELECT 1 FROM sqlite_master WHERE name='study_snapshot'"
                    ).fetchone():
                        freeze(setup, self.data)
                self.prepared = True
        with self.transaction() as db:
            action = request.get("action")
            state = command(self.read(db), self.data, action, request)
            self.save(db, action, state)
            return state


def verify_history(db, data=None):
    """Replay every action from the known opening balance, including restarts and resets."""
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("Damaged account database")
    if db.execute("SELECT count(*) FROM account").fetchone()[0] != 1:
        raise ValueError("Expected exactly one paper account")
    stored = Store.read(db)
    if type(stored.get("version")) is not int or stored["version"] < 1:
        raise ValueError("Invalid journal version")
    if db.execute("SELECT count(*) FROM audit").fetchone()[0] != stored["version"] - 1:
        raise ValueError("Incomplete paper journal")
    expected = initial()

    def normalized(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

    data = pinned(db, data)
    if data is None and stored["version"] > 1:
        from nifds.research.study import study

        data = study()
    times = date_times(data) if data is not None else None
    for version, action, payload in db.execute(
        "SELECT version,action,payload FROM audit ORDER BY version"
    ):
        try:
            if version != expected["version"] + 1:
                raise ValueError("Missing version")
            saved = json.loads(payload)
            request = dict(
                version=version - 1,
                key=saved["key"],
                cost=saved["cost"],
                confirm=action in ("RESET", "LIQUIDATE"),
            )
            expected = command(
                expected, data, "PAUSE" if action == "RESTART" else action, request, times=times
            )
            reference = (
                checkpoint(action, expected) if saved.get("format") == "action-v1" else expected
            )
            if normalized(reference) != normalized(saved):
                raise ValueError("Changed checkpoint")
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            raise ValueError(f"Paper journal mismatch at version {version}") from exc
    if normalized(expected) != normalized(stored):
        raise ValueError("Account differs from its paper journal")
    return stored


class AlreadyOpen(RuntimeError):
    """Another local server holds the lifetime lock for this account."""


@contextmanager
def exclusive_session(path):
    # Keep the lock separate from account transactions. SQLite releases the OS
    # lock even on an unclean exit. The empty file is safe to leave in place.
    with closing(sqlite3.connect(str(path) + ".lock", timeout=0)) as guard:
        try:
            guard.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY:
                raise
            raise AlreadyOpen(
                "This paper account is already open. Use the URL in the first console or stop it with Ctrl+C before restarting."
            ) from error
        yield

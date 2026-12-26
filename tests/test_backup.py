import sqlite3
from contextlib import closing

import pytest
from cryptography.fernet import Fernet, InvalidToken

from apps.desktop.store import AlreadyOpen, Store, exclusive_session
from deploy import paper_backup as tool


def test_isolated_paper_recovery(tmp_path, monkeypatch):
    # Exercise the wrapper with a disposable encryption adapter on non-Windows hosts.
    key = Fernet(Fernet.generate_key())
    monkeypatch.setattr(
        tool, "protect", lambda b, decrypt=False: key.decrypt(b) if decrypt else key.encrypt(b)
    )
    path = tmp_path / "account 1.sqlite3"
    from nifds.research.study import study

    app = Store(path, study())
    initial = app.get()
    with exclusive_session(path), pytest.raises(AlreadyOpen):
        tool.backup(path, "desktop", tmp_path)
    app.act(dict(action="KILL", version=initial["version"]))
    original = path.read_bytes()
    archive = tool.backup(path, "desktop", tmp_path)
    assert b"SQLite format" not in archive.read_bytes()
    copy, info, status = tool.recover(archive, tmp_path)
    assert status == "KILLED" and info["version"] == 2 and copy != path
    with closing(tool.read_only(copy)) as db:
        assert tool.inspect(db) == app.get()
    assert tool.recover(archive, tmp_path)[0] != copy
    archive.write_bytes(archive.read_bytes()[:50])
    with pytest.raises(InvalidToken):
        tool.recover(archive, tmp_path)
    assert path.read_bytes() == original
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM audit")
    with pytest.raises(ValueError, match="journal"):
        tool.backup(path, "desktop", tmp_path)

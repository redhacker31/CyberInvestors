"""Windows current-user encrypted snapshots. The only recovery target is a new review copy."""

import argparse
import ctypes
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from apps.desktop.store import exclusive_session, verify_history
from deploy.secure_file import restrict

ROOT = Path(__file__).resolve().parents[1]
HEADER = b"CYBERINVESTORS PAPER 2.2\n"


def protect(data, *, decrypt=False):
    """Use the Windows profile's Data Protection API. No account password is requested."""
    if os.name != "nt":
        raise OSError("Run in Windows under the same user profile")

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    buf = ctypes.create_string_buffer(data)
    src = Blob(len(data), ctypes.addressof(buf))
    dst = Blob()
    api = ctypes.WinDLL("crypt32", use_last_error=True)
    call = api.CryptUnprotectData if decrypt else api.CryptProtectData
    call.argtypes = [
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(Blob),
    ]
    call.restype = ctypes.c_int
    if not call(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = ctypes.c_void_p
        free(dst.data)


def inspect(db):
    return verify_history(db)


def read_only(source):
    return sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)


def unpack(encrypted):
    raw = protect(encrypted, decrypt=True)
    if not raw.startswith(HEADER):
        raise ValueError("Not a paper snapshot")
    meta, sep, body = raw[len(HEADER) :].partition(b"\n")
    info = json.loads(meta)
    if (
        not sep
        or info["sha256"] != sha256(body).hexdigest()
        or info["account"] not in ("desktop", "private")
    ):
        raise ValueError("Invalid paper snapshot")
    return info, body


def backup(source, kind, destination):
    if kind not in ("desktop", "private") or not source.is_file():
        raise ValueError("Missing paper account")
    destination.mkdir(exist_ok=True, parents=True)
    with exclusive_session(source), tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "copy.sqlite3"
        with closing(read_only(source)) as src, closing(sqlite3.connect(path)) as copy:
            src.backup(copy)
            state = inspect(copy)
        now = datetime.now(UTC)
        if path.stat().st_size > 128 * 1024**2:
            raise ValueError("Paper backup exceeds 128 MiB")
        raw = path.read_bytes()
        info = dict(
            account=kind,
            at=now.isoformat(),
            version=state["version"],
            sha256=sha256(raw).hexdigest(),
        )
        sealed = protect(HEADER + json.dumps(info).encode() + b"\n" + raw)
        if len(sealed) > 128 * 1024**2:
            raise ValueError("Paper backup exceeds 128 MiB")
        if unpack(sealed) != (info, raw):
            raise ValueError("Backup verification failed")
        target = destination / (kind + "-" + now.strftime("%Y%m%dT%H%M%S%fZ") + ".cipaper")
        with target.open("xb") as out:
            out.write(sealed)
        try:
            restrict(target)
        except (OSError, ValueError):
            pass
        if target.read_bytes() != sealed:
            raise ValueError("Backup write failed")
        return target


def recover(archive, destination):
    with archive.open("rb") as stream:
        sealed = stream.read(128 * 1024**2 + 1)
    if len(sealed) > 128 * 1024**2:
        raise ValueError("Paper backup exceeds 128 MiB")
    info, raw = unpack(sealed)
    destination.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix=info["account"] + "-review-", dir=destination))
    path = folder / ("account.sqlite3" if info["account"] == "desktop" else "simulator.sqlite3")
    try:
        with path.open("xb") as f:
            f.write(raw)
        try:
            restrict(path)
        except (OSError, ValueError):
            pass
        with closing(read_only(path)) as db:
            state = inspect(db)
        if state["version"] != info["version"]:
            raise ValueError("Version mismatch")
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return path, info, state["status"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Requires Windows")
    home = Path(os.environ["LOCALAPPDATA"]) / "CyberInvestors"
    if args.review:
        path, info, status = recover(args.review, home / "recovery")
        print("Recovered separate review copy", path)
        print("Snapshot UTC", info["at"], "State", status, "Version", info["version"])
        print("This copy is unencrypted. No current account has been replaced.")
        return
    profile_desktop = home / "desktop/account.sqlite3"
    legacy_desktop = ROOT / "artifacts/desktop/account.sqlite3"
    files = {
        "desktop": profile_desktop if profile_desktop.is_file() else legacy_desktop,
        "private": home / "private/simulator.sqlite3",
    }
    if not any(p.is_file() for p in files.values()):
        print("No paper account found. Start a simulator in this copy first.")
    for kind, path in files.items():
        if path.is_file():
            print("Saved and verified", backup(path, kind, home / "backups"))


if __name__ == "__main__":
    main()

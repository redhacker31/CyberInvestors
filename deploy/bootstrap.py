"""Generate local credentials and optionally resolve immutable image references once."""

import argparse
import os
import re
import secrets
import subprocess
from pathlib import Path

if __package__:
    from deploy.secure_file import restrict
else:
    from secure_file import restrict

IMAGES = {
    "PYTHON_IMAGE": "python:3.13-slim",
    "POSTGRES_IMAGE": "postgres:16-alpine",
    "UV_IMAGE": "ghcr.io/astral-sh/uv:0.13.15",
}


def setup(path, pin=False):
    flags = os.O_WRONLY | getattr(os, "O_BINARY", 0)
    names = {"POSTGRES_PASSWORD", "API_PASSWORD", "WORKER_PASSWORD"}
    if path.is_symlink():
        raise ValueError("Unexpected .env link")
    if not path.exists():
        os.close(os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600))
        missing = sorted(names)
        entries = {}
    else:
        missing = []
    restrict(path)
    if not missing:
        entries = {}
        for line in path.read_text(encoding="utf8").splitlines():
            name, sep, value = line.partition("=")
            name = name.strip()
            if name not in names | set(IMAGES):
                continue
            if not sep or not value.strip().strip("'\"").strip() or name in entries:
                raise ValueError("Check blank or duplicate entries in .env")
            entries[name] = value.strip()
        if not names - {"WORKER_PASSWORD"} <= entries.keys():
            raise ValueError("Missing database settings in .env")
        missing = sorted(names - entries.keys())
    rows = [f"{name}={secrets.token_hex(24)}" for name in missing]
    if rows:
        with os.fdopen(os.open(path, flags | os.O_APPEND), "ab") as out:
            out.write(("\n" + "\n".join(rows) + "\n").encode())
            out.flush()
            os.fsync(out.fileno())
    if pin:
        pins = []
        for name, ref in IMAGES.items():
            if name in entries:
                if not re.fullmatch(re.escape(ref) + r"@sha256:[0-9a-f]{64}", entries[name]):
                    raise ValueError(f"Check pinned {name} in .env")
                continue
            report = subprocess.check_output(  # noqa: S603
                ["docker", "buildx", "imagetools", "inspect", ref],  # noqa: S607
                text=True,
                timeout=90,
            )
            match = re.search(r"(?m)^Digest:\s+(sha256:[0-9a-f]{64})\s*$", report)
            if not match:
                raise ValueError("Unable to verify the container digest")
            pins.append(f"{name}={ref}@{match[1]}")
        if pins:
            with path.open("a", encoding="utf8") as f:
                f.write("\n" + "\n".join(pins) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pin", action="store_true")
    setup(Path(__file__).resolve().parents[1] / ".env", parser.parse_args().pin)
    print("Local configuration ready.")

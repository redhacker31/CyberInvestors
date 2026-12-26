"""Release committed files and a generated sample report. Omit runtime state."""

import argparse
import io
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from nifds.research.demo import build

ROOT = Path(__file__).resolve().parents[1]


def package(destination):
    repo = subprocess.check_output(["git", "archive", "--format=zip", "HEAD"], cwd=ROOT)  # noqa: S607
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()  # noqa: S607
    with tempfile.TemporaryDirectory() as tmp:
        report = build(Path(tmp))
        with (
            ZipFile(io.BytesIO(repo)) as git,
            ZipFile(destination, "x", compression=ZIP_DEFLATED) as out,
        ):
            for file in git.namelist():
                if file.endswith("/"):
                    continue
                if any(
                    part in {"artifacts", ".env", ".venv", ".git", "node_modules", "data"}
                    for part in Path(file).parts
                ):
                    raise ValueError("Unexpected runtime file in repository")
                if file.lower().endswith(
                    (
                        ".pem",
                        ".key",
                        ".p12",
                        ".pfx",
                        ".db",
                        ".sqlite3",
                        ".sqlite3-shm",
                        ".sqlite3-journal",
                        ".sqlite3-wal",
                        ".cipaper",
                        ".bak",
                        ".log",
                        ".enc",
                        ".zip",
                        ".part",
                    )
                ) or (Path(file).name.startswith(".env") and Path(file).name != ".env.example"):
                    raise ValueError("Private or generated file in source list")
                data = git.read(file)
                if file.endswith(".cmd"):
                    data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                entry = ZipInfo("CyberInvestors/" + file)
                entry.create_system = 3
                entry.external_attr = (0o100755 if file.endswith(".sh") else 0o100644) << 16
                out.writestr(entry, data, compress_type=ZIP_DEFLATED)
            for f in report.parent.iterdir():
                out.write(f, "CyberInvestors/sample-report/" + f.name)
            out.writestr("CyberInvestors/REVISION.txt", revision + "\n")
    with ZipFile(destination) as z:
        if z.testzip() is not None:
            raise ValueError("Archive verification failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    package(parser.parse_args().destination)

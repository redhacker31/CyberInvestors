"""NIBIS CM01 read-only download via the operating system OpenSSH client."""

import os
import re
import shutil
import subprocess
import tempfile
from datetime import time
from pathlib import Path
from threading import Event, Lock, Thread

from nifds.connectors.nse_cm import LIMIT, SNAPSHOT, folder, masters
from nifds.connectors.private import Unavailable

HOSTS = ("snapshotsftp1.nseindia.com", "snapshotsftp2.nseindia.com")
_DEFAULT_RUN = subprocess.run


def client():
    if os.name == "nt":
        path = Path(os.environ["SystemRoot"]) / "System32/OpenSSH/sftp.exe"
        return str(path) if path.is_file() else None
    return shutil.which("sftp")


class Downloader:
    def __init__(self, root, user, clock, server=1):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", user) or server not in (1, 2):
            raise Unavailable("Enter only the assigned NSE SFTP username.")
        binary = client()
        if not binary:
            raise Unavailable("Install Windows OpenSSH Client in Optional features first.")
        self.command = [
            binary,
            "-F",
            "none",
            "-P",
            "6010",
            "-oBatchMode=yes",
            "-oStrictHostKeyChecking=yes",
            "-oConnectTimeout=10",
            "-oServerAliveInterval=10",
            "-oServerAliveCountMax=2",
            "-b",
            "-",
            user + "@" + HOSTS[server - 1],
        ]
        self.root = root
        self.clock = clock
        self.stop = Event()
        self._proc_lock = Lock()
        self._proc = None
        self.thread = Thread(target=self.run, daemon=True)
        self.info = "Connecting to NSE CM01…"

    def close(self):
        self.stop.set()
        with self._proc_lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()

    def batch(self, directory, commands):
        if subprocess.run is not _DEFAULT_RUN:
            result = subprocess.run(  # noqa: S603
                self.command,
                input=("\n".join(commands) + "\n").encode("ascii"),
                cwd=directory,
                capture_output=True,
                timeout=75,
                check=False,
            )
        else:
            with subprocess.Popen(  # noqa: S603
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=directory,
            ) as proc:
                with self._proc_lock:
                    self._proc = proc
                try:
                    if self.stop.is_set():
                        proc.terminate()
                    stdout, stderr = proc.communicate(
                        input=("\n".join(commands) + "\n").encode("ascii"), timeout=75
                    )
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    raise
                finally:
                    with self._proc_lock:
                        self._proc = None
            result = subprocess.CompletedProcess(self.command, proc.returncode, stdout, stderr)
        if result.returncode:
            err = result.stderr.lower()
            if b"host key" in err or b"identification has changed" in err:
                raise Unavailable("SFTP paused. Verify the NSE host key with NSE and restart.")
            if b"permission denied" in err or b"authentication failed" in err:
                raise Unavailable(
                    "SFTP paused. Check your NSE access, SSH key and registered IP, then restart."
                )
            raise OSError("SFTP unavailable")
        return [
            line.strip()
            for line in result.stdout.decode("ascii", "replace").splitlines()
            if not line.startswith("sftp>")
        ]

    def pull(self, now):
        day = now.date()
        base = f"CM01/DATA/{folder(day)}"
        candidates = masters(day)
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            listing = self.batch(
                tmp, [f"-ls -1 /{base}/"] + [f"-ls -1 /{name}" for name in candidates]
            )
            targets = []
            for name in candidates:
                if "/" + name in listing or name in listing:
                    if not (self.root / name).exists():
                        targets.append(name)
                    break
            names = {line.rsplit("/", 1)[-1] for line in listing}
            files = sorted(
                (n for n in names if SNAPSHOT.fullmatch(n)),
                key=lambda n: int(n.split(".")[0]),
                reverse=True,
            )
            missing = [
                base + "/" + name for name in files if not (self.root / base / name).exists()
            ]
            targets.extend(missing[:60])
            if targets:
                # Generated paths only. Ignore untrusted server-supplied path prefixes.
                self.batch(tmp, [f"-get /{name} part{i}" for i, name in enumerate(targets)])
                for i, name in enumerate(targets):
                    part = Path(tmp) / f"part{i}"
                    if not part.is_file():
                        continue
                    if not 0 < part.stat().st_size <= LIMIT:
                        raise OSError("Unexpected file size")
                    target = self.root / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    part.replace(target)
        self.info = f"NSE SFTP checked at {now:%H:%M:%S} IST. " + (
            f"{len(files)} snapshot files listed."
            if files
            else "No CM01 files for today. Check subscription and session."
        )
        return len(missing) > 60

    def run(self):
        while not self.stop.is_set():
            now = self.clock()
            active = time(9, 14) <= now.time() <= time(15, 40)
            try:
                again = self.pull(now)
                delay = 5 if again else 30 if active else 300
            except Unavailable as err:
                self.info = str(err)
                return
            except (OSError, subprocess.SubprocessError):
                self.info = (
                    "NSE SFTP failed. Retrying in 60 seconds. Check port 6010 and network access."
                )
                delay = 60
            self.stop.wait(delay)

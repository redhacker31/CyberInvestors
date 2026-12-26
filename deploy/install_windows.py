"""Optional per-user side-by-side install with an integrity check and Start Menu link."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path, PureWindowsPath

from nifds.version import VERSION

ROOT = Path(__file__).resolve().parents[1]


REQUIRED = frozenset(
    {
        "runtime/python.exe",
        "RELEASE.cer",
        "runtime/python313._pth",
        "runtime/python313.zip",
        "runtime/python313.dll",
        "runtime/LICENSE.txt",
        "runtime/_sqlite3.pyd",
        "runtime/sqlite3.dll",
        "runtime/_ssl.pyd",
        "apps/private/__main__.py",
        "apps/desktop/__main__.py",
        "apps/desktop/performance.js",
        "nifds/transport.py",
        "nifds/research/workload.py",
        "apps/desktop/app.js",
        "apps/desktop/index.html",
        "apps/desktop/style.css",
        "apps/private/index.html",
        "apps/private/desk.js",
        "apps/private/desk.css",
        "deploy/check_desktop.py",
        "deploy/paper_backup.py",
        "Backup-Paper.cmd",
        "Review-Backup.cmd",
        "runtime/_ctypes.pyd",
        "runtime/libffi-8.dll",
        "Start-Private.cmd",
        "Start-CyberInvestors.cmd",
        "Start-Upstox.cmd",
        "Start-Live-Forecasts.cmd",
        "Start-Upstox-Forecasts.cmd",
        "Start-NSE-SFTP.cmd",
        "Start-NSE-Journal.cmd",
        "apps/outlook/journal.py",
        "Open-NSE-Folder.cmd",
        "docs/NSE-template.csv",
        "nifds/connectors/nse.py",
        "nifds/connectors/nse_cm.py",
        "nifds/connectors/nse_sftp.py",
        "nifds/connectors/holidays.py",
        "nifds/version.py",
        "nifds/http_utils.py",
        "apps/terminal/__init__.py",
        "apps/terminal/__main__.py",
        "apps/terminal/engine.py",
        "apps/terminal/index.html",
        "apps/terminal/workspace.js",
        "apps/terminal/charts.js",
        "apps/terminal/terminal.css",
        "apps/terminal/mark.svg",
        "apps/terminal/stream.html",
        "apps/terminal/stream.js",
        "apps/terminal/market.js",
        "runtime/fyers-web-1.3.0.js",
        "docs/FYERS.md",
        "nifds/connectors/fyers.py",
        "docs/NSE.md",
        "docs/RELEASE-3.3.md",
        "Start-Forecast-Demo.cmd",
        "Check-Connection.cmd",
        "Check-FYERS.cmd",
        "Check-NSE.cmd",
        "Start-Demo.cmd",
        "deploy/check_nse_direct.py",
        "nifds/connectors/nse_public.py",
        "nifds/research/public_outlook.py",
        "docs/NSE-DIRECT.md",
        "deploy/check_fyers.py",
        "Forget-Upstox.cmd",
        "apps/outlook/connect.py",
        "nifds/connectors/stream.py",
        "websockets/sync/client.py",
        "google/protobuf/message_factory.py",
        "licenses/protobuf-7.37.1.txt",
        "licenses/fyers-web-sdk-v3-1.3.0.txt",
        "licenses/websockets-16.0.txt",
        "apps/outlook/__main__.py",
        "apps/outlook/demo.py",
        "apps/outlook/service.py",
        "apps/outlook/index.html",
        "apps/outlook/board.js",
        "apps/outlook/screen.css",
        "nifds/connectors/outlook.py",
        "nifds/research/direction.py",
        "docs/FORECASTS.md",
        "Check-Windows.cmd",
        "START-HERE.txt",
        "REVISION.txt",
        "sample-report/index.html",
    }
)


def verify_signature(folder):
    manifest = folder / "FILES.json"
    cert = folder / "RELEASE.cer"
    signature = folder / "FILES.sig"
    if not all(p.is_file() and not p.is_symlink() for p in (cert, signature, manifest)):
        raise ValueError("Missing signed release files")
    if os.name == "nt":
        script = r"""
        $ErrorActionPreference='Stop'
        $p=$env:CI_VERIFY_ROOT
        $cert=[Security.Cryptography.X509Certificates.X509Certificate2]::new((Join-Path $p 'RELEASE.cer'))
        $key=[Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPublicKey($cert)
        $ok=$key.VerifyData([IO.File]::ReadAllBytes((Join-Path $p 'FILES.json')),[IO.File]::ReadAllBytes((Join-Path $p 'FILES.sig')),[Security.Cryptography.HashAlgorithmName]::SHA256,[Security.Cryptography.RSASignaturePadding]::Pkcs1)
        if(-not $ok){exit 1}
        """
        result = subprocess.run(  # noqa: S603
            [
                str(
                    Path(os.environ["SystemRoot"])
                    / "System32/WindowsPowerShell/v1.0/powershell.exe"
                ),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            env=dict(os.environ, CI_VERIFY_ROOT=str(folder.resolve())),
            capture_output=True,
            timeout=30,
        )
    else:
        public = subprocess.run(  # noqa: S603
            ["openssl", "x509", "-inform", "DER", "-in", str(cert), "-pubkey", "-noout"],  # noqa: S607
            capture_output=True,
            timeout=10,
        )
        with tempfile.TemporaryDirectory() as temp:
            key = Path(temp) / "public"
            key.write_bytes(public.stdout)
            result = subprocess.run(  # noqa: S603
                [  # noqa: S607
                    "openssl",
                    "dgst",
                    "-sha256",
                    "-verify",
                    str(key),
                    "-signature",
                    str(signature),
                    str(manifest),
                ],
                capture_output=True,
                timeout=10,
            )
    if result.returncode:
        raise ValueError("Release signature verification failed")


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(folder):
    if folder.is_symlink() or folder.is_junction():
        raise ValueError("Linked package folder")
    verify_signature(folder)
    manifest = json.loads((folder / "FILES.json").read_text("utf-8"))
    if not isinstance(manifest, dict) or not REQUIRED.issubset(manifest):
        raise ValueError("Incomplete Windows package")
    if len({name.casefold() for name in manifest}) != len(manifest):
        raise ValueError("Duplicate Windows file")
    for p in folder.rglob("*"):
        if p.is_symlink() or p.is_junction():
            raise ValueError("Unexpected link in package")
        if p.is_dir():
            continue
        rel = p.relative_to(folder)
        if rel.as_posix() in manifest or rel.as_posix() in {"FILES.json", "FILES.sig", ".env"}:
            continue
        if rel.parts[0] == "artifacts" and p.suffix.lower() not in {
            ".py",
            ".pyw",
            ".cmd",
            ".bat",
            ".exe",
            ".pyd",
            ".dll",
            ".pth",
            ".ps1",
        }:
            continue
        if "__pycache__" in rel.parts and p.suffix == ".pyc":
            continue
        raise ValueError("Unlisted package file: " + rel.as_posix())
    paths = []
    for name, expected in manifest.items():
        windows = PureWindowsPath(name)
        if (
            windows.anchor
            or ".." in windows.parts
            or ":" in name
            or windows.as_posix() != name
            or name.casefold() == "files.json"
        ):
            raise ValueError("Unexpected manifest path")
        path = (folder / name).resolve()
        if (
            not path.is_relative_to(folder.resolve())
            or not path.is_file()
            or file_hash(path) != expected
        ):
            raise ValueError("Package verification failed for " + name)
        paths.append(name)
    return paths


def install(folder, base):
    names = verify(folder)
    target = base / f"CyberInvestors-{VERSION}"
    base.mkdir(exist_ok=True, parents=True)
    if target.exists():
        if (target / "FILES.json").read_bytes() != (folder / "FILES.json").read_bytes():
            raise ValueError("Different build installed. Move the existing program folder first.")
        verify(target)
        return target
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        stage = Path(tmp) / "app"
        for name in [*names, "FILES.json", "FILES.sig"]:
            (stage / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(folder / name, stage / name)
        verify(stage)
        stage.rename(target)
    return target


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("This installer is intended for Windows x64.")
    dest = install(ROOT, Path(os.environ["LOCALAPPDATA"]) / "Programs")
    print("Verified and installed at", dest)
    env = dict(os.environ, CI_INSTALL_ROOT=str(dest))
    script = """
    $ErrorActionPreference='Stop'
    $menu=[Environment]::GetFolderPath('Programs')
    $s=New-Object -ComObject WScript.Shell
    $link=$s.CreateShortcut((Join-Path $menu 'CyberInvestors __VER__.lnk'))
    $link.TargetPath=(Join-Path $env:CI_INSTALL_ROOT 'Start-CyberInvestors.cmd')
    $link.WorkingDirectory=$env:CI_INSTALL_ROOT
    $link.Save()
    $forecasts=$s.CreateShortcut((Join-Path $menu 'CyberInvestors __SHORT__ Live Forecasts.lnk'))
    $forecasts.TargetPath=(Join-Path $env:CI_INSTALL_ROOT 'Start-Live-Forecasts.cmd')
    $forecasts.WorkingDirectory=$env:CI_INSTALL_ROOT
    $forecasts.Save()
    """.replace("__VER__", VERSION).replace("__SHORT__", ".".join(VERSION.split(".")[:2]))
    subprocess.run(  # noqa: S603
        [
            str(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            script,
        ],
        check=True,
        env=env,
    )
    print(f"Open CyberInvestors {VERSION} from the Start menu.")

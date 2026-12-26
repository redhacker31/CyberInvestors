import hashlib
import json
from pathlib import Path

import pytest

from deploy.install_windows import REQUIRED, install, verify
from deploy.windows import windows


def test_install_recheck_and_keep_existing_account(tmp_path):
    source = tmp_path / "Clean extraction"
    base = tmp_path / "Local programs"
    files = {}
    for name in REQUIRED:
        path = source / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(name.encode())
        files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    from deploy.windows import release_identity, sign

    key, cert = release_identity()
    (source / "RELEASE.cer").write_bytes(cert)
    files["RELEASE.cer"] = hashlib.sha256(cert).hexdigest()
    manifest = source / "FILES.json"
    manifest.write_text(json.dumps(files))
    (source / "FILES.sig").write_bytes(sign(key, manifest.read_bytes()))
    installed = install(source, base)
    account = installed / "artifacts" / "desktop" / "account.sqlite3"
    account.parent.mkdir(parents=True)
    account.write_bytes(b"existing account")
    assert install(source, base) == installed
    assert account.read_bytes() == b"existing account"
    rogue = installed / "runtime" / "shadow.py"
    rogue.parent.mkdir(exist_ok=True)
    rogue.write_text("# unexpected")
    with pytest.raises(ValueError):
        verify(installed)
    rogue.unlink()
    sig = installed / "FILES.sig"
    original = sig.read_bytes()
    sig.write_bytes(original[::-1])
    with pytest.raises(ValueError):
        verify(installed)
    sig.write_bytes(original)
    (installed / "Start-Private.cmd").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="verification"):
        install(source, base)
    assert account.read_bytes() == b"existing account"
    for invalid in [
        dict(),
        files | {"../outside": ""},
        files | {"C:/outside": ""},
        files | {"START-PRIVATE.cmd": ""},
    ]:
        manifest.write_text(json.dumps(invalid))
        with pytest.raises(ValueError):
            verify(source)


def test_invalid_runtime_is_rejected_before_build(tmp_path):
    source = tmp_path / "runtime.zip"
    source.write_bytes(b"invalid runtime")
    out = tmp_path / "test.zip"
    with pytest.raises(ValueError, match="python.org"):
        windows(source, out)
    assert not out.exists()


def test_cmd_targets_exist():
    root = Path(__file__).resolve().parents[1]
    for name, module in [
        ("Backup-Paper", "deploy.paper_backup"),
        ("Review-Backup", "deploy.paper_backup --review"),
        ("Check-Windows", "deploy.check_desktop"),
        ("Start-Private", "apps.private"),
        ("Start-Forecast-Demo", "apps.outlook"),
        ("Check-FYERS", "deploy.check_fyers"),
        ("Check-Connection", "apps.outlook --check-network"),
        ("Forget-Upstox", "apps.outlook --forget"),
        ("Start-Live-Forecasts", "apps.outlook --nse"),
        ("Start-NSE-Journal", "apps.outlook --nse --journal"),
        ("Start-NSE-SFTP", "apps.outlook --nse-sftp"),
        ("Start-Upstox-Forecasts", "apps.outlook --live"),
        ("Start-Upstox", "apps.private --upstox"),
        ("Start-CyberInvestors", "apps.terminal --nse-direct"),
        ("Start-Demo", "apps.terminal --demo"),
        ("Check-NSE", "deploy.check_nse_direct"),
        ("Install-Windows", "deploy.install_windows"),
    ]:
        text = (root / (name + ".cmd")).read_text()
        assert "runtime\\python.exe" in text and " -m " + module in text and "exit /b 1" in text


def test_self_check_gap_and_network_boundary():
    from deploy.check_desktop import gap_check, loopback_only

    gap_check()
    loopback_only("socket.connect", (None, ("127.0.0.1", 10000)))
    with pytest.raises(PermissionError):
        loopback_only("socket.connect", (None, ("192.0.2.1", 443)))


def test_redacted_diagnostic_report_on_failure(tmp_path, monkeypatch):
    from deploy import check_desktop as checks

    def fail(folder, report):
        with checks.stage(report, "Test check"):
            raise ValueError("personal path and private token")

    monkeypatch.setattr(checks, "run", fail)
    with pytest.raises(ValueError):
        checks.check(tmp_path, save=True)
    raw = next((tmp_path / "artifacts/checks").glob("*.json")).read_text()
    data = json.loads(raw)
    assert data["outcome"] == "FAILED" and data["error_type"] == "ValueError"
    assert data["checks"][0]["result"] == "FAILED"
    assert "token" not in raw and str(tmp_path) not in raw

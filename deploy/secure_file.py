"""Create private files before writing any bytes. Publish without overwriting a target."""

import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import mkstemp


def restrict(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Use a regular local file")
    if os.name == "nt":
        root = Path(os.environ["SystemRoot"]) / "System32"
        subprocess.run(  # noqa: S603
            [
                str(root / "WindowsPowerShell/v1.0/powershell.exe"),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                """$ErrorActionPreference='Stop'
          $me=[System.Security.Principal.WindowsIdentity]::GetCurrent().User
          $acl=New-Object System.Security.AccessControl.FileSecurity
          $acl.SetAccessRuleProtection($true,$false)
          $acl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new($me,'FullControl','Allow'))
          Set-Acl -LiteralPath $env:CI_PRIVATE_PATH -AclObject $acl""",
            ],
            env=dict(os.environ, CI_PRIVATE_PATH=str(path.resolve())),
            check=True,
        )
    else:
        path.chmod(0o600)


@contextmanager
def publish(path):
    path = Path(path)
    fd, name = mkstemp(dir=path.parent, suffix=".part")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            restrict(tmp)
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

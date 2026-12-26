"""Append the verified official CPython embedded runtime to a clean release build."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from deploy.install_windows import file_hash, verify
from deploy.package import package
from nifds.connectors.fyers import SDK_HASH

RUNTIME = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"


# Offline, architecture-independent desktop dependencies. Both original licenses are included.
WHEELS = {
    "websockets-16.0-py3-none-any.whl": "1637db62fad1dc833276dded54215f2c7fa46912301a24bd94d45d46a011ceec",
    "protobuf-7.37.1-py3-none-any.whl": "4bd055200f6efc2ce1a7bdfc73c9849092b2c12b3a3f6be4d39cc1d1c4a7331d",
}


def bundled(folder):
    files = {}
    for name, digest in WHEELS.items():
        wheel = folder / name
        if file_hash(wheel) != digest:
            raise ValueError("Unexpected wheel digest for " + name)
        with ZipFile(wheel) as archive:
            for k in archive.namelist():
                if k.startswith(("websockets/", "google/protobuf/")) and k.endswith(".py"):
                    files[k] = archive.read(k)
                elif k.endswith("/LICENSE"):
                    files["licenses/" + name.split("-py3")[0] + ".txt"] = archive.read(k)
    return files


def release_identity():
    """Optional offline operator key. A disposable key signs an unprovisioned local build."""
    import os
    from datetime import UTC, datetime, timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key_path = os.environ.get("CYBER_SIGNING_KEY")
    if key_path:
        key = serialization.load_pem_private_key(Path(key_path).read_bytes(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 3072:
            raise ValueError("Expected a private RSA signing key of at least 3072 bits")
    else:
        key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    stamp = datetime.now(UTC)
    name = x509.Name(
        [x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "CyberInvestors local build")]
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .not_valid_before(stamp - timedelta(days=1))
        .not_valid_after(stamp + timedelta(days=730))
        .serial_number(x509.random_serial_number())
        .sign(key, hashes.SHA256())
    )
    return key, cert.public_bytes(serialization.Encoding.DER)


def sign(key, manifest):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    return key.sign(manifest, padding.PKCS1v15(), hashes.SHA256())


def windows(runtime, destination):
    if file_hash(runtime) != RUNTIME:
        raise ValueError("Use python-3.13.17-embed-amd64.zip from python.org")
    extra = bundled(runtime.parent)
    sdk = runtime.parent / "fyers-web-1.3.0.js"
    if file_hash(sdk) != SDK_HASH:
        raise ValueError("Use the verified FYERS Web SDK 1.3.0 from the official CDN.")
    extra["runtime/fyers-web-1.3.0.js"] = sdk.read_bytes()
    package(destination)
    prefix = "CyberInvestors/"
    with ZipFile(destination, "a", compression=ZIP_DEFLATED) as out, ZipFile(runtime) as python:
        for name in python.namelist():
            data = python.read(name)
            if name == "python313._pth":
                data = b"python313.zip\r\n..\r\n.\r\n"
            out.writestr(prefix + "runtime/" + name, data)
        for name, body in extra.items():
            out.writestr(prefix + name, body)
        key, cert = release_identity()
        out.writestr(prefix + "RELEASE.cer", cert)
        manifest = {}
        for name in out.namelist():
            with out.open(name) as stream:
                manifest[name.removeprefix(prefix)] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
        body = json.dumps(manifest, indent=2, sort_keys=True).encode()
        out.writestr(prefix + "FILES.json", body)
        out.writestr(prefix + "FILES.sig", sign(key, body))
    with TemporaryDirectory() as folder, ZipFile(destination) as z:
        if len(z.namelist()) != len(set(z.namelist())) or z.testzip():
            raise RuntimeError("Broken package")
        z.extractall(folder)
        target = Path(folder) / "CyberInvestors"
        verify(target)
        if sys.platform == "win32":
            subprocess.run(  # noqa: S603
                [str(target / "runtime" / "python.exe"), "-m", "deploy.check_desktop"],
                cwd=target,
                check=True,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("runtime", type=Path)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    windows(args.runtime, args.destination)

"""Interactive connection setup. Never put credentials in command arguments or the browser."""

import getpass
import os
import sys
import tempfile
import webbrowser
from pathlib import Path

from deploy.paper_backup import protect
from nifds.connectors.outlook import Provider
from nifds.connectors.private import Unavailable

PORTAL = "https://account.upstox.com/developer/apps"
PREFIX = b"CYBERINVESTORS UPSTOX V1\0"


def vault_path():
    if os.name != "nt" or not os.environ.get("LOCALAPPDATA"):
        return None
    return Path(os.environ["LOCALAPPDATA"]) / "CyberInvestors" / "outlook" / "upstox.dpapi"


def remember(path, token):
    encrypted = protect(PREFIX + token.encode("ascii"))
    if protect(encrypted, decrypt=True) != PREFIX + token.encode("ascii"):
        raise OSError("Unable to verify Windows encryption.")
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        tmp.write(encrypted)
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def recall(path):
    if path.stat().st_size > 65536:
        raise ValueError("Invalid saved credential")
    data = protect(path.read_bytes(), decrypt=True)
    if not data.startswith(PREFIX):
        raise ValueError("Unknown Windows credential")
    return data[len(PREFIX) :].decode("ascii")


def forget():
    path = vault_path()
    if not path or not path.is_file():
        print("No saved token for this Windows user.")
        return
    if input("Type FORGET to remove the saved token from this PC: ").strip() == "FORGET":
        path.unlink()
        print("Removed the local copy. Close running dashboards to end open sessions.")


def directory_check():
    """Verify a genuine public file without an account or authenticated request."""
    from nifds.connectors.outlook import load_directory

    rows = load_directory()
    print("Upstox directory available. Both index identifiers confirmed.")
    print(len(rows), "distinct NSE cash-segment instruments.")
    print("This checks public connectivity only. Start Live Forecasts for account checks.")


def connect():
    if not sys.stdin.isatty():
        raise SystemExit("Use an interactive terminal for the hidden token prompt.")
    path = vault_path()
    using_saved = bool(path and path.is_file())
    print("CYBERINVESTORS 4.3 | Private Upstox market data | No orders")
    print("Keep your Analytics Token private. Never send it in chat.")
    retry = False
    while True:
        if retry:
            retry = False
        elif using_saved:
            try:
                token = recall(path)
                print("Using the token you saved for this Windows user.")
            except (OSError, ValueError):
                print("Could not read the saved token. Enter it again or use Forget-Upstox.cmd.")
                using_saved = False
                continue
        else:
            print("Use your read-only Upstox Analytics Token from Developer Apps > Analytics.")
            print(PORTAL)
            answer = (
                input("Type YES to connect, H to open Upstox, or Enter to exit: ").strip().upper()
            )
            if answer == "H":
                webbrowser.open(PORTAL)
                continue
            if answer != "YES":
                return None
            token = getpass.getpass(
                "Paste the Analytics Token here (hidden), then press Enter: "
            ).strip()
        try:
            provider = Provider(token)
            print("Checking market-data access...", flush=True)
            status = provider.market()
        except (OSError, ValueError, KeyError, IndexError, TypeError, OverflowError) as exc:
            reason = (
                str(exc)
                if isinstance(exc, Unavailable)
                else "Could not read exchange status. Check your clock and network."
            )
            print("Connection not confirmed.", reason)
            if "Rate limited" in reason:
                raise SystemExit(
                    "Wait for your provider limit to reset before restarting."
                ) from None
            answer = (
                input("Type R to retry, N for another token, or Enter to quit: ").strip().upper()
            )
            if answer not in ("R", "N"):
                return None
            retry = answer == "R"
            if answer == "N":
                using_saved = False
            continue
        print("Market status received from Upstox.", status.replace("_", " "))
        if path and not using_saved:
            if (
                input(
                    "Type SAVE to remember this token with Windows profile encryption, or Enter for this session only: "
                ).strip()
                == "SAVE"
            ):
                try:
                    remember(path, token)
                    print("Saved for this Windows profile. Use Forget-Upstox.cmd to remove it.")
                except (OSError, ValueError):
                    print("Could not save this token. Continuing for this session only.")
        return provider

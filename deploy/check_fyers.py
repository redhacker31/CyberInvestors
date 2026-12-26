"""Public, credential-free connectivity check. No login or paid data request."""

from urllib.error import HTTPError
from urllib.request import Request, build_opener

from nifds.connectors.fyers import MASTER, QUOTES, NoRedirect, catalog, request
from nifds.version import USER_AGENT


def run():
    try:
        names = catalog(request(MASTER))
    except Exception:
        print("FAIL    Could not load the FYERS NSE instrument directory. Check internet and TLS.")
        return 1
    print(f"PASS    NSE directory includes {len(names)} EQ symbols and both indices.")
    try:
        probe = Request(  # noqa: S310 - fixed public HTTPS endpoint
            QUOTES, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
        )
        with build_opener(NoRedirect).open(probe, timeout=10) as response:
            status = response.status
    except HTTPError as e:
        status = e.code
        e.close()
    except OSError:
        print("FAIL    Could not reach the FYERS market data API.")
        return 1
    if status == 401:
        print("PASS    The quote endpoint requires login as expected.")
    elif status in (200, 400):
        print("REVIEW  FYERS responded. No session was provided.")
    else:
        print(
            f"REVIEW  Quote access returned HTTP {status}. Check your network or provider status."
        )
        return 1
    print("This does not test live prices. Use Connections in the terminal to sign in.")
    print("During trading, check for a fresh exchange timestamp next to the selected price.")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())

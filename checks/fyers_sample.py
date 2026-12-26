"""Offline provider contract exercise. Synthetic prices only, fixed IST time."""

import secrets
from contextlib import closing
from datetime import date, datetime, time
from pathlib import Path
from tempfile import TemporaryDirectory

from apps.outlook.demo import CLOCK, Demo
from apps.terminal import engine
from apps.terminal.__main__ import serve
from nifds.connectors import fyers
from nifds.connectors.outlook import DAY
from nifds.connectors.private import IST, Unavailable

DEMO = Demo()
EXAMPLES = [*fyers.SYMBOLS.values(), "NSE:SAMPLE-EQ", "NSE:M&M-EQ"]
ROWS = ("\n".join(",Example company,,,,,,,," + s for s in EXAMPLES) + "\n").encode()


def provider(url, params=None, auth=None):
    if url == fyers.MASTER:
        return ROWS
    if url == fyers.VALIDATE:
        if not params.get("appIdHash") or not params["code"]:
            raise Unavailable("Invalid code")
        return dict(access_token=secrets.token_urlsafe())
    if not auth or "invalid" in auth:
        raise Unavailable(fyers.AUTH_ERROR)
    if url == fyers.QUOTES:
        return {"d": [dict(n=k, s="ok", v={"lp": 900 + i}) for i, k in enumerate(EXAMPLES[:2])]}
    if url != fyers.HISTORY or params["symbol"] not in EXAMPLES:
        raise Unavailable("Unexpected endpoint or symbol.")
    key = params["symbol"]
    daily = params["resolution"] == "D"
    values = []
    if params["date_format"] == "0":
        start = end = CLOCK.date()
        rows = DEMO.current(key)
    else:
        start = date.fromisoformat(params["range_from"])
        end = date.fromisoformat(params["range_to"])
        rows = DEMO.historical(key, CLOCK.date() - DAY, daily)
    for stamp, price in rows:
        if daily:
            stamp = datetime.combine(stamp, time(0), IST)
        else:
            stamp -= fyers.MINUTE
        if start <= stamp.date() <= end:
            values.append([int(stamp.timestamp()), price, price, price, price, 100])
    return dict(candles=values)


class Sample(fyers.Fyers):
    def __init__(self, client, token):
        super().__init__(client, token, lambda: CLOCK)


if __name__ == "__main__":
    fyers.request = provider
    engine.Fyers = Sample
    with TemporaryDirectory() as folder:
        root = Path(folder)
        with (
            closing(engine.Workstation(root, root / "NSE", root / "paper.db")) as app,
            serve(app) as server,
        ):
            print(server.address, flush=True)
            server.serve_forever()

"""Offline browser test harness. The fixture controls time and returns fictional prices."""

import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from apps.terminal import __main__ as terminal
from checks.nse_fixture import NOW, synthetic
from nifds.connectors import nse_public as pub


def elapsed():
    return int(clock.read_text())


def response(self, method, **args):
    doc = synthetic(self, method, **args)
    delta = elapsed()
    if method in ("cm_get_index_quote", "cm_get_stock_quote"):
        if 600 <= delta < 660:
            raise pub.Unavailable("Test outage")
        if 420 <= delta < 600:
            delta = 360
        at = (NOW + timedelta(seconds=delta - 120)).isoformat()
        if "index" in doc:
            bank = args["indexName"] == "NIFTY BANK"
            doc["index"].update(timeVal=at, last=210 + (-1 if bank else 1) * (delta // 60))
        else:
            doc["stock"].update(latestTimestamp=at, lastTradedPrice=123 + delta // 60)
    elif "data" in doc:
        for i in range(38, 88):
            d = NOW.date() - timedelta(days=i)
            if d.weekday() < 5:
                doc["data"].append(doc["data"][0] | dict(date=d.isoformat()))
        for i, row in enumerate(doc["data"]):
            row["close"] = 125 - i / 10
    return doc


if __name__ == "__main__":
    clock = Path(sys.argv.pop(1))
    pub.time = SimpleNamespace(monotonic=elapsed)
    pub.Endpoint.call = response
    from apps.terminal import engine

    class Simulated(pub.PublicNSE):
        def __init__(self):
            super().__init__(lambda: NOW + timedelta(seconds=elapsed()))

    engine.PublicNSE = Simulated
    terminal.main()

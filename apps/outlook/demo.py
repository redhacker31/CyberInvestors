"""A fixed fictional session for disconnected previews and repeatable verification."""

import random
from datetime import datetime, timedelta

from nifds.connectors.outlook import DAY, INDEX
from nifds.connectors.private import IST
from nifds.research.direction import MINUTE

EXAMPLES = {"DEMO|ONE": "DEMO ONE", "DEMO|TWO": "DEMO TWO"}
CLOCK = datetime(2026, 1, 14, 11, 45, 8, tzinfo=IST)


def business(end, n):
    dates = []
    while len(dates) < n:
        if end.weekday() < 5:
            dates.append(end)
        end -= DAY
    return dates[::-1]


class Demo:
    demo = True
    stopped = False
    at = CLOCK

    def clock(self):
        return self.at

    def search(self, q):
        return [
            dict(key=k, symbol=v, name="Synthetic preview")
            for k, v in (INDEX | EXAMPLES).items()
            if q.upper().replace(" ", "") in v.replace(" ", "")
        ]

    def market(self):
        return "NORMAL_OPEN"

    def historical(self, key, end, daily):
        gen = random.Random(key)  # noqa: S311
        price = 800 + gen.randrange(400)
        data = []
        if daily:
            for d in business(end, 1100):
                price *= 1 + gen.gauss(0.00015, 0.012)
                data.append((d, round(price, 2)))
        else:
            for d in business(end, 10):
                for i in range(375):
                    price *= 1 + gen.gauss(0, 0.00075)
                    t = datetime(d.year, d.month, d.day, 9, 16, tzinfo=IST) + i * MINUTE
                    data.append((t, round(price, 2)))
        return data

    def current(self, key):
        gen = random.Random(key + "-today")  # noqa: S311
        price = self.historical(key, self.at.date() - DAY, True)[-1][1]
        stamp = self.at.replace(hour=9, minute=16, second=0, microsecond=0)
        data = []
        while stamp <= self.at:
            price *= 1 + gen.gauss(0, 0.0008)
            data.append((stamp, round(price, 2)))
            stamp += timedelta(minutes=1)
        return data

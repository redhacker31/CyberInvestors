"""Time rule extraction and summarize local latency samples."""

import math

from nifds.research.assurance import facts


def passage():
    text = "review " * 1993 + "Example wins order worth INR 200 crore"
    out = facts(text, {"Example": "1"})
    if out["amount_inr"] != "2000000000":
        raise RuntimeError("Extraction failed")


def distribution(series):
    return [
        round(sorted(series)[math.ceil(len(series) * q) - 1] * 1000, 3) for q in (0.5, 0.95, 0.99)
    ]

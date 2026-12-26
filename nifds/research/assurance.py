"""Deterministic research checks. No brokerage or market access."""

import re
from datetime import datetime, timedelta
from decimal import Decimal
from math import floor, isfinite
from random import Random
from statistics import correlation, fmean, pstdev


def regime(moves, expected, low, high, *, abnormal=False, material=False):
    """Label a matched basket using training-only thresholds in the same units."""
    label = "UNKNOWN"
    if (
        expected > 0
        and len(moves) >= 2
        and 4 * expected <= 5 * len(moves) <= 5 * expected
        and all(isfinite(v) for v in moves)
    ):
        mean = fmean(moves)
        vol = pstdev(moves)
        if abnormal:
            label = "INTERRUPTED"
        elif material:
            label = "MATERIAL_EVENT"
        elif low is not None and high is not None and 0 < low < high and vol > 0:
            if vol > high:
                label = "HIGH_DISPERSION"
            elif vol < low:
                label = "LOW_DISPERSION"
            else:
                label = "BULLISH" if mean > vol else "BEARISH" if mean < -vol else "SIDEWAYS"
    return dict(
        version="basket-v2",
        label=label,
        coverage=len(moves) / expected if expected else 0,
        moves=moves,
        thresholds=[low, high],
        material=material,
        abnormal=abnormal,
    )


def drift(rows, model):
    if len(rows) < 60:
        return dict(status="INSUFFICIENT", count=len(rows))
    sample = sorted(
        rows, key=lambda r: datetime.fromisoformat(r["at"]) if isinstance(r["at"], str) else r["at"]
    )[-60:]
    if (
        any(not isfinite(s) or s <= 0 for s in model["scale"])
        or not all(map(isfinite, model["mean"]))
        or any(len(r["x"]) != len(model["mean"]) or not all(map(isfinite, r["x"])) for r in sample)
    ):
        return dict(status="REVIEW", count=len(sample), reason="INVALID_SCALE_OR_FEATURE")
    shifts = [
        abs((fmean(r["x"][j] for r in sample) - m) / s)
        for j, (m, s) in enumerate(zip(model["mean"], model["scale"], strict=True))
    ]
    return dict(
        status="REVIEW" if max(shifts) > 1 else "WITHIN_LIMIT",
        threshold_sd=1,
        start=sample[0]["at"],
        end=sample[-1]["at"],
        count=len(sample),
        shifts=shifts,
    )


def block_interval(daily, block, draws=10000):
    """Equal session weights. Preserve pairing across all securities."""
    if (
        type(block) is not int
        or block < 1
        or type(draws) is not int
        or draws < 1
        or not all(map(isfinite, daily))
    ):
        raise ValueError("Invalid block sample")
    if len(daily) < max(60, block):
        return None
    n = len(daily)
    windows = [sum(daily[i : i + block]) for i in range(n - block + 1)]
    tail = n % block
    rng = Random(42)  # noqa: S311
    boot = []
    for _ in range(draws):
        value = sum(rng.choice(windows) for _ in range(n // block))
        if tail:
            i = rng.randrange(n - tail + 1)
            value += sum(daily[i : i + tail])
        boot.append(value / n)
    boot.sort()
    return [boot[int(0.025 * draws)], boot[int(0.975 * draws) - 1]]


def comparable(current, rows, cutoff, count=5):
    """Rank by admissible descriptors. Never look at outcome when ranking."""
    unique = {}
    for r in rows:
        if (
            r["cluster"] == current["cluster"]
            or r["kind"] != current["kind"]
            or not r["available"] <= r["origin"] < r["matured"] < cutoff
            or r["origin"] >= current["origin"]
        ):
            continue
        key = r["cluster"]
        if key not in unique or r["available"] > unique[key]["available"]:
            unique[key] = r
    chosen = sorted(
        unique.values(),
        key=lambda r: (
            r["issuer"] != current["issuer"],
            abs(r["scale"] - current["scale"]),
            r["origin"],
            r["cluster"],
        ),
    )[:count]
    realized = [r["outcome"] for r in chosen]
    return dict(
        support=len(chosen),
        clusters=[r["cluster"] for r in chosen],
        mean=fmean(realized) if realized else None,
        dispersion=pstdev(realized) if len(realized) > 1 else None,
    )


def dynamic_size(
    *, price, equity, cash, position, sector, gross, ask, vol, series, held, reserved=0
):
    """Inputs in paise. Include pending sector, name and gross exposure in arguments."""
    if (
        not all(map(isfinite, (price, equity, ask, position, sector, gross, reserved, cash, vol)))
        or min(price, equity, ask) <= 0
        or min(position, sector, gross, reserved, cash, vol) < 0
        or not isfinite(vol)
    ):
        return 0
    budget = min(
        cash - reserved, equity // 20 - position, equity // 10 - sector, equity // 5 - gross
    )
    risk = floor(equity * 0.0005 / (price * max(0.005, 2 * vol)))
    quantity = max(0, min(budget // price, risk, ask // 10))
    high = False
    for other in held:
        dates = sorted(set(series) & set(other))[-60:]
        if len(dates) < 60:
            return 0
        a, b = [series[d] for d in dates], [other[d] for d in dates]
        if not all(isfinite(v) for v in a + b) or not pstdev(a) or not pstdev(b):
            return 0
        high |= correlation(a, b) > 0.8
    return quantity // 2 if high else quantity


def execute_depth(orders, quotes, fee_bp=1, *, participation=100):
    """One stock replay. Single IOC attempt at first post-delay book. Input prices in paise."""
    if (
        type(fee_bp) is not int
        or fee_bp < 0
        or type(participation) is not int
        or not 1 <= participation <= 100
    ):
        raise ValueError("Invalid fee or participation")
    waiting = {}
    events = []
    for order in orders:
        if (
            order["id"] in waiting
            or order["side"] not in ("BUY", "SELL")
            or type(order["qty"]) is not int
            or order["qty"] <= 0
        ):
            raise ValueError("Invalid simulated order")
        waiting[order["id"]] = order
    seen = {}
    for quote in sorted(quotes, key=lambda q: q["received"]):
        if quote["id"] in seen:
            if seen[quote["id"]] != quote:
                raise ValueError("Conflicting replay")
            continue
        seen[quote["id"]] = quote
        if not timedelta(0) <= quote["received"] - quote["at"] <= timedelta(seconds=10):
            continue
        bid, ask = quote["bid"], quote["ask"]
        if (
            not bid
            or not ask
            or len(bid) != 2
            or len(ask) != 2
            or any(type(n) is not int or n < 0 for n in (*bid, *ask))
            or not 0 < bid[0] <= ask[0]
        ):
            continue
        books = {
            "BUY": [ask[0], ask[1] * participation // 100],
            "SELL": [bid[0], bid[1] * participation // 100],
        }
        for order in sorted(waiting.values(), key=lambda r: (r["decision"], r["id"])):
            ready = order["decision"] + timedelta(milliseconds=250)
            if quote["at"] < ready or quote["received"] > ready + timedelta(seconds=10):
                continue
            p, size = books[order["side"]]
            q = min(size, order["qty"])
            books[order["side"]][1] -= q
            fee = (q * p * fee_bp + 5000) // 10000
            events.append(
                dict(
                    id=order["id"],
                    book=quote["id"],
                    side=order["side"],
                    requested=order["qty"],
                    price=p,
                    reason="DEPTH_LIMIT" if q < order["qty"] else None,
                    filled=q,
                    cancelled=order["qty"] - q,
                    fee=fee,
                    delta=(-1 if order["side"] == "BUY" else 1) * q * p - fee,
                )
            )
            del waiting[order["id"]]
    return events + [
        dict(
            id=o["id"],
            book=None,
            side=o["side"],
            requested=o["qty"],
            price=None,
            reason="NO_FRESH_BOOK",
            filled=0,
            cancelled=o["qty"],
            fee=0,
            delta=0,
        )
        for o in waiting.values()
    ]


def facts(title, aliases):
    """Conservative evidence spans. Ambiguous or conditional awards get no amount feature."""
    mentions = [
        (code, match.span())
        for text, code in aliases.items()
        if text.strip()
        for match in re.finditer(r"(?<!\w)" + re.escape(text) + r"(?!\w)", title, re.I)
    ]
    issuers = {code for code, _ in mentions}
    condition = re.search(
        r"\b(may|likely|conditional(?:ly)?|subject to|pending|bid|proposal|potential|could|if|denies|not|no|plans|withdrawn|unconfirmed|rumou?red|expected|cancel(?:led|ed|s)?|up to|approximately|correction|revised|retracted|clarification|seeks?|contingent|unless|awaiting|terminat(?:ed|ion)|revok(?:ed|es)|MoU|LOI|L1)\b",
        title,
        re.I,
    )
    tentative = bool(condition)
    verb = re.search(r"\b(wins?|secures?|awarded|bags?|receives?)\b", title, re.I)
    noun = re.search(r"\b(order|contract|deal)s?\b", title, re.I)
    contract = bool(verb and noun)
    matches = list(
        re.finditer(
            r"(?:₹|\bINR\b|\bRs\.?)\s*([0-9]+(?:,[0-9]{2,3})*(?:\.[0-9]+)?)\s*(crores?|cr|lakhs?|million|billion)\b",
            title,
            re.I,
        )
    )
    result = dict(
        issuer=next(iter(issuers)) if len(issuers) == 1 else None,
        kind="Contract" if contract else "Review",
        conditional=tentative,
        amount_inr=None,
        evidence=None,
        surprise=None,
        review=True,
        issuer_evidence=[span for _, span in mentions] if len(issuers) == 1 else [],
        kind_evidence=[verb.span(), noun.span()] if contract else [],
        conditional_evidence=condition.span() if condition else None,
        currency=None,
        unit=None,
        unit_evidence=None,
        novelty=None,
        comparison_period=None,
        expectation=None,
    )
    terms = list(re.finditer(r"\b(?:over|for)\s+([1-9]\d?)\s+years?\b", title, re.I))
    result.update(years=None, term_evidence=None)
    currencies = re.findall(r"₹|[$€£]|\b(?:INR|Rs|USD|GBP|EUR)(?![a-z])", title, re.I)
    if (
        result["issuer"]
        and len(matches) == len(currencies) == 1
        and not tentative
        and contract
        and not re.search(r"\b\d{3,}\s*years?\b", title, re.I)
        and len(terms) <= 1
    ):
        if len(terms) == 1:
            result.update(years=int(terms[0][1]), term_evidence=terms[0].span())
        m = matches[0]
        scale = {"crore": 10**7, "cr": 10**7, "lakh": 10**5, "million": 10**6, "billion": 10**9}[
            m[2].lower().rstrip("s")
        ]
        if (
            len(m[1]) <= 18
            and Decimal(m[1].replace(",", "")) > 0
            and re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d+)?", m[1])
        ):
            result.update(
                amount_inr=str(Decimal(m[1].replace(",", "")) * scale),
                evidence=m.span(),
                currency="INR",
                unit=m[2],
                unit_evidence=m.span(2),
                review=False,
            )
    result["missing"] = [
        k
        for k in ("issuer", "amount_inr", "years", "expectation", "comparison_period", "novelty")
        if result[k] is None
    ]
    return result


def analogue_record(cluster, issuer, kind, scale, available, closes):
    """Outcomes span 15 contiguous minutes from the first post-publication minute close."""
    origin = available.replace(second=0, microsecond=0) + timedelta(minutes=1)
    window = [closes.get((issuer, origin + timedelta(minutes=j))) for j in range(16)]
    if any(r is None for r in window) or len({r[2] for r in window}) != 1:
        return None
    if any(row[1] < origin + timedelta(minutes=i) or row[0] <= 0 for i, row in enumerate(window)):
        return None
    if origin.date() != (origin + timedelta(minutes=15)).date():
        return None
    return dict(
        cluster=str(cluster),
        issuer=issuer,
        kind=kind,
        scale=scale or 0,
        available=available,
        origin=origin,
        matured=max(r[1] for r in window),
        outcome=float(window[-1][0] / window[0][0] - 1),
    )


def demo_analogues(events, bars):
    closes = {(b.symbol, b.end): (b.close, b.available, b.adjustment) for b in bars}
    candidates = []
    result = {}
    for e in events:
        if e["relation"] == "Duplicate":
            continue
        available = datetime.fromisoformat(e["available"])
        current = dict(
            cluster=e["id"],
            issuer=e["symbol"],
            kind=e["kind"],
            scale=e["annual_scale"] or 0,
            origin=available,
        )
        result[e["id"] + e["available"]] = comparable(current, candidates, available)
        if e["relation"] == "Correction":
            candidates = [x for x in candidates if x["cluster"] != e["id"]]
        if e["relation"] in {"Original", "Correction"}:
            item = analogue_record(
                e["id"], e["symbol"], e["kind"], e["annual_scale"], available, closes
            )
            if item:
                candidates.append(item)
    return result

"""Independent quote-mode experiments with no effect on the bar replay account."""

from datetime import UTC, datetime, timedelta

from nifds.domain.paper import CAPITAL
from nifds.research.assurance import dynamic_size, execute_depth
from nifds.research.replay import fingerprint


def settle(events, mark, capital=CAPITAL):
    """Reconcile a single-instrument long-only FIFO book in whole paise."""
    seen = {}
    cash = capital
    lots = []
    fees = realized = 0
    for e in events:
        key = e["id"]
        if key in seen:
            if seen[key] != e:
                raise ValueError("Conflicting fill")
            continue
        seen[key] = e.copy()
        side, p, q, fee = e["side"], e["price"], e["filled"], e["fee"]
        if any(type(n) is not int or n < 0 for n in (q, fee)) or side not in ("BUY", "SELL"):
            raise ValueError("Invalid fill")
        if q == 0:
            if fee or e["delta"]:
                raise ValueError("Fee on cancellation")
            continue
        if type(p) is not int or p <= 0 or e["delta"] != (-1 if side == "BUY" else 1) * p * q - fee:
            raise ValueError("Invalid price or settlement")
        if side == "BUY":
            lots.append([p, q])
        else:
            while q:
                if not lots:
                    raise ValueError("Sale exceeds inventory")
                cost, available = lots[0]
                used = min(available, q)
                realized += (p - cost) * used
                q -= used
                lots[0][1] -= used
                if not lots[0][1]:
                    lots.pop(0)
        fees += fee
        cash += e["delta"]
        if cash < 0:
            raise ValueError("Insufficient virtual cash")
    qty = sum(n for _, n in lots)
    if qty and (type(mark) is not int or mark <= 0):
        raise ValueError("Fresh positive mark required")
    unrealized = sum((mark - cost) * n for cost, n in lots)
    equity = cash + qty * (mark or 0)
    if equity - capital != realized + unrealized - fees:
        raise ValueError("Reconciliation failed")
    return dict(
        cash=cash, shares=qty, equity=equity, realized=realized, unrealized=unrealized, fees=fees
    )


def quote_study():
    decision = datetime(2026, 12, 9, 5, 30, 5, tzinfo=UTC)
    orders = [dict(id=k, side="BUY", qty=4, decision=decision) for k in ("A", "B")]
    history = {i: (i % 5 - 2) / 100 for i in range(60)}

    def size(price, held):
        return dynamic_size(
            price=price,
            equity=CAPITAL,
            cash=CAPITAL,
            position=0,
            sector=0,
            gross=0,
            ask=80,
            vol=0.004,
            series=history,
            held=held,
        )

    def book(ms):
        t = decision + timedelta(milliseconds=ms)
        return dict(id=f"Q{ms}", at=t, received=t, bid=[10000, 100], ask=[10010, 50])

    inputs = [book(200), book(300), book(300)]
    if sum(r["qty"] for r in orders) > size(10021, []):
        raise ValueError("Insufficient decision capacity")
    events = execute_depth(orders, inputs, fee_bp=10, participation=10)
    return dict(
        mode="SYNTHETIC_QUOTE_IOC",
        delay_ms=250,
        participation_pct=10,
        fee_bp=10,
        input_sha256=fingerprint(
            [
                orders[0]["decision"].isoformat(),
                [(o["id"], o["side"], o["qty"]) for o in orders],
                [(b["id"], b["at"].isoformat(), b["bid"], b["ask"]) for b in inputs],
            ]
        ),
        events=events,
        totals=settle(events, 10000),
        sizing=dict(
            base=size(100000, []), correlated=size(100000, [history]), missing=size(100000, [{}])
        ),
    )

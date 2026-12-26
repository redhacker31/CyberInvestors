"""Single-user synthetic replay. Money is stored in whole INR paise."""

from math import floor, isfinite

CAPITAL = 10_000_000
COSTS = (1, 3, 9, 18)


def initial(key="event15", cost=9):
    return dict(
        version=1,
        status="PAUSED",
        key=key,
        cost=cost,
        index=15,
        cash=CAPITAL,
        equity=CAPITAL,
        peak=CAPITAL,
        opening=CAPITAL,
        holdings={},
        fills=[],
        fees=0,
        history=[CAPITAL],
        messages=[],
        stale=False,
        news=True,
    )


def date_times(data):
    return sorted(data["candles"])


def mark(state, quotes):
    value = state["cash"]
    for name, pos in state["holdings"].items():
        value += quotes[name][3] * pos["qty"]
    state["equity"] = value
    state["peak"] = max(value, state["peak"])


def guards(state):
    reasons = []
    if state["stale"]:
        reasons.append("STALE FEED")
    if state["equity"] * 100 <= state["opening"] * 99:
        reasons.append("SESSION LOSS")
    if state["equity"] * 100 <= CAPITAL * 98:
        reasons.append("WEEKLY LOSS")
    if state["equity"] * 100 <= state["peak"] * 97:
        reasons.append("DRAWDOWN")
    return reasons


def size(state, data, quotes, name, volatility):
    if (
        name in state["holdings"]
        or len(state["holdings"]) >= 5
        or guards(state)
        or not isfinite(volatility)
        or volatility < 0
    ):
        return 0
    sector = data["sectors"].get(name)
    if not sector:
        return 0
    equity = state["equity"]
    price = quotes[name][3]
    if type(price) is not int or price <= 0 or type(quotes[name][4]) is not int:
        return 0
    used = sum(
        quotes[n][3] * p["qty"]
        for n, p in state["holdings"].items()
        if data["sectors"][n] == sector
    )
    budget = min(
        state["cash"], equity // 20, equity // 10 - used, equity // 5 - (equity - state["cash"])
    )
    risk = floor(equity * 0.0005 / (price * max(0.005, 2 * volatility)))
    # Synthetic volume participation proxy. No quote depth is inferred.
    affordable = (state["cash"] * 20000 + 9999) // (price * (20000 + state["cost"]))
    return max(0, min(affordable, budget // price, risk, quotes[name][4] // 100))


def plan_entries(state, data, at, key):
    """Reserve headroom at the decision close, before reading the next bar."""
    quotes = data["candles"][at]
    pending = dict(state, holdings=state["holdings"].copy())
    signals = [
        (score["gross"], name, score["rv"])
        for name, variants in data["frames"].get(at, {}).items()
        if (score := variants.get(key)) is not None
        and isfinite(score["gross"])
        and score["gross"] * 10000 > state["cost"]
    ]
    approved = {}
    for _, name, rv in sorted(signals, reverse=True):
        qty = size(pending, data, quotes, name, rv)
        if qty:
            notional = quotes[name][3] * qty
            pending["cash"] -= notional + (notional * state["cost"] + 10000) // 20000
            pending["holdings"][name] = {"qty": qty}
            approved[name] = (qty, rv)
    return approved


def fill(state, name, side, qty, price, at, exit_index=None, origin=None):
    if type(qty) is not int or type(price) is not int or qty <= 0 or price <= 0:
        raise ValueError("Invalid quantity or price")
    nominal = qty * price
    fee = (nominal * state["cost"] + 10000) // 20000
    if side == "BUY":
        if name in state["holdings"] or nominal + fee > state["cash"]:
            raise ValueError("Invalid entry")
        delta = -nominal - fee
        state["holdings"][name] = {"qty": qty, "entry": price, "exit": exit_index}
    elif side == "SELL" and state["holdings"].get(name, {}).get("qty") == qty:
        delta = nominal - fee
        del state["holdings"][name]
    else:
        raise ValueError("No matching holding")
    state["cash"] += delta
    state["fees"] += fee
    state["fills"].append(
        dict(
            symbol=name, side=side, qty=qty, price=price, fee=fee, at=at, delta=delta, origin=origin
        )
    )


def reconcile(state):
    """Recompute each cash movement and open lot instead of trusting recorded totals."""
    try:
        cash, fees = CAPITAL, 0
        cost = state["cost"]
        if type(cost) is not int or cost not in COSTS or not isinstance(state["fills"], list):
            return False
        positions = {}
        for event in state["fills"]:
            symbol, qty, price = event["symbol"], event["qty"], event["price"]
            if (
                not isinstance(symbol, str)
                or not symbol
                or any(type(v) is not int or v <= 0 for v in (qty, price))
            ):
                return False
            notional = qty * price
            fee = (notional * cost + 10000) // 20000
            if event["side"] == "BUY" and symbol not in positions:
                delta = -notional - fee
                positions[symbol] = (qty, price)
            elif event["side"] == "SELL" and symbol in positions and positions[symbol][0] == qty:
                del positions[symbol]
                delta = notional - fee
            else:
                return False
            if (
                type(event["delta"]) is not int
                or type(event["fee"]) is not int
                or (fee, delta) != (event["fee"], event["delta"])
            ):
                return False
            cash += delta
            fees += fee
            if cash < 0:
                return False
        return (
            type(state["cash"]) is int
            and cash == state["cash"]
            and type(state["fees"]) is int
            and fees == state["fees"]
            and isinstance(state["holdings"], dict)
            and set(state["holdings"]) == set(positions)
            and all(
                type(lot["qty"]) is int
                and type(lot["entry"]) is int
                and positions[name] == (lot["qty"], lot["entry"])
                for name, lot in state["holdings"].items()
            )
        )
    except (KeyError, TypeError, AttributeError):
        return False


def step(state, data, *, liquidate=False, times=None):
    times = date_times(data) if times is None else times
    i = state["index"]
    if liquidate and (
        state["status"] not in ("PAUSED", "KILLED") or not state["holdings"] or not reconcile(state)
    ):
        raise ValueError("Pause a reconciled paper account with open holdings first.")
    if i >= len(times) - 1 or (not liquidate and state["status"] != "RUNNING") or state["stale"]:
        raise ValueError("Replay unavailable. Check control state, time and feed.")
    now, later = times[i : i + 2]
    after = data["candles"][later]
    if now[:10] != later[:10]:
        if state["holdings"]:
            raise ValueError("Unresolved marks at session boundary")
        state["opening"] = state["equity"]
    key = state["key"] if state["news"] else state["key"].replace("event", "market")
    horizon = int(key.removeprefix("event").removeprefix("market"))
    candidates = {} if liquidate else plan_entries(state, data, now, key)
    # Act on the next close only. Liquidation times are scheduled at order creation.
    mark(state, after)
    for name, pos in sorted(state["holdings"].items()):
        if liquidate or i + 1 >= pos["exit"]:
            fill(state, name, "SELL", pos["qty"], after[name][3], later)
            mark(state, after)
    for name, (qty, rv) in candidates.items():
        if i + horizon >= len(times) or times[i + horizon][:10] != now[:10]:
            continue
        qty = min(qty, size(state, data, after, name, rv))
        if qty:
            fill(state, name, "BUY", qty, after[name][3], later, i + horizon, now)
            mark(state, after)
    if not reconcile(state):
        raise ValueError("Ledger mismatch")
    state["index"] = i + 1
    state["history"].append(state["equity"])
    if not liquidate:
        active_guards = guards(state)
        if (
            state["index"] == len(times) - 1
            or "DRAWDOWN" in active_guards
            or (
                not state["holdings"]
                and ("SESSION LOSS" in active_guards or "WEEKLY LOSS" in active_guards)
            )
        ):
            state["status"] = "PAUSED"


def command(state, data, action, params, *, times=None):
    times = date_times(data) if times is None else times
    if type(params.get("version")) is not int or params["version"] != state["version"]:
        raise ValueError("Account changed. Reload and retry.")
    if action in ("START", "RESUME"):
        expected = "PAUSED" if action == "START" else "KILLED"
        if state["status"] != expected or guards(state) or not reconcile(state):
            raise ValueError("Control or risk check failed")
        if state["index"] >= len(times) - 1:
            raise ValueError("Replay complete")
        state["status"] = "RUNNING"
    elif action == "PAUSE" and state["status"] == "RUNNING":
        state["status"] = "PAUSED"
    elif action == "KILL":
        state["status"] = "KILLED"
    elif action == "LIQUIDATE" and params.get("confirm") is True:
        step(state, data, liquidate=True, times=times)
    elif action == "STEP":
        step(state, data, times=times)
    elif action == "STALE":
        state["stale"] = not state["stale"]
        if state["status"] == "RUNNING":
            state["status"] = "PAUSED"
    elif action == "NEWS":
        state["news"] = not state["news"]
    elif (
        action == "CONFIG"
        and state["status"] == "PAUSED"
        and not state["fills"]
        and state["index"] == 15
    ):
        if (
            not isinstance(params.get("key"), str)
            or params["key"] not in data["runs"]
            or type(params.get("cost")) is not int
            or params["cost"] not in COSTS
        ):
            raise ValueError("Unknown simulation settings")
        state.update(key=params["key"], cost=int(params["cost"]))
    elif (
        action == "RESET"
        and (state["status"] == "PAUSED" or (state["status"] == "KILLED" and not state["stale"]))
        and params.get("confirm") is True
    ):
        if state["holdings"]:
            raise ValueError("Finish scheduled exits before starting another replay.")
        state = initial(state["key"], state["cost"]) | {"version": state["version"]}
    else:
        raise ValueError("Action unavailable in current state")
    state["version"] += 1
    state["messages"] = (
        state["messages"]
        + [
            dict(
                action=action,
                at=times[state["index"]],
                version=state["version"],
                status=state["status"],
            )
        ]
    )[-100:]
    return state


def backtest(data, key, cost):
    times = date_times(data)
    state = initial(key, cost)
    state["status"] = "RUNNING"
    while state["status"] == "RUNNING":
        step(state, data, times=times)
    return state

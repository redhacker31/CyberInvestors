import pytest

from apps.desktop.store import Store
from nifds.domain.paper import CAPITAL, backtest, date_times, fill, guards, initial, reconcile, step
from nifds.research.study import study


@pytest.fixture(scope="module")
def data():
    return study()


def test_simulation_costs_and_delay(data):
    times = date_times(data)
    state = backtest(data, "event15", 1)
    assert state["fills"] and not state["holdings"]
    assert state["fees"] > 0 and reconcile(state)
    for f in state["fills"]:
        if f["side"] == "BUY":
            assert times.index(f["at"]) == times.index(f["origin"]) + 1
            assert f["qty"] * f["price"] <= CAPITAL * 0.051
    assert backtest(data, "event15", 9)["fills"] == []
    assert state == backtest(data, "event15", 1)


def test_restarts_and_kill(tmp_path, data):
    path = tmp_path / "state.db"
    store = Store(path, data)

    def act(action, **kwargs):
        return store.act(dict(action=action, version=store.get()["version"], **kwargs))

    act("START")
    with pytest.raises(ValueError):
        store.act(dict(action="STEP", version=1))
    store = Store(path, data)
    assert store.get()["status"] == "PAUSED"
    act("CONFIG", key="event15", cost=1)
    act("START")
    for _ in range(134):
        if act("STEP")["holdings"]:
            break
    killed = act("KILL")
    assert killed["holdings"]
    store = Store(path, data)
    assert store.get() == killed
    for action in ["RESET", "STEP", "START", "PAUSE"]:
        with pytest.raises(ValueError):
            act(action, confirm=True)
    act("STALE")
    with pytest.raises(ValueError):
        act("RESUME")
    act("STALE")
    assert act("RESUME")["holdings"] == killed["holdings"]


def test_risk_and_inventory():
    state = initial(cost=1)
    fill(state, "SIM.A", "BUY", 10, 10000, "t")
    with pytest.raises(ValueError):
        fill(state, "SIM.A", "SELL", 11, 10000, "t")
    assert reconcile(state)
    state["cash"] += 1
    assert not reconcile(state)
    state["equity"] = 9_700_000
    assert len(guards(state)) == 3


def test_stale_blocks_step(data):
    state = initial()
    state.update(status="RUNNING", stale=True)
    with pytest.raises(ValueError):
        step(state, data)


def test_exposure_and_session_caps(data):
    from nifds.domain.paper import size

    a = initial()
    q = {k: [10000] * 5 for k in data["symbols"]}
    assert size(a, data, q, "SIM.A", 0.0) == 50
    q["SIM.A"][4] = 650
    assert size(a, data, q, "SIM.A", 0.0) == 6
    a["equity"] = a["opening"] * 99 // 100
    assert size(a, data, q, "SIM.A", 0.0) == 0
    a = initial()
    a["cash"] = 8_000_000
    assert size(a, data, q, "SIM.A", 0.0) == 0
    a = initial()
    a["cash"] = 9_000_000
    a["holdings"]["SIM.D"] = {"qty": 100}
    assert size(a, data, q, "SIM.A", 0.0) == 0


def test_decisions_reserve_sector_gross_and_cash():
    from nifds.domain.paper import plan_entries, size

    s = initial(cost=9)
    quotes = {f"SIM.{i}": [10000] * 5 for i in range(6)}
    data = dict(
        candles={"t": quotes},
        sectors=dict.fromkeys(quotes, "one"),
        frames={
            "t": {
                name: {"market5": dict(gross=0.04 - i / 1000, rv=0)}
                for i, name in enumerate(quotes)
            }
        },
    )
    orders = plan_entries(s, data, "t", "market5")
    assert list(orders) == ["SIM.0", "SIM.1"] and sum(n for n, _ in orders.values()) == 100
    assert s == initial(cost=9)
    data["sectors"] = {k: k for k in quotes}
    orders = plan_entries(s, data, "t", "market5")
    assert sum(n for n, _ in orders.values()) <= 200 and len(orders) <= 5
    assert size(s, data, quotes, "SIM.0", float("nan")) == 0
    with pytest.raises(ValueError):
        fill(s, "SIM.0", "BUY", 0.5, 10000, "t")


def test_reset_cannot_discard_open_positions(data):
    from nifds.domain.paper import command

    s = initial()
    fill(s, "SIM.A", "BUY", 1, 10000, "t")
    with pytest.raises(ValueError, match="scheduled exits"):
        command(s, data, "RESET", dict(version=1, confirm=True))
    assert reconcile(s)


def test_exact_partial_sale_and_duplicate_accounting():
    from nifds.research.liquidity import settle

    buy = dict(id="B", side="BUY", price=10000, filled=10, fee=100, delta=-100100)
    sell = dict(id="S", side="SELL", price=10100, filled=4, fee=50, delta=40350)
    assert settle([buy, buy, sell, sell], 10100) == dict(
        cash=9940250, shares=6, equity=10000850, realized=400, unrealized=600, fees=150
    )
    for events in [
        [sell],
        [buy, buy | {"fee": 150}],
        [buy | {"delta": 0}],
        [dict(sell, filled=0, delta=0)],
    ]:
        with pytest.raises(ValueError):
            settle(events, 10100)
    with pytest.raises(ValueError):
        settle([buy], None)


def test_quote_study_capacity_and_costs(data):
    q = data["quote_study"]
    assert [e["book"] for e in q["events"]] == ["Q300", "Q300"]
    assert [e["filled"] for e in q["events"]] == [4, 1]
    assert sum(e["cancelled"] for e in q["events"]) == 3
    assert q["totals"]["cash"] == CAPITAL - 50100
    assert q["totals"]["fees"] == 50
    assert q["sizing"] == dict(base=5, correlated=2, missing=0)


@pytest.mark.parametrize("change", ["price", "fee", "side", "entry", "qty", "delta", "cost"])
def test_recomputed_fill_detects_changed_components(change):
    s = initial(cost=1)
    fill(s, "SIM.A", "BUY", 7, 50001, "t")
    trade = s["fills"][0]
    if change == "entry":
        s["holdings"]["SIM.A"]["entry"] += 10
    elif change == "side":
        trade["side"] = "UNKNOWN"
    elif change == "cost":
        s["cost"] = 9
    else:
        trade[change] += 1
        if change == "fee":
            s["fees"] += 1
        elif change == "delta":
            s["cash"] += 1
        elif change == "qty":
            s["holdings"]["SIM.A"]["qty"] += 1
    assert not reconcile(s)


def test_complete_journal_covers_restarts_resets_and_missing_history(tmp_path, data):
    from deploy.paper_backup import inspect

    store = Store(tmp_path / "account.db", data)

    def act(action, **fields):
        return store.act(dict(action=action, version=store.get()["version"], **fields))

    act("START")
    store = Store(store.path, data)
    act("RESET", confirm=True)
    act("CONFIG", key="event15", cost=1)
    act("START")
    while not act("STEP")["fills"]:
        pass
    state = act("KILL")
    assert store.verify()["status"] == "KILLED"
    with store.transaction() as db:
        assert inspect(db) == state
        db.execute("DELETE FROM audit WHERE version=2")
        with pytest.raises(ValueError, match="journal"):
            inspect(db)
    with pytest.raises(ValueError, match="journal"):
        Store(store.path, data)
    assert store.get() == state


def test_verification_replays_every_checkpoint(tmp_path, data):
    import json

    store = Store(tmp_path / "temp.db", data)
    store.act(dict(action="START", version=1))
    store.act(dict(action="STEP", version=2))
    store.act(dict(action="PAUSE", version=3))
    with store.transaction() as db:
        earlier = json.loads(db.execute("SELECT payload FROM audit WHERE version=3").fetchone()[0])
        earlier["history"][0] += 1
        db.execute("UPDATE audit SET payload=? WHERE version=3", (json.dumps(earlier),))
    with pytest.raises(ValueError, match="version 3"):
        store.verify()
    with pytest.raises(ValueError, match="version 3"):
        Store(store.path, data)


def test_missing_account_cannot_silently_initialize(tmp_path, data):
    path = tmp_path / "account.db"
    app = Store(path, data)
    with app.transaction() as db:
        db.execute("DELETE FROM account")
    with pytest.raises(ValueError, match="one paper account"):
        Store(path, data)

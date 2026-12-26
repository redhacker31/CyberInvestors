"""Serialize each simulated clock change, its issues, journals, risk and audit together."""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from nifds.connectors.market import identity
from nifds.domain.forecast import Forecast
from nifds.domain.paper import CAPITAL, COSTS, backtest, command, date_times, initial, reconcile
from nifds.operations import audit
from nifds.research.protocol import canonical
from nifds.research.study import study

OWNER = identity("replay-owner")
POLICY = "sim-close-3"
LIMITS = dict(
    mode="synthetic",
    single=0.05,
    sector=0.1,
    gross=0.2,
    volume=0.01,
    session_loss=0.01,
    weekly_loss=0.02,
    peak_drawdown=0.03,
    correlation_mode="unavailable",
)


@lru_cache(maxsize=1)
def replay():
    data = study()
    data["tests"] = {k: {c: backtest(data, k, c) for c in COSTS} for k in data["runs"]}
    return data


def money(paise):
    return str((Decimal(paise) / 100).quantize(Decimal("0.01")))


def journal(db, aid, stamp, lines, fill=None):
    jid = uuid4()
    for i, (account, amount, instrument, qty) in enumerate(lines, 1):
        db.execute(
            """INSERT INTO nifds.paper_ledger VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (uuid4(), aid, jid, fill, instrument, stamp, account, money(amount), qty, i),
        )


def new_account(db, state):
    aid = uuid4()
    now = db.execute("SELECT now() t").fetchone()["t"]
    db.execute(
        """INSERT INTO nifds.paper_accounts (id,owner_id,risk_config,version,created_at,updated_at)
        VALUES (%s,%s,%s,%s,now(),now())""",
        (aid, OWNER, Jsonb(LIMITS), state["version"]),
    )
    journal(db, aid, now, [("CASH", CAPITAL, None, 0), ("EQUITY_CAPITAL", -CAPITAL, None, 0)])
    db.execute(
        """INSERT INTO nifds.replay VALUES(true,%s,%s)
        ON CONFLICT(singleton) DO UPDATE SET account_id=excluded.account_id,state=excluded.state""",
        (aid, Jsonb(state)),
    )
    return aid


def initialize(db):
    if not db.execute("SELECT 1 FROM nifds.replay").fetchone():
        db.execute(
            """INSERT INTO nifds.principals(id,display_name,roles,active)
            VALUES (%s,'System replay account',ARRAY['owner'],false) ON CONFLICT DO NOTHING""",
            (OWNER,),
        )
        new_account(db, initial())


def read(db, lock=False):
    row = db.execute(
        "SELECT account_id,state FROM nifds.replay" + (" FOR UPDATE" if lock else " FOR SHARE")  # noqa: S608
    ).fetchone()
    if not row:
        raise ValueError("Seed the simulation first.")
    return row["account_id"], row["state"]


def consistent(db, aid, s):
    # The policy marks at the execution close before debiting the current minute's fees.
    # Reconstruct that same high-water series from the net end-of-minute checkpoints.
    times = date_times(replay())[15 : s["index"] + 1]
    friction = defaultdict(int)
    for fill in s["fills"]:
        friction[fill["at"]] += fill["fee"]
    if not times or len(times) != len(s["history"]):
        return False
    peak = max(net + friction[at] for net, at in zip(s["history"], times, strict=True))
    if not reconcile(s) or s["peak"] != peak or s["history"][-1] != s["equity"]:
        return False
    control = db.execute(
        "SELECT version,control_state FROM nifds.paper_accounts WHERE id=%s", (aid,)
    ).fetchone()
    if control["version"] != s["version"] or control["control_state"] != s["status"]:
        return False
    cash = db.execute("SELECT cash FROM nifds.paper_cash WHERE account_id=%s", (aid,)).fetchone()
    pos = db.execute("SELECT * FROM nifds.paper_positions WHERE account_id=%s", (aid,)).fetchall()
    if (
        not cash
        or cash["cash"] * 100 != s["cash"]
        or {r["instrument_id"]: (r["quantity"], r["inventory_cost"] * 100) for r in pos}
        != {identity(n): (p["qty"], p["entry"] * p["qty"]) for n, p in s["holdings"].items()}
    ):
        return False
    if db.execute(
        """SELECT journal_id FROM nifds.paper_ledger WHERE account_id=%s GROUP BY journal_id
        HAVING sum(amount_inr)<>0 LIMIT 1""",
        (aid,),
    ).fetchone():
        return False
    totals = db.execute(
        """SELECT COALESCE(sum(amount_inr) FILTER (WHERE ledger_account='FEE_EXPENSE'),0)*100 fees,
        sum(amount_inr) FILTER (WHERE ledger_account='EQUITY_CAPITAL')*100 capital
        FROM nifds.paper_ledger WHERE account_id=%s""",
        (aid,),
    ).fetchone()
    if (
        totals["fees"] != s["fees"]
        or totals["capital"] != -CAPITAL
        or db.execute(
            """SELECT 1 FROM nifds.paper_ledger
      WHERE account_id=%s AND ledger_account='INVENTORY_COST' GROUP BY instrument_id
      HAVING sum(quantity_delta)=0 AND sum(amount_inr)<>0 LIMIT 1""",
            (aid,),
        ).fetchone()
    ):
        return False
    records = db.execute(
        """SELECT o.side,o.instrument_id,o.filled_quantity,o.quantity,o.status,f.price,f.fee,f.quantity actual,
        f.filled_at FROM nifds.paper_orders o LEFT JOIN nifds.paper_fills f ON o.id=f.order_id
        WHERE o.account_id=%s AND o.status NOT IN ('CANCELLED','EXPIRED','REJECTED')""",
        (aid,),
    ).fetchall()
    return (
        len(records) == len(s["fills"])
        and all(
            r["status"] == "FILLED" and r["actual"] == r["quantity"] == r["filled_quantity"]
            for r in records
        )
        and sorted(
            (
                r["side"],
                str(r["instrument_id"]),
                r["actual"],
                r["price"] * 100,
                r["fee"] * 100,
                r["filled_at"],
            )
            for r in records
        )
        == sorted(
            (
                f["side"],
                str(identity(f["symbol"])),
                f["qty"],
                f["price"],
                f["fee"],
                datetime.fromisoformat(f["at"]),
            )
            for f in s["fills"]
        )
    )


def stress(s, data):
    if s["stale"]:
        return None
    quotes = data["candles"][date_times(data)[s["index"]]]
    sectors = defaultdict(int)
    for name, pos in s["holdings"].items():
        sectors[data["sectors"][name]] += quotes[name][3] * pos["qty"]
    gross = sum(sectors.values())
    return dict(
        market_3pct=(gross * 3 + 50) // 100,
        sector_5pct=(max(sectors.values(), default=0) * 5 + 50) // 100,
        double_exit_cost=(gross * s["cost"] + 5000) // 10000,
    )


def persist(db, aid, s):
    db.execute(
        "UPDATE nifds.paper_accounts SET version=%s,control_state=%s,updated_at=clock_timestamp() WHERE id=%s",
        (s["version"], s["status"], aid),
    )
    db.execute("UPDATE nifds.replay SET state=%s WHERE account_id=%s", (Jsonb(s), aid))


def cancel_pending(db, aid):
    db.execute(
        """UPDATE nifds.paper_orders SET status='CANCELLED',version=version+1
        WHERE account_id=%s AND status IN ('ACCEPTED','CREATED','PARTIALLY_FILLED','CANCEL_REQUESTED')""",
        (aid,),
    )


def restart(db):
    aid, s = read(db, True)
    if s["status"] == "RUNNING":
        s.update(status="PAUSED", version=s["version"] + 1)
        cancel_pending(db, aid)
        persist(db, aid, s)
        audit(db, None, uuid4(), "RESTART_PAUSE", "paper", aid, dict(version=s["version"]))


def issuance(db, aid, state, data, key, name, at, r, qty):
    """Freeze the decision at the origin. The subsequent fill may only reduce its size."""
    stamp = datetime.fromisoformat(at)
    issued = stamp + timedelta(seconds=5)
    cutoff = datetime.fromisoformat(r["cutoff"])
    h = int(key.removeprefix("market").removeprefix("event"))
    inst = identity(name)
    model = data["runs"][key]
    mid = identity("desktop:" + model["model_hash"])
    db.execute(
        """INSERT INTO nifds.model_versions (id,name,deployment_scope,status,reference_kind,horizons_minutes,
        manifest_uri,manifest_sha256,training_cutoff,created_at) VALUES
        (%s,%s,'replay','CANDIDATE','CANDLE_CLOSE',%s,%s,%s,'2026-12-08T05:00:03Z',now()) ON CONFLICT DO NOTHING""",
        (mid, "Replay " + key, [h], "fixture:study/" + key, model["model_hash"]),
    )
    lineage = dict(
        market=r["snapshot"],
        event=r["event_version"],
        components=r["components"] if r.get("background_id") else None,
        background_id=r.get("background_id"),
        explanation_method=r.get("explanation_method"),
        bars=data["input_hash"],
        disclosures=data["event_hash"],
        model=model["model_hash"],
    )
    digest = canonical(lineage)
    snap = identity("snapshot:" + digest)
    db.execute(
        """INSERT INTO nifds.feature_snapshots(id,instrument_id,as_of,max_input_available_at,feature_version,
        payload_uri,payload_sha256,lineage) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
        (snap, inst, cutoff, cutoff, key, "fixture:study/" + digest, digest, Jsonb(lineage)),
    )
    uid, did, eid = uuid4(), uuid4(), uuid4()
    cost = state["cost"] / 10000
    decision = dict(
        id=did,
        account_id=aid,
        decision_at=issued,
        status="READY" if qty else "BLOCKED",
        action="ENTER_LONG" if qty else "WATCH",
        expected_net_return=r["gross"] - cost,
        estimated_round_trip_cost=cost,
        cost_components={
            "fees": cost * 4 / 9,
            "spread": cost * 3 / 9,
            "slippage": cost * 2 / 9,
            "impact": 0.0,
        },
        policy_version=POLICY,
        proposed_quantity=qty,
        reason_codes=[] if qty else ["EDGE_BELOW_COST" if r["gross"] <= cost else "RISK_LIMIT"],
    )
    e = dict(
        id=eid,
        source_id=snap,
        kind="FEATURE",
        role="CONTEXT",
        available_at=cutoff,
        observation="Synthetic replay feature snapshot " + digest,
        source_url=None,
    )
    price = money(data["candles"][at][name][3])
    fallback = not state["news"] and state["key"].startswith("event")
    reasons = ["SYNTHETIC_REPLAY"] + (["NEWS_OFFLINE"] if fallback else [])
    doc = Forecast(
        id=uid,
        instrument_id=inst,
        horizon_minutes=h,
        reference_kind="CANDLE_CLOSE",
        reference_at=stamp,
        reference_price=price,
        as_of=cutoff,
        issued_at=issued,
        target_at=stamp + timedelta(minutes=h),
        effective_remaining_seconds=h * 60 - 5,
        status="VALID",
        delivery_checked_at=issued,
        reason_codes=reasons,
        evidence=[e],
        decision=decision,
        prediction=dict(
            model_id=mid,
            snapshot_id=snap,
            calibration_version="temperature-residual-v1",
            fallback_used=fallback,
            probabilities=dict(zip(("up", "flat", "down"), r["p"], strict=True)),
            expected_return=r["gross"],
            neutral_band=r["band"],
            quantiles=dict(zip(("q10", "q50", "q90"), r["quantiles"], strict=True)),
        ),
    )
    payload = doc.model_dump(mode="json")
    db.execute(
        """INSERT INTO nifds.forecasts VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'CANDLE_CLOSE',%s,
        'VALID',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            uid,
            inst,
            mid,
            snap,
            cutoff,
            issued,
            stamp,
            doc.target_at,
            h,
            price,
            *r["p"],
            r["gross"],
            *r["quantiles"],
            r["band"],
            fallback,
            reasons,
            canonical(payload),
        ),
    )
    db.execute("INSERT INTO nifds.issue_documents VALUES (%s,%s)", (uid, Jsonb(payload)))
    db.execute(
        """INSERT INTO nifds.forecast_evidence(id,forecast_id,feature_snapshot_id,evidence_role,observation,available_at)
        VALUES (%s,%s,%s,'CONTEXT',%s,%s)""",
        (eid, uid, snap, e["observation"], cutoff),
    )
    db.execute(
        "INSERT INTO nifds.decisions VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            did,
            uid,
            aid,
            issued,
            POLICY,
            decision["status"],
            decision["action"],
            decision["expected_net_return"],
            Jsonb(decision["cost_components"]),
            Jsonb({"equity_paise": state["equity"]}),
            decision["reason_codes"],
            qty,
            canonical(payload["decision"]),
        ),
    )
    db.execute(
        "INSERT INTO nifds.risk_checks VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            uuid4(),
            aid,
            did,
            issued,
            POLICY,
            Jsonb(LIMITS),
            Jsonb({"shock_paise": stress(state, data)}),
            qty,
            decision["reason_codes"],
            not qty,
        ),
    )
    return str(did), str(uid)


def record_fill(db, aid, s, f, previous):
    name = f["symbol"]
    buy = f["side"] == "BUY"
    inst = identity(name)
    did = s["holdings"][name]["decision"] if buy else previous[name]["decision"]
    oid, fid = uuid4(), uuid4()
    end = datetime.fromisoformat(f["at"])
    submitted = (
        datetime.fromisoformat(f["origin"]) + timedelta(seconds=5)
        if buy
        else end - timedelta(seconds=55)
    )
    qty = f["qty"]
    db.execute(
        """INSERT INTO nifds.paper_orders(id,account_id,decision_id,instrument_id,side,order_type,quantity,
        filled_quantity,status,submitted_at,arrival_at,simulation_config_sha256)
        VALUES (%s,%s,%s,%s,%s,'IMMEDIATE',%s,%s,'FILLED',%s,%s,%s)""",
        (
            oid,
            aid,
            UUID(did),
            inst,
            f["side"],
            qty,
            qty,
            submitted,
            submitted + timedelta(milliseconds=250),
            canonical([POLICY, s["cost"], s["key"]]),
        ),
    )
    db.execute(
        """INSERT INTO nifds.paper_fills VALUES (%s,%s,%s,%s,%s,%s,%s,'TAKER',%s)""",
        (
            fid,
            oid,
            f["at"],
            qty,
            money(f["price"]),
            money(f["fee"]),
            end,
            Jsonb({"synthetic": True, "basis": "next-close"}),
        ),
    )
    cost = qty * (f["price"] if buy else -previous[name]["entry"])
    journal(
        db,
        aid,
        end,
        [
            ("CASH", f["delta"], None, 0),
            ("INVENTORY_COST", cost, inst, qty if buy else -qty),
            ("FEE_EXPENSE", f["fee"], None, 0),
            ("REALIZED_PNL", -f["delta"] - cost - f["fee"], None, 0),
        ],
        fid,
    )
    return dict(
        order=str(oid),
        fill=str(fid),
        decision=did,
        arrival_ms=250,
        submitted_to_fill_ms=int((end - submitted).total_seconds() * 1000),
    )


def apply(db, aid, s, action, params, actor, rid):
    from nifds.domain.paper import plan_entries

    data = replay()
    if action not in ("KILL", "PAUSE") and not consistent(db, aid, s):
        raise ValueError("Ledger does not reconcile.")
    traces = []
    n = len(s["fills"])
    previous = s["holdings"].copy()
    if action == "STEP":
        if s["status"] != "RUNNING" or s["stale"]:
            raise ValueError("Start a fresh replay first.")
        at = date_times(data)[s["index"]]
        key = s["key"] if s["news"] else s["key"].replace("event", "market")
        times = date_times(data)
        exit_at = s["index"] + int(key.removeprefix("event").removeprefix("market"))
        entries = (
            plan_entries(s, data, at, key)
            if exit_at < len(times) and times[exit_at][:10] == at[:10]
            else {}
        )
        decisions = {}
        s["issues"] = {}
        for name, signals in data["frames"].get(at, {}).items():
            if key in signals:
                r = signals[key]
                qty = entries.get(name, (0, None))[0]
                decisions[name], s["issues"][name] = issuance(
                    db, aid, s, data, key, name, at, r, qty
                )
    if action == "RESET" and s["holdings"]:
        raise ValueError("Finish scheduled exits before starting another replay.")
    s = command(s, data, action, params)
    if action == "RESET":
        aid = new_account(db, s)
    else:
        if action == "KILL":
            cancel_pending(db, aid)
        for f in s["fills"][n:]:
            if f["side"] == "BUY":
                s["holdings"][f["symbol"]]["decision"] = decisions[f["symbol"]]
            traces.append(record_fill(db, aid, s, f, previous))
        persist(db, aid, s)
    if action not in ("KILL", "PAUSE") and not consistent(db, aid, s):
        raise ValueError("Journal verification failed.")
    audit(
        db,
        actor,
        rid,
        "PAPER_" + action,
        "paper",
        aid,
        {
            "version": s["version"],
            "reason_sha256": canonical(params.get("reason", "")),
            "issues": s.get("issues", {}) if action == "STEP" else {},
            "executions": traces,
        },
    )
    return aid, s

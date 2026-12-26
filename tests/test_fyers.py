"""Read-only FYERS Standard. All data is generated and no session leaves the process."""

import json
import secrets
from contextlib import closing
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from apps.outlook.demo import CLOCK
from apps.terminal import engine
from checks.fyers_sample import ROWS, Sample, provider
from nifds.connectors import fyers as fy
from nifds.connectors.private import Unavailable

CLIENT = "UNITTEST-100"


def fake():
    return Sample(CLIENT, secrets.token_urlsafe())


def test_signin_rejects_wrong_state_origin_and_reuse(monkeypatch):
    login = fy.SignIn(CLIENT)
    link = urlsplit(login.link())
    assert link.hostname == "api-t1.fyers.in"
    query = parse_qs(link.query)
    assert query["redirect_uri"] == [fy.RETURN]
    correct = fy.RETURN + "?auth_code=test&state=" + query["state"][0]
    secret = secrets.token_urlsafe()
    calls = []

    def send(url, p):
        calls.append((url, p))
        return {"access_token": "accepted"}

    monkeypatch.setattr(fy, "request", send)
    for uri in [
        correct + "x",
        correct + "&state=extra",
        correct.replace("trade.fyers.in", "example.invalid"),
    ]:
        with pytest.raises(ValueError):
            login.exchange(secret, uri)
    assert not calls
    assert login.exchange(secret, correct) == "accepted"
    with pytest.raises(ValueError):
        login.exchange(secret, correct)
    assert len(calls) == 1 and calls[0][0] == fy.VALIDATE
    assert secret not in str(calls)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.invalid",
        "https://127.0.0.1/",
        "file:///tmp/test",
        fy.MASTER,
        fy.VALIDATE,
        fy.API + "/api/v3/orders",
    ],
)
def test_credentials_only_go_to_data_endpoints(url):
    with pytest.raises(ValueError):
        fy.request(url, {}, secrets.token_urlsafe())


def test_equity_catalog_and_mapping(monkeypatch):
    data = fake()
    monkeypatch.setattr(fy, "request", provider)
    assert fy.ticker(data.search("M&M")[0]["key"]) == "NSE:M&M-EQ"
    assert fy.ticker(data.search("Bank Nifty")[0]["key"]) == "NSE:NIFTYBANK-INDEX"
    assert fy.ticker(data.search("Nifty50")[0]["key"]) == "NSE:NIFTY50-INDEX"
    with pytest.raises(Unavailable):
        fy.ticker("NSE|A?name=x")
    with pytest.raises(Unavailable):
        fy.catalog(ROWS.splitlines()[-1])


def test_closed_candles_only_and_no_revisions():
    d = CLOCK.date()
    t = int(CLOCK.replace(second=0).timestamp())
    done = [t - 60, 41, 44, 40, 42, 1]
    current = [t, 40, 44, 40, 41, 1]

    def parse(rows):
        return fy.bars({"candles": rows}, d, d, False, CLOCK)

    assert parse([current, done, done]) == [(CLOCK.replace(second=0), 42)]
    assert fy.bars({"candles": [current]}, d, d, True, CLOCK) == []
    for bad in [
        [t - 60, 40, 44, 40, 43, 1],
        [t - 60, 41, 44, 40, 45, 1],
        [t - 61, 41, 44, 40, 43, 1],
        [t - 60, 41, 44, 40, float("nan"), 1],
    ]:
        with pytest.raises(Unavailable):
            parse([done, bad])


def test_budget_and_provider_denial(monkeypatch):
    def denied(*_args):
        raise Unavailable(fy.THROTTLE)

    monkeypatch.setattr(fy, "request", denied)
    source = fake()
    with pytest.raises(Unavailable, match="limit"):
        source.check()
    assert source.stopped and not source.auth
    with pytest.raises(Unavailable):
        source.check()
    assert len(source.calls) == 1


def test_login_switch_history_and_expiration(monkeypatch, tmp_path):
    monkeypatch.setattr(fy, "request", provider)
    monkeypatch.setattr(engine, "Fyers", Sample)
    monkeypatch.setattr(fy.time, "sleep", lambda _: None)
    with closing(
        engine.Workstation(tmp_path, tmp_path / "files", tmp_path / "paper.db")
    ) as service:
        gen = service.generation
        key = next(iter(fy.INDEX))
        with pytest.raises(Unavailable):
            service.run(
                "fyers-login",
                dict(client=CLIENT, token="invalid-" + secrets.token_urlsafe(), generation=gen),
            )
        assert service.mode == "demo"
        secret = secrets.token_urlsafe()
        setup = service.run(
            "fyers-login", dict(client=CLIENT, token=secret, generation=gen, journal=True)
        )
        assert secret not in json.dumps(setup) and not setup["demo"]
        gen = setup["generation"]
        assert service.run("fyers-stream", dict(generation=gen))["access"] == CLIENT + ":" + secret
        r = service.run("forecast", dict(key=key, generation=gen))
        assert len(r["rows"]) == 5 and all("signal" in row for row in r["rows"]) and r["fresh"]
        assert r["minutes"][-1][0] == CLOCK.replace(second=0).isoformat()
        assert len(r["journal"]) == 5
        previous = service.source
        previous.clock = lambda: CLOCK + timedelta(minutes=2)
        updated = service.run("forecast", dict(key=key, generation=gen))
        assert not updated["fresh"] and not updated["minutes"]
        assert all("signal" not in r for r in updated["rows"][:2])
        service.run("connect", dict(mode="demo", generation=gen))
        assert previous.stopped and not previous.auth
        with pytest.raises(ValueError):
            service.run("fyers-stream", dict(generation=service.generation))
    assert all(secret.encode() not in file.read_bytes() for file in tmp_path.rglob("*.sqlite3"))

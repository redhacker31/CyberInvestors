"""Real WebSocket transport on loopback. No provider token or network service needed."""

import ipaddress
import json
import ssl
import struct
import time
from datetime import UTC, datetime, timedelta
from threading import Event, Thread
from urllib.parse import urlsplit

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from websockets.sync.client import connect as websocket
from websockets.sync.server import serve as host

from apps.outlook import connect as setup
from apps.outlook.__main__ import serve
from deploy.check_desktop import request, stream_check
from nifds.connectors import stream
from nifds.connectors.outlook import INDEX, Provider
from nifds.connectors.private import IST, Unavailable

NIFTY, BANK = INDEX
KEY = "NSE_EQ|INE002A01018"
ADDRESS = "wss://price.upstox.com/market-data-feeder/v3/upstox-developer-api/feeds?requestId=unit&code=one-use"
TOKEN = "testing-only-credential"
NOW = 1800000000


def auth(uri):
    return json.dumps({"status": "success", "data": {"authorized_redirect_uri": uri}}).encode()


def varint(n):
    out = bytearray()
    while n > 127:
        out.append(128 | (n & 127))
        n >>= 7
    out.append(n)
    return bytes(out)


def record(kind, body):
    return bytes([kind * 8 + 2]) + varint(len(body)) + body


def frame(key, ts, ltp=100.5, age=0):
    # Independent wire encoding of documented FeedResponse, map entry, Feed and LTPC.
    ltpc = (
        b"\x09"
        + struct.pack("<d", ltp)
        + b"\x10"
        + varint((ts - age) * 1000 if age is not None else 0)
        + b"\x21"
        + struct.pack("<d", 100)
    )
    pair = record(1, key.encode()) + record(2, record(1, ltpc))
    return b"\x08\x01" + record(2, pair) + b"\x18" + varint(ts * 1000)


@pytest.mark.parametrize(
    "bad",
    [
        ADDRESS.replace("wss:", "ws:"),
        ADDRESS.replace("upstox.com/", "upstox.com.attacker.invalid/"),
        ADDRESS.replace("price.upstox.com", "user@price.upstox.com"),
        ADDRESS.replace("price.upstox.com", "price.upstox.com:80"),
        ADDRESS.replace("price.upstox.com", "localhost"),
        ADDRESS.split("?")[0],
        ADDRESS + "#tag",
    ],
)
def test_untrusted_stream_destination_is_never_used(bad):
    assert stream.authorized_url(auth(ADDRESS)) == ADDRESS
    with pytest.raises(Unavailable):
        stream.authorized_url(auth(bad))


def test_feed_age_identity_and_market_state():
    stream_check()
    tick = stream.decode(frame(KEY, NOW), {KEY}, NOW)[0][KEY]
    assert tick["price"] == 100.5 and tick["change"] == 0.5
    assert stream.decode(frame(NIFTY, NOW, age=None), {NIFTY}, NOW)[0][NIFTY]["stamp"] == "feed"
    for k in (
        frame(KEY, NOW, age=None),
        frame(KEY, NOW, age=11),
        frame(KEY, NOW + 4),
        frame(BANK, NOW),
        frame(KEY, NOW, float("inf")),
        frame(KEY, NOW - 11),
        frame(KEY, NOW, -1),
    ):
        assert stream.decode(k, {KEY}, NOW) == ({}, None)
    for status in [2, 3]:
        state = b"\x08\x02" + record(4, record(1, record(1, b"NSE_EQ") + b"\x10" + varint(status)))
        assert stream.decode(state, {KEY}, NOW) == ({}, status == 2)
    with pytest.raises(ValueError):
        stream.decode(b"x" * (stream.LIMIT + 1), {KEY}, NOW)
    with pytest.raises(ValueError):
        stream.decode("text", {KEY}, NOW)


def tls_pair(path):
    # Temporary loopback-only certificate. The client must validate its hostname.
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    today = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(today - timedelta(minutes=1))
        .not_valid_after(today + timedelta(minutes=10))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    crt = path / "cert.pem"
    pem = path / "key.pem"
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    client = ssl.create_default_context(cafile=str(crt))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(crt, pem)
    return server, client


def until(fn, seconds=7):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = fn()
        if value:
            return value
        time.sleep(0.06)
    raise AssertionError("No fresh quote within timeout")


def test_tls_loopback_stream_reconnect_and_expiry(tmp_path):
    server_tls, client_tls = tls_pair(tmp_path)
    packets = []
    disconnect = Event()

    def exchange(socket):
        raw = socket.recv(timeout=3)
        assert type(raw) is bytes
        data = json.loads(raw)
        packets.append(data)
        assert data["method"] == "sub"
        assert set(data["data"]["instrumentKeys"]) == {NIFTY, BANK, KEY}
        assert data["data"]["mode"] == "ltpc"
        socket.send(frame(KEY, NOW, 100.5 if len(packets) == 1 else 101))
        if len(packets) == 1:
            disconnect.wait(timeout=3)
            return
        socket.send(frame(KEY, NOW - 1, 1))
        for raw in socket:
            packets.append(json.loads(raw))

    with host(exchange, "127.0.0.1", 0, ssl=server_tls) as server:
        port = server.socket.getsockname()[1]
        t = Thread(target=server.serve_forever, daemon=True)
        t.start()
        called = []
        p = Provider(TOKEN)
        p.clock = lambda: datetime.fromtimestamp(NOW, IST)

        def authorize(path):
            called.append(path)
            return auth(ADDRESS + str(len(called))), p.clock()

        p._read = authorize

        def local(uri):
            assert uri == ADDRESS + str(len(called))
            return websocket(
                f"wss://127.0.0.1:{port}/test", ssl=client_tls, proxy=None, close_timeout=1
            )

        quotes = stream.LiveQuotes(p, local)

        def live():
            return quotes.view([NIFTY, BANK, KEY], True)

        try:
            assert until(lambda: live()["ticks"].get(KEY))["price"] == 100.5
            disconnect.set()
            assert until(lambda: live()["ticks"].get(KEY, {}).get("price") == 101)
            assert called == [stream.AUTH, stream.AUTH]
            assert live()["retries"] == 1
            assert "one-use" not in json.dumps(live()) and TOKEN not in json.dumps(live())
            p.clock = lambda: datetime.fromtimestamp(NOW + 11, IST)
            assert live()["ticks"] == {}
            assert quotes.view([KEY], False)["state"] == "closed"
            p.stopped = True
            assert live() == dict(state="stopped", ticks={})
        finally:
            disconnect.set()
            quotes.close()
            server.shutdown()
            t.join(timeout=2)


def test_unverified_market_and_demo_cannot_open_stream(monkeypatch):
    from apps.outlook.demo import Demo

    for source in (Demo(), Provider(TOKEN)):
        with serve(source) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                u = urlsplit(server.address)
                h = {"X-Session": u.fragment, "Origin": "http://" + u.netloc}
                b = json.dumps(dict(keys=[NIFTY])).encode()
                request(u.port, "/quotes", "POST", body=b, expected=403)
                result = request(u.port, "/quotes", "POST", h, b, 400 if source.demo else 200)
                if not source.demo:
                    assert json.loads(result) == {"ticks": {}, "state": "checking", "market": None}
                    request(u.port, "/quotes", "POST", h, b'{"keys":["bogus"]}', 422)
            finally:
                server.shutdown()
                worker.join()


def test_remember_token_is_profile_only_and_explicit(tmp_path, monkeypatch, capsys):
    # The real Windows encryption test runs in the packaged on-PC self-check.
    path = tmp_path / "test.dpapi"
    monkeypatch.setattr(setup, "vault_path", lambda: path)
    monkeypatch.setattr(setup.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(setup.getpass, "getpass", lambda _: TOKEN)
    monkeypatch.setattr(Provider, "market", lambda self: "NORMAL_OPEN")
    holder = {}

    def protect(data, decrypt=False):
        if decrypt:
            return holder[data]
        holder[b"mocked"] = data
        return b"mocked"

    monkeypatch.setattr(setup, "protect", protect)
    answers = iter(["YES", "", "YES", "SAVE", "FORGET"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert setup.connect() and not path.exists()
    assert setup.connect() and path.exists() and TOKEN.encode() not in path.read_bytes()
    assert setup.connect()._token == TOKEN
    setup.forget()
    assert not path.exists() and TOKEN not in capsys.readouterr().out


def test_rejected_token_not_saved(tmp_path, monkeypatch, capsys):
    path = tmp_path / "test.dpapi"
    monkeypatch.setattr(setup, "vault_path", lambda: path)
    monkeypatch.setattr(setup.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(setup.getpass, "getpass", lambda _: TOKEN)

    def denied(self):
        raise Unavailable("Access denied.")

    monkeypatch.setattr(Provider, "market", denied)
    answers = iter(["YES", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert setup.connect() is None and not path.exists()
    assert TOKEN not in capsys.readouterr().out

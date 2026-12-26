import json
import re
from http.client import HTTPConnection
from threading import Thread

import pytest

from apps.desktop.__main__ import serve
from apps.desktop.store import AlreadyOpen, exclusive_session


def test_desktop_round_trip(tmp_path):
    with serve(tmp_path / "paper.sqlite3") as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host = f"127.0.0.1:{server.server_port}"

            def send(method, url, body=None, headers=None):
                c = HTTPConnection(host, timeout=10)
                try:
                    c.request(method, url, json.dumps(body) if body else None, headers or {})
                    response = c.getresponse()
                    return response.status, response.read()
                finally:
                    c.close()

            status, html = send("GET", "/")
            assert status == 200
            token = re.search(rb'name="session" content="([a-f0-9]+)"', html)[1].decode()
            assert send("GET", "/style.css")[0] == send("GET", "/app.js")[0] == 200
            assert send("GET", "/account", headers={"Host": "other.test"})[0] == 403
            data = json.loads(send("GET", "/study")[1])
            assert data["synthetic"] and len(data["runs"]) == 4
            body = {"action": "START", "version": 1}
            headers = {
                "Origin": "http://" + host,
                "Content-Type": "application/json",
                "X-Session": token,
            }
            assert send("POST", "/control", body)[0] == 403
            assert (
                send("POST", "/control", body, headers | {"Origin": "https://other.test"})[0] == 403
            )
            assert send("POST", "/control", body, headers)[0] == 200
            assert send("POST", "/control", body, headers)[0] == 409
            assert send("GET", "/verify-ledger", headers={"Host": "other.test"})[0] == 403
            assert json.loads(send("GET", "/verify-ledger")[1]) == dict(
                verified=True, actions=1, version=2, status="RUNNING", fills=0
            )
            with pytest.raises(AlreadyOpen), serve(tmp_path / "paper.sqlite3"):
                pytest.fail("Duplicate server admitted")
            assert json.loads(send("GET", "/account")[1])["status"] == "RUNNING"
        finally:
            server.shutdown()
            thread.join()


def test_release_session_after_crash(tmp_path):
    import subprocess
    import sys

    path = tmp_path / "account with spaces.sqlite3"
    child = subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            "import os,sys; from apps.desktop.store import exclusive_session\n"
            "with exclusive_session(sys.argv[1]): os._exit(27)",
            str(path),
        ],
        timeout=10,
    )
    assert child.returncode == 27
    with exclusive_session(path), exclusive_session(tmp_path / "other.sqlite3"):
        with pytest.raises(AlreadyOpen), exclusive_session(path):
            pytest.fail("Guard not held")


@pytest.mark.parametrize(
    "encoding,compressed",
    [
        ("gzip", True),
        ("GZip, br", True),
        ("gzip;q=0.0, *;q=1", False),
        ("gzip;q=0.4", True),
        ("identity", False),
        ("*", True),
        ("gzip;q=invalid", False),
        (None, False),
    ],
)
def test_study_response_negotiation(encoding, compressed):
    import gzip

    from nifds.transport import StudyResponse

    data = dict(synthetic=True, rows=list(range(5000)))
    fixture = StudyResponse(data)
    body, headers = fixture.respond(encoding)
    assert headers["Vary"] == "Accept-Encoding"
    if compressed:
        assert headers["Content-Encoding"] == "gzip" and len(body) < len(fixture.raw)
        body = gzip.decompress(body)
    else:
        assert "Content-Encoding" not in headers
    assert json.loads(body) == data

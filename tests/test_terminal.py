"""Disposable, loopback-only coverage for the single-window terminal."""

import json
from contextlib import closing, contextmanager
from threading import Thread
from urllib.parse import urlsplit

import pytest

from apps.terminal.__main__ import serve, team
from apps.terminal.engine import Workstation
from deploy.check_desktop import request


@contextmanager
def start(base):
    with (
        closing(Workstation(base, base / "export", base / "paper.sqlite3")) as engine,
        serve(engine) as http,
    ):
        t = Thread(target=http.serve_forever, daemon=True)
        t.start()
        url = urlsplit(http.address)
        headers = {"X-Session": url.fragment, "Origin": "http://" + url.netloc}

        def call(name, status=200, raw=None, **params):
            body = raw if raw is not None else json.dumps(params).encode()
            return json.loads(
                request(url.port, "/api/" + name, "POST", headers, body, expected=status)
            )

        try:
            yield call, url
        finally:
            http.shutdown()
            t.join(timeout=3)


def test_all_views_share_only_the_active_source(tmp_path):
    with start(tmp_path) as (post, url):
        for path in (
            "/",
            "/?shared",
            "/terminal.css",
            "/charts.js",
            "/workspace.js",
            "/app.js",
            "/shared.js",
            "/mark.svg",
        ):
            assert url.fragment.encode() not in request(url.port, path)
        request(url.port, "/api/setup", "POST", body=b"{}", expected=403)
        request(url.port, "/api/setup", "GET", expected=404)
        request(
            url.port,
            "/api/setup",
            "POST",
            {"X-Session": url.fragment, "Origin": "https://example.invalid"},
            body=b"{}",
            expected=403,
        )
        setup = post("setup")
        idx = setup["watch"][0]["key"]
        gen = setup["generation"]
        r = post("forecast", key=idx, generation=gen)
        assert r["demo"] and len(r["rows"]) == 5 and all("percent" in v for v in r["rows"])
        assert r["minutes"][-1][1] == post("prices", generation=gen)["items"][0]["last"]
        item = post("search", generation=gen, query="SBIN")["matches"][0]
        post("watch", generation=gen, add=True, key=item["key"])
        post("watch", 422, generation=gen, key=idx, add=False)
        new = post("connect", mode="folder", journal=True, generation=gen)
        assert new["journal"] and not new["demo"] and len(new["watch"]) == 2
        post("forecast", 422, generation=gen, key=idx)
        empty = post("forecast", generation=new["generation"], key=idx)
        assert (
            not empty["minutes"]
            and not empty["daily"]
            and all("reason" in v for v in empty["rows"])
        )
        assert not (tmp_path / "paper.sqlite3").exists()
    with start(tmp_path) as (post, _):
        assert item["key"] in [x["key"] for x in post("setup")["watch"]]


def test_desk_and_stopped_replay(tmp_path):
    with start(tmp_path) as (post, _):
        raw = b"SYMBOL,SERIES,DATE1,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY\nABC,EQ,01-Jan-2025,40,60,30,55,4500\n"
        s = post("daily", raw=raw)
        assert s["data"]["daily"]["securities"][0]["symbol"] == "ABC"
        post("daily", 422, raw=b"bad header")
        paper = post("account")
        assert paper["status"] == "PAUSED" and not paper["holdings"]
        study = post("study")
        assert study["synthetic"] and "ABC" not in study["symbols"]
        post("control", action="KILL", version=paper["version"])
        post("control", 422, action="START", version=paper["version"])
        assert post("verify-ledger")["status"] == "KILLED"
        post("purge", raw=b"")
        assert post("account")["status"] == "KILLED"


@pytest.mark.parametrize(
    "path",
    [
        "https://example.invalid",
        "/admin",
        "//other",
        "/v2/system/status/other",
        "/terminal/advance",
    ],
)
def test_shared_backend_limits_paths(path):
    with pytest.raises(ValueError):
        team(dict(path=path, method="GET", authorization="Bearer example-only-token"))

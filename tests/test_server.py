import json
import os
import sys
import threading
import urllib.request
from http.server import HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))
sys.path.insert(0, os.path.join(ROOT, "api", "_palgate"))

import pytest  # noqa: E402

import core  # noqa: E402
import mcp as endpoint  # noqa: E402

SECRET = "s" * 40
ENV = {
    "MCP_SECRET": SECRET,
    "PALGATE_PHONE": "972501234567",
    "PALGATE_SESSION_TOKEN": "00" * 16,
    "PALGATE_TOKEN_TYPE": "2",
    "PALGATE_DEVICE_ID": "ABC123:2",
}


@pytest.fixture(autouse=True)
def _reset():
    core._reset_cooldown_for_tests()


def cfg(**over):
    return core.Config.from_env({**ENV, **over})


def call(config, http_get=None):
    return core.handle_message(config, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": "open_gate", "arguments": {}}}, http_get)


def test_device_id_with_output():
    c = cfg()
    assert (c.device_id, c.output_num) == ("ABC123", 2)
    assert cfg(PALGATE_OUTPUT_NUM="3").output_num == 3


def test_config_rejects_short_secret_and_missing():
    with pytest.raises(core.ConfigError):
        cfg(MCP_SECRET="short")
    with pytest.raises(core.ConfigError):
        core.Config.from_env({"MCP_SECRET": SECRET})


def test_dry_run_needs_no_palgate_credentials():
    c = core.Config.from_env({"MCP_SECRET": SECRET, "PALGATE_DEVICE_ID": "X", "DRY_RUN": "1"})
    r = call(c, http_get=lambda *a: pytest.fail("must not call PalGate"))
    assert r["result"]["isError"] is False and "Dry run" in r["result"]["content"][0]["text"]


def test_initialize_and_list():
    c = cfg()
    r = core.handle_message(c, {"jsonrpc": "2.0", "id": 0, "method": "initialize",
                                "params": {"protocolVersion": "2025-06-18"}})
    assert r["result"]["protocolVersion"] == "2025-06-18"
    assert r["result"]["capabilities"] == {"tools": {}}
    assert core.handle_message(c, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    tools = core.handle_message(c, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    assert [t["name"] for t in tools] == ["open_gate"]


def test_open_gate_calls_palgate_with_token():
    seen = {}

    def fake_get(url, headers):
        seen["url"], seen["headers"] = url, headers
        return {"err": False, "status": "ok", "msg": "Gate opened: true"}

    r = call(cfg(), fake_get)
    assert r["result"] == {"content": [{"type": "text", "text": "The gate is opening."}], "isError": False}
    assert seen["url"].endswith("device/ABC123/open-gate?openBy=100&outputNum=2")
    assert len(seen["headers"]["X-Bt-Token"]) > 10


def test_palgate_refusal_and_network_error_are_errors():
    r = call(cfg(), lambda u, h: {"err": True, "status": "failed", "msg": "device error"})
    assert r["result"]["isError"] is True
    core._reset_cooldown_for_tests()

    def boom(u, h):
        raise TimeoutError

    r = call(cfg(), boom)
    assert r["result"]["isError"] is True and "not opened" in r["result"]["content"][0]["text"]


def test_cooldown():
    ok = lambda u, h: {"err": False, "status": "ok"}  # noqa: E731
    assert call(cfg(), ok)["result"]["isError"] is False
    assert call(cfg(), ok)["result"]["isError"] is True


def test_logs_never_contain_secrets(capsys):
    call(cfg(), lambda u, h: {"err": False, "status": "ok"})
    out = capsys.readouterr().out
    assert SECRET not in out and "972501234567" not in out and "X-Bt" not in out


# --- HTTP layer --------------------------------------------------------------


@pytest.fixture
def server(monkeypatch):
    for k, v in {**ENV, "DRY_RUN": "1"}.items():
        monkeypatch.setenv(k, v)
    srv = HTTPServer(("127.0.0.1", 0), endpoint.handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def post(url, body, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Accept": "application/json, text/event-stream", **(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        return e.code, None


def test_http_auth(server):
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert post(f"{server}/mcp/wrong-secret", msg)[0] == 404
    assert post(f"{server}/api/mcp", msg)[0] == 404
    assert post(f"{server}/mcp/{SECRET}", msg)[0] == 200
    assert post(f"{server}/api/mcp", msg, {"Authorization": f"Bearer {SECRET}"})[0] == 200


def test_http_full_flow(server):
    url = f"{server}/mcp/{SECRET}"
    s, r = post(url, {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
    assert s == 200 and r["result"]["serverInfo"]["name"] == "palgate-gate"
    assert post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}) == (202, None)
    s, r = post(url, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "open_gate"}})
    assert s == 200 and "Dry run" in r["result"]["content"][0]["text"]


# --- Several users -----------------------------------------------------------

GUEST = "g" * 40


def test_each_user_has_own_secret_and_label(capsys):
    c = cfg(MCP_SECRET_GUEST=GUEST)
    assert core.secret_matches(c, SECRET) == "owner"
    assert core.secret_matches(c, GUEST) == "guest"
    assert core.secret_matches(c, "x" * 40) is None
    core.call_open_gate(c, lambda u, h: {"err": False, "status": "ok"}, user="guest")
    out = capsys.readouterr().out
    assert '"user": "guest"' in out and GUEST not in out


def test_user_secrets_must_be_long_and_distinct():
    with pytest.raises(core.ConfigError):
        cfg(MCP_SECRET_GUEST="short")
    with pytest.raises(core.ConfigError):
        cfg(MCP_SECRET_GUEST=SECRET)


def test_http_guest_secret(server, monkeypatch):
    monkeypatch.setenv("MCP_SECRET_GUEST", GUEST)
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert post(f"{server}/mcp/{GUEST}", msg)[0] == 200
    monkeypatch.delenv("MCP_SECRET_GUEST")
    assert post(f"{server}/mcp/{GUEST}", msg)[0] == 404


def test_each_request_is_logged_with_user(capsys):
    c = cfg()
    core.handle_message(c, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, user="guest")
    lines = [json.loads(l) for l in capsys.readouterr().out.splitlines()]
    assert {"event": "mcp.request", "user": "guest", "method": "tools/list"} in lines

"""Minimal MCP (Streamable HTTP, JSON responses) server with one tool: open_gate.

Stdlib only, so cold starts stay short. The HTTP layer lives in api/mcp.py.
"""

from __future__ import annotations

import hmac
import json
import os
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from pylgate import generate_token
from pylgate.types import TokenType

PALGATE_BASE_URL = "https://api1.pal-es.com/v1/bt/"
PALGATE_USER_AGENT = "okhttp/4.9.3"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "palgate-gate", "version": "0.1.0"}
MIN_SECRET_LENGTH = 32
COOLDOWN_SECONDS = 5.0

OPEN_GATE_TOOL = {
    "name": "open_gate",
    "title": "Open the gate",
    "description": (
        "Opens the user's home gate (PalGate). Call this only when the user explicitly asks "
        "to open the gate right now. Takes no arguments."
    ),
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
}


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    secrets: tuple[tuple[str, str], ...]  # (user label, secret); MCP_SECRET is "owner", MCP_SECRET_<NAME> is "<name>"
    phone_number: int
    session_token: bytes
    token_type: TokenType
    device_id: str
    output_num: int
    dry_run: bool

    @staticmethod
    def from_env(env: dict[str, str] | None = None) -> "Config":
        env = dict(os.environ if env is None else env)
        missing = [k for k in ("MCP_SECRET", "PALGATE_DEVICE_ID") if not env.get(k)]
        dry_run = env.get("DRY_RUN", "").lower() in ("1", "true", "yes")
        if not dry_run:
            missing += [k for k in ("PALGATE_PHONE", "PALGATE_SESSION_TOKEN", "PALGATE_TOKEN_TYPE") if not env.get(k)]
        if missing:
            raise ConfigError(f"missing environment variables: {', '.join(missing)}")
        secrets = [("owner", env["MCP_SECRET"])] + sorted(
            (k[len("MCP_SECRET_"):].lower(), v) for k, v in env.items() if k.startswith("MCP_SECRET_") and v
        )
        for label, value in secrets:
            if len(value) < MIN_SECRET_LENGTH:
                raise ConfigError(f"secret for '{label}' must be at least {MIN_SECRET_LENGTH} characters")
        if len({v for _, v in secrets}) != len(secrets):
            raise ConfigError("each user needs a different secret")
        # PalGate's list gives some gates as "<id>:<output>"; PALGATE_OUTPUT_NUM overrides the output.
        device_id, _, output_from_id = env["PALGATE_DEVICE_ID"].strip().partition(":")
        try:
            return Config(
                secrets=tuple(secrets),
                phone_number=int(env.get("PALGATE_PHONE") or 0),
                session_token=bytes.fromhex(env.get("PALGATE_SESSION_TOKEN") or ""),
                token_type=TokenType(int(env.get("PALGATE_TOKEN_TYPE") or 1)),
                device_id=device_id,
                output_num=int(env.get("PALGATE_OUTPUT_NUM") or output_from_id or 1),
                dry_run=dry_run,
            )
        except ValueError as exc:
            raise ConfigError(f"invalid environment variable value: {type(exc).__name__}") from None


def secret_matches(config: Config, presented: str | None) -> str | None:
    """Returns the user label whose secret matches, else None. Checks every secret (no early exit)."""
    if not presented:
        return None
    found = None
    for label, value in config.secrets:
        if hmac.compare_digest(presented.encode(), value.encode()):
            found = label
    return found


def log(event: str, **fields: Any) -> None:
    """One JSON line per event. Never pass secrets or tokens here."""
    print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)


# --- PalGate -----------------------------------------------------------------


def palgate_open(config: Config, http_get: Callable[[str, dict[str, str]], dict] | None = None) -> dict:
    """Send the open command. Returns PalGate's JSON response."""
    http_get = http_get or _http_get_json
    token = generate_token(config.session_token, config.phone_number, config.token_type)
    device = config.device_id
    url = f"{PALGATE_BASE_URL}device/{device}/open-gate?openBy=100&outputNum={config.output_num}"
    return http_get(url, {"User-Agent": PALGATE_USER_AGENT, "X-Bt-Token": token})


def _http_get_json(url: str, headers: dict[str, str]) -> dict:
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode() or "{}") | {"_http_status": exc.code}
        except ValueError:
            return {"err": True, "msg": f"HTTP {exc.code}", "_http_status": exc.code}


# --- Rate limit (per warm instance; the secret is the real gate) -------------

_last_open = 0.0
_lock = threading.Lock()


def _take_cooldown(now: float) -> float:
    """Returns 0 if allowed, else seconds left."""
    global _last_open
    with _lock:
        left = COOLDOWN_SECONDS - (now - _last_open)
        if left > 0:
            return left
        _last_open = now
        return 0.0


def _reset_cooldown_for_tests() -> None:
    global _last_open
    _last_open = 0.0


# --- MCP JSON-RPC ------------------------------------------------------------


def _ok(req_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _tool_text(text: str, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def call_open_gate(config: Config, http_get=None, now: float | None = None, user: str = "owner") -> dict:
    wait = _take_cooldown(time.time() if now is None else now)
    if wait:
        log("open_gate.cooldown", user=user, seconds_left=round(wait, 1))
        return _tool_text(f"The gate was opened a moment ago. Try again in {wait:.0f} seconds.", True)
    started = time.monotonic()
    if config.dry_run:
        log("open_gate.dry_run", user=user)
        return _tool_text("Dry run: the gate would have been opened now.")
    try:
        resp = palgate_open(config, http_get)
    except Exception as exc:  # network errors, timeouts
        log("open_gate.error", user=user, error=type(exc).__name__, ms=int((time.monotonic() - started) * 1000))
        return _tool_text("Could not reach PalGate. The gate was not opened.", True)
    ms = int((time.monotonic() - started) * 1000)
    ok = not resp.get("err") and resp.get("status") == "ok"
    log("open_gate.result", user=user, ok=ok, msg=str(resp.get("msg", ""))[:100], ms=ms)
    if ok:
        return _tool_text("The gate is opening.")
    return _tool_text(f"PalGate refused the request: {str(resp.get('msg', 'unknown error'))[:100]}", True)


def handle_message(config: Config, msg: Any, http_get=None, user: str = "owner") -> dict | None:
    """Handle one JSON-RPC message. Returns a response, or None for notifications."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        return _err(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
    method, req_id = msg["method"], msg.get("id")
    # One line per request, so the logs show whether a user's Grok connects and calls the tool,
    # or only lists tools (a model can claim the gate opened without ever calling open_gate).
    log("mcp.request", user=user, method=str(method)[:60])
    if "id" not in msg:
        return None  # notification, e.g. notifications/initialized
    if method == "initialize":
        asked = (msg.get("params") or {}).get("protocolVersion")
        version = asked if asked in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
        return _ok(req_id, {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO})
    if method == "ping":
        return _ok(req_id, {})
    if method == "tools/list":
        return _ok(req_id, {"tools": [OPEN_GATE_TOOL]})
    if method == "tools/call":
        name = (msg.get("params") or {}).get("name")
        if name != "open_gate":
            return _err(req_id, -32602, f"Unknown tool: {name}")
        return _ok(req_id, call_open_gate(config, http_get, user=user))
    return _err(req_id, -32601, f"Method not found: {method}")


def handle_body(config: Config, body: bytes, http_get=None, user: str = "owner") -> tuple[int, dict | list | None]:
    """Returns (http_status, json_body_or_None)."""
    try:
        payload = json.loads(body or b"null")
    except ValueError:
        return 400, _err(None, -32700, "Parse error")
    if isinstance(payload, list):
        out = [r for r in (handle_message(config, m, http_get, user) for m in payload) if r is not None]
        return (200, out) if out else (202, None)
    resp = handle_message(config, payload, http_get, user)
    return (200, resp) if resp is not None else (202, None)

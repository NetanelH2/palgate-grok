"""Vercel Python function: the MCP endpoint.

URL for Grok:  https://<project>.vercel.app/mcp/<MCP_SECRET>
Each user has a secret: MCP_SECRET (owner) or MCP_SECRET_<NAME>.
The secret may also be sent as "Authorization: Bearer <secret>".
"""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_palgate"))

from core import Config, ConfigError, handle_body, log, secret_matches  # noqa: E402

MAX_BODY_BYTES = 64 * 1024


def presented_secret(path: str, headers) -> str | None:
    auth = headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    parts = [p for p in urlsplit(path).path.split("/") if p]
    if len(parts) >= 2 and parts[-2] == "mcp":
        return parts[-1]
    return None


class handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body=None, extra_headers=None):
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        if body is None:
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = json.dumps(body).encode()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _config_or_reply(self):
        try:
            config = Config.from_env()
        except ConfigError as exc:
            log("config.error", error=str(exc))
            self._send(500, {"error": "server not configured"})
            return None
        user = secret_matches(config, presented_secret(self.path, self.headers))
        if user is None:
            log("auth.denied", method=self.command)
            self._send(404, {"error": "not found"})
            return None
        return config, user

    def do_POST(self):
        found = self._config_or_reply()
        if found is None:
            return
        config, user = found
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY_BYTES:
            self._send(413, {"error": "body too large"})
            return
        status, body = handle_body(config, self.rfile.read(length), user=user)
        self._send(status, body)

    def do_GET(self):
        # No server-initiated stream: the spec allows 405 here.
        if self._config_or_reply() is not None:
            self._send(405, {"error": "use POST"}, {"Allow": "POST"})

    def do_DELETE(self):
        if self._config_or_reply() is not None:
            self._send(405, {"error": "no sessions"}, {"Allow": "POST"})

    def log_message(self, *args):  # keep the default access log out: the URL holds the secret
        pass

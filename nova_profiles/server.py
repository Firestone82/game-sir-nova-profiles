"""Serves the window's page and requests, to this computer only."""
import json
import logging
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import core

ACTIONS = ("status", "fields", "refresh", "switch", "undo", "profile", "create", "update",
           "delete", "windows", "icons", "theme", "browse")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, session, browse=lambda: None):
        super().__init__(("127.0.0.1", 0), Handler)
        self.session, self.token = session, secrets.token_urlsafe(24)
        self.browse = browse

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}/#{self.token}"


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for name, value in (("Content-Type", f"{kind}; charset=utf-8"),
                            ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                            ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _local(self):   # blocks DNS rebinding from websites
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self._local() or self.path != "/":
            return self._send(404, {"error": "Not found"})
        page = (core.RESOURCES / "ui.html").read_bytes()
        if theme := self.server.session.saved_theme():   # before the first paint
            page = page.replace(b"<html", f'<html data-theme="{theme}"'.encode(), 1)
        self._send(200, page, "text/html")

    def do_POST(self):
        token, action = self.headers.get("X-Token", ""), self.path.removeprefix("/api/")
        length = int(self.headers.get("Content-Length") or 0)
        if not self._local() or length > 1_000_000 \
                or not secrets.compare_digest(token.encode(), self.server.token.encode()):
            return self._send(403, {"error": "Forbidden"})
        raw = self.rfile.read(length)
        if action not in ACTIONS:
            return self._send(404, {"error": "Not found"})
        try:
            if action == "browse":
                return self._send(200, self.server.browse())
            self._send(200, getattr(self.server.session, action)(json.loads(raw or b"{}")))
        except core.NovaError as error:
            text = str(error)
            self._send(400, {"error": text[:1].upper() + text[1:]})
        except Exception:
            logging.exception("%s failed", action)
            self._send(500, {"error": "Something went wrong. Details are in nova.log."})

    def log_message(self, *_):
        pass

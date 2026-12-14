"""Loopback-only read-only HTTP adapter for trusted local registry providers."""
import json
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer

from .registry import registry_snapshot

PATH = "/api/extensions/services"


def create_server(provider: Callable[[], list[dict]], port: int = 0) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != PATH:
                self.send_error(404)
                return
            try:
                payload = json.dumps(registry_snapshot(provider())).encode("utf-8")
            except Exception:
                self.send_error(503, "Registry unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            pass

    return HTTPServer(("127.0.0.1", port), Handler)

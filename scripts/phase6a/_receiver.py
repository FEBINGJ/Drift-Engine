"""A tiny stand-in for the client's own system: it receives Lock requests and checks their signature the way a real
receiver should (with the shared secret). Used by the demo."""
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from backend.app.core.security import verify_signature


class LockReceiver:
    def __init__(self, port, secret_getter):
        self.requests = []          # (payload dict, signature_valid)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                valid = verify_signature(secret_getter(), self.headers.get("X-Drift-Timestamp", ""), body,
                                         self.headers.get("X-Drift-Signature", ""))
                try:
                    payload = json.loads(body)
                except ValueError:
                    payload = {}
                outer.requests.append((payload, valid))
                self.send_response(200 if valid else 401)
                self.end_headers()

            def log_message(self, *args):
                pass

        class Server(HTTPServer):
            # Windows: SO_REUSEADDR would let another program share the port, so use the exclusive option instead.
            # Elsewhere SO_REUSEADDR is the safe default (it only skips the short wait after a previous run).
            allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

            def server_bind(self):
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):    # Windows: no second listener on the same port
                    self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                super().server_bind()

        self.server = Server(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{port}/lock"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

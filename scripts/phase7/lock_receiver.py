"""A stand-in for a client's own system, for trying the Lock button.

It listens for the Lock request that Drift Mining sends, checks the signature with the shared secret, and prints what it
received. It never locks anything: it only shows that the request arrived and was genuine.

    python scripts/phase7/lock_receiver.py                 (listens on http://127.0.0.1:9100/lock)
    python scripts/phase7/lock_receiver.py --port 9200

Then, in the dashboard: Settings -> Lock address -> http://127.0.0.1:9100/lock -> Save. The secret appears once: paste it
here when this script asks for it (or press Enter to skip the signature check).
"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from backend.app.core.security import verify_signature


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=9100)
    port = ap.parse_args().port
    secret = input("Callback secret from the Settings page (Enter to skip the signature check): ").strip()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            try:
                payload = json.loads(body)
            except ValueError:
                payload = {}
            if secret:
                ok = verify_signature(secret, self.headers.get("X-Drift-Timestamp", ""), body, self.headers.get("X-Drift-Signature", ""))
                verdict = "signature OK" if ok else "SIGNATURE WRONG (would be refused by a real receiver)"
            else:
                verdict = "signature not checked"
            print(f"Lock request for user {payload.get('user_id')} (alert {payload.get('alert_id')}, risk {payload.get('risk')}): {verdict}.")
            self.send_response(200 if (not secret or ok) else 401)
            self.end_headers()
            self.wfile.write(b"received")

        def log_message(self, *args):  # keep the terminal to the lines above
            pass

    print(f"Listening on http://127.0.0.1:{port}/lock. Stop with Ctrl+C.")
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()

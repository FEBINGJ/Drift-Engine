"""Request size limit that counts the bytes as they arrive (a Content-Length header alone can be missing or false)."""
from __future__ import annotations

import json


class _TooBig(Exception):
    pass


class BodyLimitMiddleware:
    """Pure ASGI middleware. Limits: logins 64 KB, JSON 16 MB, file uploads `upload_bytes` (plus a little for the envelope)."""

    def __init__(self, app, upload_bytes: int, json_bytes: int = 16 * 1024 * 1024, auth_bytes: int = 64 * 1024):
        self.app, self.upload_bytes, self.json_bytes, self.auth_bytes = app, upload_bytes + 65_536, json_bytes, auth_bytes

    def _limit(self, scope) -> int:
        path = scope.get("path", "")
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        ctype = headers.get(b"content-type", b"").decode("latin-1").lower()
        if path.startswith("/auth/"):
            return self.auth_bytes
        return self.upload_bytes if ctype.startswith("multipart/") else self.json_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = self._limit(scope)
        declared = {k.lower(): v for k, v in scope.get("headers", [])}.get(b"content-length", b"")
        started = False
        exceeded = False

        async def refuse():
            body = json.dumps({"detail": f"The request is larger than the allowed {limit // 1024 // 1024 or 1} MB "
                                         f"(logins: 64 KB)."}).encode()
            await send({"type": "http.response.start", "status": 413,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})

        if declared.isdigit() and int(declared) > limit:
            return await refuse()
        total = 0

        async def counting_receive():
            nonlocal total, exceeded
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > limit:
                    exceeded = True
                    raise _TooBig()
            return message

        async def tracking_send(message):
            nonlocal started
            if exceeded:               # whatever the app made of the cut-off body (a 400, say) is replaced by the 413
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except _TooBig:
            pass
        except Exception:
            if not exceeded:
                raise
        if exceeded and not started:
            await refuse()

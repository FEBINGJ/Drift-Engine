"""The Lock callback: a signed request from the platform to the client's own system.

The engine and this platform never lock an account themselves. When an admin chooses Lock, the platform sends this
request to the address the organisation configured, and the organisation's own system decides how to act on it
(disable the account, end sessions ...).

Request: POST <callback url>, JSON body, headers
    X-Drift-Event      lock_requested
    X-Drift-Delivery   lock-<alert id>   (the same id on every retry, so the receiver can ignore a repeat)
    X-Drift-Timestamp  seconds since 1970
    X-Drift-Signature  sha256=<HMAC-SHA256 of "<timestamp>.<body>" with the organisation's callback secret>
A 2xx answer counts as delivered. A network error or 5xx is retried a little; a 4xx is not.
"""
from __future__ import annotations

import ipaddress
import json
import socket
import time
from typing import Optional, Tuple
from urllib.parse import urlsplit

import httpx

from backend.app.core.config import Settings
from backend.app.core.db import utcnow
from backend.app.core.security import sign_payload
from backend.app.models import Alert, Organisation


_ALWAYS_BLOCKED = [ipaddress.ip_network(n) for n in
                   ("169.254.0.0/16", "100.64.0.0/10", "0.0.0.0/8", "fd00:ec2::/32", "fe80::/10", "224.0.0.0/4", "ff00::/8")]


def validate_callback_url(url: str, allow_private: bool) -> str:
    """The cleaned URL, or ValueError saying what is wrong. Checked when it is saved and again when it is used."""
    url = (url or "").strip()
    if len(url) > 500 or any(ord(c) < 33 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in url):
        raise ValueError("the callback address must be at most 500 characters, with no spaces or control characters")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("the callback address must be a full http:// or https:// URL")
    if parts.username or parts.password:
        raise ValueError("the callback address must not contain a user name or password")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80),
                                   type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ValueError(f"cannot find the host '{parts.hostname}'") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped                       # ::ffff:169.254.169.254 is the metadata address in disguise
        if ip.is_link_local or ip.is_unspecified or ip.is_multicast or any(ip in net for net in _ALWAYS_BLOCKED):
            raise ValueError("the callback address points to a link-local, cloud-metadata or special address, "
                             "which is never allowed")
        if not allow_private and not ip.is_global:
            raise ValueError("the callback address points to a private or local address, which this server does not allow")
    return url


def build_payload(alert: Alert, org: Organisation, requested_by: str, user_email: Optional[str]) -> dict:
    return {"event": "lock_requested", "delivery_id": f"lock-{alert.id}", "alert_id": alert.id, "org_id": org.org_id,
            "user_id": alert.user_id, "user_email": user_email, "date": alert.date.isoformat(), "risk": alert.risk,
            "requested_by": requested_by, "requested_at": utcnow().isoformat()}


def send_lock_request(org: Organisation, alert: Alert, requested_by: str, user_email: Optional[str],
                      settings: Settings) -> Tuple[bool, str]:
    """(delivered, short description of what happened). Never raises for a delivery problem."""
    if not org.lock_callback_url or not org.lock_callback_secret:
        return False, "no callback address is configured"
    try:
        url = validate_callback_url(org.lock_callback_url, settings.allow_private_callbacks)
    except ValueError as exc:
        return False, str(exc)
    body = json.dumps(build_payload(alert, org, requested_by, user_email), separators=(",", ":"), sort_keys=True).encode()
    delays = list(settings.callback_retry_delays)
    detail = "not sent"
    for attempt in range(len(delays) + 1):
        stamp = str(int(time.time()))
        headers = {"Content-Type": "application/json", "User-Agent": "drift-mining/0.1", "X-Drift-Event": "lock_requested",
                   "X-Drift-Delivery": f"lock-{alert.id}", "X-Drift-Timestamp": stamp,
                   "X-Drift-Signature": sign_payload(org.lock_callback_secret, stamp, body)}
        try:
            with httpx.Client(timeout=settings.callback_timeout_seconds, follow_redirects=False) as client:
                with client.stream("POST", url, content=body, headers=headers) as resp:   # the answer body is never read
                    code = resp.status_code
            if 200 <= code < 300:
                return True, f"the receiver answered HTTP {code}"
            detail = f"the receiver answered HTTP {code}"
            if code < 500:  # the receiver understood and refused: sending again will not help
                return False, detail
        except Exception as exc:                      # any failure is a failed delivery, never an error for the admin
            detail = f"could not reach the receiver ({type(exc).__name__})"
        if attempt < len(delays):
            time.sleep(delays[attempt])
    return False, detail + f" after {len(delays) + 1} attempts"

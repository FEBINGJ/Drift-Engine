"""Passwords, login tokens, API keys and webhook signatures. Standard library plus PyJWT, nothing home-made.

- Passwords: PBKDF2-HMAC-SHA256 with a random salt, stored as "pbkdf2_sha256$iterations$salt$hash".
- Login token: a signed JWT (HS256) that carries the admin id and a token version; the admin row is re-read on every request,
  so disabling an admin or changing a password takes effect at once.
- API key (one per organisation, used by the client's system to send events): random, shown once, only its SHA-256 is stored.
- Webhook signature: HMAC-SHA256 over "timestamp.body" with a per-organisation secret.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

import jwt

ALGORITHM = "HS256"
API_KEY_PREFIX = "dm"
MIN_PASSWORD_LENGTH = 10


class PasswordTooWeak(ValueError):
    pass


def check_password_rules(password: str, email: str = "") -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordTooWeak(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > 200:
        raise PasswordTooWeak("password is too long (200 characters at most)")
    if len(set(password)) < 4:
        raise PasswordTooWeak("password is too repetitive")
    if email and password.lower() == email.lower():
        raise PasswordTooWeak("password must not be the e-mail address")


def hash_password(password: str, iterations: int = 600_000) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(iterations, base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iters, salt_b64, hash_b64 = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(hash_b64)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iters))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


# a valid hash of a random password, checked when the e-mail is unknown so that "no such user" takes as long as "wrong password"
DUMMY_HASH = hash_password(secrets.token_urlsafe(16), iterations=1000)   # fallback; the app builds one with the real iteration count


def make_token(secret: str, admin_id: int, token_version: int, minutes: int, now: Optional[datetime] = None) -> Tuple[str, int]:
    now = now or datetime.now(timezone.utc)
    payload = {"sub": str(admin_id), "ver": token_version, "iat": int(now.timestamp()),
               "exp": int((now + timedelta(minutes=minutes)).timestamp())}
    return jwt.encode(payload, secret, algorithm=ALGORITHM), minutes * 60


def decode_token(secret: str, token: str) -> Optional[dict]:
    """The token's claims, or None if it is invalid, expired or signed with another key."""
    try:
        claims = jwt.decode(token, secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub", "ver"]})
        int(claims["sub"]), int(claims["ver"])
        return claims
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        return None


def new_api_key() -> Tuple[str, str, str]:
    """(full key, prefix, sha256 hash). The full key is shown once; only prefix and hash are stored."""
    prefix = secrets.token_hex(4)
    key = f"{API_KEY_PREFIX}_{prefix}_{secrets.token_urlsafe(32)}"
    return key, prefix, hash_api_key(key)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def split_api_key(key: str) -> Optional[str]:
    """The prefix of a well-formed key, else None."""
    parts = key.split("_", 2)
    if len(parts) != 3 or parts[0] != API_KEY_PREFIX or len(parts[1]) != 8 or len(parts[2]) < 20:
        return None
    return parts[1]


def new_callback_secret() -> str:
    return secrets.token_urlsafe(32)


def sign_payload(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode("utf-8"), timestamp.encode("ascii") + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def verify_signature(secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    """What the receiving system runs. Included here so the demo's mock receiver and the tests use the real check."""
    return hmac.compare_digest(sign_payload(secret, timestamp, body), signature or "")

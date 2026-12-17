"""Password hashing and signed-cookie sessions (standard library only)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

_ITERATIONS = 180_000
SESSION_TTL = 60 * 60 * 24 * 14  # 14 days
COOKIE_NAME = "kangan_session"


def _secret() -> bytes:
    value = os.environ.get("KANGAN_SECRET_KEY")
    if not value:
        # Development fallback so the app boots without provisioning a secret.
        value = "kangan-modem-development-secret-change-me"
    return value.encode("utf-8")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode(), _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or stored.count("$") != 3:
        return False
    algorithm, iterations, salt, digest = stored.split("$")
    if algorithm != "pbkdf2_sha256":
        return False
    try:
        rounds = int(iterations)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode(), rounds)
    return hmac.compare_digest(candidate.hex(), digest)


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def sign_session(payload: dict) -> str:
    body = dict(payload)
    body["exp"] = int(time.time()) + SESSION_TTL
    raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    encoded = _b64encode(raw)
    signature = hmac.new(_secret(), encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64encode(signature)}"


def read_session(token: str | None) -> dict | None:
    if not token or token.count(".") != 1:
        return None
    encoded, signature = token.split(".")
    expected = hmac.new(_secret(), encoded.encode("ascii"), hashlib.sha256).digest()
    try:
        provided = _b64decode(signature)
    except (ValueError, TypeError):
        return None
    if not hmac.compare_digest(provided, expected):
        return None
    try:
        payload = json.loads(_b64decode(encoded))
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return payload


def new_csrf_token() -> str:
    return secrets.token_urlsafe(24)


def make_order_code() -> str:
    return "KM-" + secrets.token_hex(3).upper()

"""Signed cookies, password hashing and CSRF helpers (standard library only)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

SECRET = (
    os.environ.get("KANGAN_SECRET_KEY")
    or os.environ.get("SECRET_KEY")
    or "kangan-modem-development-secret"
).encode()

SESSION_COOKIE = "km_session"
CART_COOKIE = "km_cart"
FAV_COOKIE = "km_fav"
COMPARE_COOKIE = "km_compare"
CSRF_COOKIE = "km_csrf"
ORDERS_COOKIE = "km_orders"

SESSION_MAX_AGE = 60 * 60 * 24 * 30
COOKIE_MAX_AGE = 60 * 60 * 24 * 180


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _sign(body: str) -> str:
    return _b64e(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())


def dumps(payload: dict, *, max_age: int | None = None) -> str:
    data = dict(payload)
    if max_age is not None:
        data["_exp"] = int(time.time()) + max_age
    body = _b64e(json.dumps(data, separators=(",", ":")).encode())
    return f"{body}.{_sign(body)}"


def loads(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    body, signature = token.rsplit(".", 1)
    if not hmac.compare_digest(signature, _sign(body)):
        return None
    try:
        data = json.loads(_b64d(body))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    expires = data.get("_exp")
    if expires and int(expires) < time.time():
        return None
    return data


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${_b64e(salt)}${_b64e(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        computed = hashlib.scrypt(
            password.encode(),
            salt=_b64d(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(_b64d(digest)),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(_b64e(computed), digest)


def new_csrf_token() -> str:
    return secrets.token_urlsafe(24)


def valid_csrf(request, token: str | None = None) -> bool:
    expected = request.cookies.get(CSRF_COOKIE)
    given = token or request.headers.get("x-csrf") or request.query_params.get("csrf")
    return bool(expected and given and hmac.compare_digest(str(expected), str(given)))

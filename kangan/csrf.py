"""Double-submit CSRF protection shared by every form handler."""

from __future__ import annotations

import hmac

from fastapi import HTTPException, Request


def verify_csrf(request: Request, token: str | None) -> None:
    """Reject a POST whose form token does not match the visitor's CSRF cookie."""
    if not getattr(request.state, "csrf_existing", False):
        # The visitor had no cookie yet, so there is nothing to compare against.
        return
    expected = getattr(request.state, "csrf_token", "")
    if not token or not hmac.compare_digest(str(token), str(expected)):
        raise HTTPException(status_code=403, detail="توکن امنیتی فرم معتبر نیست.")

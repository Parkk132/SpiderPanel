"""Shared Jinja environment and page context.

Kept apart from :mod:`kangan.app` so routers can import it without a circular
import (the app imports the routers, and the routers need the template engine).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.templating import Jinja2Templates

from kangan import content, repo
from kangan.formatting import (
    jalali_date,
    jalali_long,
    money,
    order_status_label,
    stock_label,
    to_persian,
    toman,
)

BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = BASE_DIR / "templates"

templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
templates.env.filters["toman"] = toman
templates.env.filters["money"] = money
templates.env.filters["fa"] = to_persian
templates.env.filters["jdate"] = jalali_date
templates.env.filters["jlong"] = jalali_long
templates.env.filters["stock_label"] = stock_label
templates.env.filters["order_status_label"] = order_status_label
templates.env.globals["UNKNOWN_SPEC"] = content.UNKNOWN_SPEC
templates.env.globals["PROVINCES"] = content.PROVINCES
templates.env.globals["SOCIAL_FIELDS"] = content.SOCIAL_FIELDS


def build_context(request: Request, **extra: Any) -> dict[str, Any]:
    settings = repo.get_settings()
    phone = settings.get("support_phone", "")
    whatsapp = settings.get("whatsapp_number", "").strip()
    user = getattr(request.state, "user", None)
    context: dict[str, Any] = {
        "request": request,
        "settings": settings,
        "brand_name": settings.get("brand_name") or content.BRAND_NAME,
        "brand_tagline": settings.get("brand_tagline") or content.BRAND_TAGLINE,
        "nav_links": content.NAV_LINKS,
        "categories": repo.list_categories(),
        "current_user": user,
        "is_admin": bool(user and user.get("role") == "admin"),
        "support_phone_display": to_persian(phone),
        "support_phone_raw": phone,
        "whatsapp_link": f"https://wa.me/{whatsapp}" if whatsapp else "",
        "csrf_token": getattr(request.state, "csrf_token", ""),
        "canonical_path": request.url.path,
    }
    context.update(extra)
    return context

"""FastAPI application for the Kangan Modem storefront."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.base import BaseHTTPMiddleware

from kangan import content, repo
from kangan.db import init_db
from kangan.formatting import (
    jalali_date,
    jalali_long,
    money,
    order_status_label,
    stock_label,
    to_persian,
    toman,
)
from kangan.routes_account import router as account_router
from kangan.routes_admin import router as admin_router
from kangan.routes_api import router as api_router
from kangan.routes_store import router as store_router
from kangan.security import COOKIE_NAME, new_csrf_token, read_session

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATE_DIR = BASE_DIR / "templates"

CSRF_COOKIE = "kangan_csrf"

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


class SessionMiddleware(BaseHTTPMiddleware):
    """Attaches the signed-in user and a double-submit CSRF token to each request."""

    async def dispatch(self, request: Request, call_next):
        request.state.user = None
        payload = read_session(request.cookies.get(COOKIE_NAME))
        if payload and payload.get("uid"):
            try:
                request.state.user = repo.get_user(int(payload["uid"]))
            except (TypeError, ValueError):
                request.state.user = None
        csrf = request.cookies.get(CSRF_COOKIE)
        request.state.csrf_existing = bool(csrf)
        request.state.csrf_token = csrf or new_csrf_token()
        response = await call_next(request)
        if not csrf:
            response.set_cookie(
                CSRF_COOKIE,
                request.state.csrf_token,
                max_age=60 * 60 * 24 * 30,
                samesite="lax",
                httponly=True,
            )
        return response


app = FastAPI(
    title="کنگان مودم",
    description="فروشگاه تخصصی مودم سیم‌کارتی 4G و 5G و تجهیزات شبکه",
    docs_url=None,
    redoc_url=None,
)

app.add_middleware(SessionMiddleware)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(store_router)
app.include_router(account_router)
app.include_router(api_router)
app.include_router(admin_router)


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.exception_handler(404)
async def not_found(request: Request, exc) -> HTMLResponse:
    return templates.TemplateResponse(
        "404.html",
        build_context(request, page_title="صفحه پیدا نشد"),
        status_code=404,
    )


@app.exception_handler(403)
async def forbidden(request: Request, exc) -> HTMLResponse:
    detail = getattr(exc, "detail", "دسترسی به این بخش مجاز نیست.")
    return templates.TemplateResponse(
        "403.html",
        build_context(request, page_title="دسترسی غیرمجاز", detail=detail),
        status_code=403,
    )


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> RedirectResponse:
    return RedirectResponse("/static/img/brand/favicon.svg")

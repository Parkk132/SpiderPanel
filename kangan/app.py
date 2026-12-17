"""FastAPI application for the Kangan Modem storefront."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from kangan import repo
from kangan.db import init_db
from kangan.routes_account import router as account_router
from kangan.routes_admin import router as admin_router
from kangan.routes_api import router as api_router
from kangan.routes_store import router as store_router
from kangan.security import COOKIE_NAME, new_csrf_token, read_session
from kangan.web import build_context, templates

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

CSRF_COOKIE = "kangan_csrf"

__all__ = ["app", "build_context", "templates"]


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

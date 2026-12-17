"""Application factory: static files, CSRF cookie, health check and routers."""

from __future__ import annotations

import re

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import db as store_db
from .admin import router as admin_router
from .main import router as public_router
from .security import COOKIE_MAX_AGE, CSRF_COOKIE, new_csrf_token
from .web import STATIC_DIR, AdminRequired

app = FastAPI(title="کنگان مودم", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


@app.middleware("http")
async def ensure_csrf_cookie(request, call_next):
    # Issue the token before rendering so the first page a visitor sees already
    # carries a form token that matches the cookie set on the same response.
    token = request.cookies.get(CSRF_COOKIE)
    if not token:
        token = new_csrf_token()
        request.state.csrf_token = token
    response = await call_next(request)
    if not request.cookies.get(CSRF_COOKIE):
        response.set_cookie(
            CSRF_COOKIE,
            token,
            max_age=COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            path="/",
        )
    return response


@app.exception_handler(AdminRequired)
def admin_required(request, exc):
    return RedirectResponse("/admin/login?err=login-required", status_code=303)


@app.on_event("startup")
def startup() -> None:
    store_db.init_db()
    store_db.ensure_admin()


@app.get("/healthz")
def healthz():
    with store_db.db() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/uploads/{name}")
def uploaded_file(name: str):
    if not SAFE_NAME.match(name):
        raise HTTPException(status_code=404)
    path = store_db.UPLOAD_DIR / name
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path)


app.include_router(public_router)
app.include_router(admin_router)

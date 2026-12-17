"""Cart, checkout, order tracking and customer account routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from kangan import repo
from kangan.web import build_context, templates
from kangan.csrf import verify_csrf
from kangan.formatting import digits_to_ascii
from kangan.security import (
    COOKIE_NAME,
    SESSION_TTL,
    hash_password,
    sign_session,
    verify_password,
)


router = APIRouter()

PAYMENT_METHODS = {
    "cod": "پرداخت هنگام تحویل / هماهنگی تلفنی",
    "transfer": "کارت به کارت پس از تأیید سفارش",
}


def _current_user(request: Request) -> dict[str, Any] | None:
    return getattr(request.state, "user", None)


def _login_redirect(next_url: str = "/account") -> RedirectResponse:
    return RedirectResponse(f"/login?next={next_url}", status_code=303)


def _set_session(response: RedirectResponse, user: dict[str, Any]) -> RedirectResponse:
    token = sign_session({"uid": user["id"], "role": user["role"]})
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_TTL,
        httponly=True,
        samesite="lax",
    )
    return response


def _parse_items(raw: str) -> list[dict[str, Any]]:
    """Rebuild cart lines from the database so prices can never be tampered with."""
    try:
        payload = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(payload, list):
        return []
    quantities: dict[str, int] = {}
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        slug = str(entry.get("slug", "")).strip()
        try:
            quantity = int(entry.get("quantity", 0))
        except (TypeError, ValueError):
            continue
        if not slug or quantity <= 0:
            continue
        quantities[slug] = min(quantities.get(slug, 0) + quantity, 10)

    items: list[dict[str, Any]] = []
    for slug, quantity in quantities.items():
        product = repo.get_product(slug)
        if not product:
            continue
        items.append(
            {
                "product_id": product["id"],
                "name": product["name"],
                "slug": slug,
                "image": product["image"],
                "price": product["price"],
                "quantity": quantity,
            }
        )
    return items


# --------------------------------------------------------------------- cart ---
@router.get("/cart", response_class=HTMLResponse)
def cart_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "cart.html",
        build_context(request, page_title="سبد خرید | کنگان مودم", body_class="page-cart"),
    )


@router.get("/favorites", response_class=HTMLResponse)
def favorites_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "favorites.html",
        build_context(
            request, page_title="علاقه‌مندی‌ها | کنگان مودم", body_class="page-favorites"
        ),
    )


# ----------------------------------------------------------------- checkout ---
@router.get("/checkout", response_class=HTMLResponse)
def checkout_page(request: Request) -> HTMLResponse:
    user = _current_user(request)
    settings = repo.get_settings()
    shipping_cost = int(settings.get("shipping_cost") or 0)
    return templates.TemplateResponse(
        "checkout.html",
        build_context(
            request,
            page_title="تکمیل سفارش | کنگان مودم",
            payment_methods=PAYMENT_METHODS,
            shipping_cost=shipping_cost,
            prefill=user or {},
            body_class="page-checkout",
        ),
    )


@router.post("/checkout")
async def checkout_submit(request: Request):
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))

    items = _parse_items(str(form.get("items", "")))
    if not items:
        return RedirectResponse("/cart?empty=1", status_code=303)

    full_name = str(form.get("full_name", "")).strip()
    phone = digits_to_ascii(str(form.get("phone", ""))).strip()
    address = str(form.get("address", "")).strip()
    if len(full_name) < 3 or len(phone) < 10 or len(address) < 10:
        return RedirectResponse("/checkout?invalid=1", status_code=303)

    payment_method = str(form.get("payment_method", "cod"))
    if payment_method not in PAYMENT_METHODS:
        payment_method = "cod"

    settings = repo.get_settings()
    shipping_cost = int(settings.get("shipping_cost") or 0)

    subtotal = sum(item["price"] * item["quantity"] for item in items)
    coupon_code = str(form.get("coupon_code", "")).strip().upper()
    discount = 0
    if coupon_code:
        coupon = repo.find_coupon(coupon_code)
        if coupon:
            discount = repo.coupon_discount(coupon, subtotal)
        else:
            coupon_code = ""

    user = _current_user(request)
    order = repo.create_order(
        items=items,
        customer={
            "full_name": full_name,
            "phone": phone,
            "email": str(form.get("email", "")).strip(),
            "province": str(form.get("province", "")).strip(),
            "city": str(form.get("city", "")).strip(),
            "address": address,
            "postal_code": digits_to_ascii(str(form.get("postal_code", ""))).strip(),
            "note": str(form.get("note", "")).strip(),
        },
        payment_method=payment_method,
        coupon_code=coupon_code,
        discount=discount,
        shipping_cost=shipping_cost,
        user_id=user["id"] if user else None,
    )
    return RedirectResponse(f"/order/{order['code']}", status_code=303)


@router.get("/order/{code}", response_class=HTMLResponse)
def order_page(request: Request, code: str) -> HTMLResponse:
    order = repo.get_order(code)
    if not order:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        "order_success.html",
        build_context(
            request,
            page_title=f"سفارش {order['code']} | کنگان مودم",
            order=order,
            payment_methods=PAYMENT_METHODS,
            body_class="page-order",
        ),
    )


@router.get("/track", response_class=HTMLResponse)
def track_page(request: Request, code: str = "") -> HTMLResponse:
    order = repo.get_order(code) if code.strip() else None
    return templates.TemplateResponse(
        "track.html",
        build_context(
            request,
            page_title="پیگیری سفارش | کنگان مودم",
            order=order,
            searched=bool(code.strip()),
            code_value=code,
            body_class="page-track",
        ),
    )


# ------------------------------------------------------------- auth & account ---
@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/account", error: str = "") -> HTMLResponse:
    if _current_user(request):
        return RedirectResponse("/account", status_code=303)
    return templates.TemplateResponse(
        "login.html",
        build_context(
            request,
            page_title="ورود به حساب کاربری | کنگان مودم",
            next_url=next,
            error=error,
            body_class="page-auth",
        ),
    )


@router.post("/login")
def login_submit(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    next: str = Form("/account"),
    csrf_token: str = Form(""),
):
    verify_csrf(request, csrf_token)
    user = repo.find_user(email)
    if not user or not verify_password(password, user["password_hash"]):
        return RedirectResponse("/login?error=1", status_code=303)
    target = next if next.startswith("/") else "/account"
    return _set_session(RedirectResponse(target, status_code=303), user)


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request, error: str = "") -> HTMLResponse:
    if _current_user(request):
        return RedirectResponse("/account", status_code=303)
    return templates.TemplateResponse(
        "register.html",
        build_context(
            request,
            page_title="ساخت حساب کاربری | کنگان مودم",
            error=error,
            body_class="page-auth",
        ),
    )


@router.post("/register")
def register_submit(
    request: Request,
    full_name: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    password: str = Form(""),
    csrf_token: str = Form(""),
):
    verify_csrf(request, csrf_token)
    email = email.strip().lower()
    if "@" not in email or len(password) < 6 or len(full_name.strip()) < 3:
        return RedirectResponse("/register?error=1", status_code=303)
    if repo.find_user(email):
        return RedirectResponse("/register?error=2", status_code=303)
    from kangan.db import execute

    user_id = execute(
        "INSERT INTO users(full_name, phone, email, password_hash, role)"
        " VALUES(?, ?, ?, ?, 'customer')",
        (full_name.strip(), digits_to_ascii(phone).strip(), email, hash_password(password)),
    )
    user = repo.get_user(user_id)
    if not user:
        return RedirectResponse("/register?error=3", status_code=303)
    return _set_session(RedirectResponse("/account", status_code=303), user)


@router.post("/logout")
def logout(request: Request, csrf_token: str = Form("")):
    verify_csrf(request, csrf_token)
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(COOKIE_NAME)
    return response


@router.get("/account", response_class=HTMLResponse)
def account_page(request: Request, updated: str = "", password_changed: str = "") -> HTMLResponse:
    user = _current_user(request)
    if not user:
        return _login_redirect("/account")
    return templates.TemplateResponse(
        "account.html",
        build_context(
            request,
            page_title="حساب کاربری | کنگان مودم",
            account=user,
            orders=repo.orders_for_user(user["id"]),
            updated=updated == "1",
            password_changed=password_changed == "1",
            body_class="page-account",
        ),
    )


@router.post("/account/profile")
def account_profile(
    request: Request,
    full_name: str = Form(""),
    phone: str = Form(""),
    csrf_token: str = Form(""),
):
    verify_csrf(request, csrf_token)
    user = _current_user(request)
    if not user:
        return _login_redirect("/account")
    from kangan.db import execute

    execute(
        "UPDATE users SET full_name = ?, phone = ? WHERE id = ?",
        (full_name.strip() or user["full_name"], digits_to_ascii(phone).strip(), user["id"]),
    )
    return RedirectResponse("/account?updated=1", status_code=303)


@router.post("/account/password")
def account_password(
    request: Request,
    current_password: str = Form(""),
    new_password: str = Form(""),
    csrf_token: str = Form(""),
):
    verify_csrf(request, csrf_token)
    user = _current_user(request)
    if not user:
        return _login_redirect("/account")
    if not verify_password(current_password, user["password_hash"]) or len(new_password) < 6:
        return RedirectResponse("/account?password_changed=0", status_code=303)
    from kangan.db import execute

    execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (hash_password(new_password), user["id"]),
    )
    return RedirectResponse("/account?password_changed=1", status_code=303)

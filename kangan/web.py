"""Shared request helpers, template environment and auth for the store."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

from fastapi import Request
from fastapi.templating import Jinja2Templates

from . import db as store_db
from .formatting import fa_date, fa_digits, fa_number, money, reading_time
from .icons import ICONS
from .security import (
    CART_COOKIE,
    COMPARE_COOKIE,
    COOKIE_MAX_AGE,
    CSRF_COOKIE,
    FAV_COOKIE,
    ORDERS_COOKIE,
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    dumps,
    loads,
)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"


class AdminRequired(Exception):
    """Raised when a visitor without an admin role opens a dashboard page."""

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.globals.update(
    {
        "product_images": store_db.product_images,
        "product_specs": store_db.product_specs,
        "product_features": store_db.product_features,
        "spec_value": store_db.spec_value,
        "ICONS": ICONS,
    }
)
templates.env.filters.update(
    {
        "money": money,
        "fa": fa_number,
        "fa_date": fa_date,
        "fa_digits": fa_digits,
        "reading_time": reading_time,
    }
)

FLASH_MESSAGES = {
    "cart-added": "محصول به سبد خرید اضافه شد.",
    "cart-updated": "سبد خرید به‌روزرسانی شد.",
    "cart-removed": "محصول از سبد خرید حذف شد.",
    "order-placed": "سفارش شما ثبت شد. همکاران ما برای تأیید با شما تماس می‌گیرند.",
    "signed-in": "به حساب کاربری خود وارد شدید.",
    "signed-out": "از حساب کاربری خارج شدید.",
    "registered": "حساب کاربری شما ساخته شد.",
    "profile-saved": "اطلاعات حساب شما به‌روزرسانی شد.",
    "subscribed": "ایمیل شما در خبرنامه ثبت شد.",
    "message-sent": "پیام شما ثبت شد. در اولین فرصت پاسخ می‌دهیم.",
    "review-sent": "دیدگاه شما ثبت شد و پس از تأیید نمایش داده می‌شود.",
}

ERROR_MESSAGES = {
    "phone": "شماره تماس معتبر نیست. شماره را به شکل ۰۹xxxxxxxxx وارد کنید.",
    "required": "لطفاً فیلدهای ضروری را کامل کنید.",
    "empty-cart": "سبد خرید شما خالی است.",
    "credentials": "ایمیل یا رمز عبور درست نیست.",
    "email-taken": "این ایمیل قبلاً ثبت شده است.",
    "email": "آدرس ایمیل معتبر نیست.",
    "password": "رمز عبور باید حداقل ۶ کاراکتر باشد.",
    "order-not-found": "سفارشی با این کد رهگیری و شماره تماس پیدا نشد.",
    "login-required": "برای ادامه وارد حساب کاربری خود شوید.",
    "csrf": "نشست شما منقضی شده است. صفحه را دوباره بارگذاری کنید.",
}

PHONE_RE = re.compile(r"^09\d{9}$")


def normalize_digits(value: str | None) -> str:
    if not value:
        return ""
    table = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    return value.translate(table).strip()


def normalize_phone(value: str | None) -> str:
    phone = normalize_digits(value).replace(" ", "").replace("-", "")
    if phone.startswith("+98"):
        phone = "0" + phone[3:]
    elif phone.startswith("0098"):
        phone = "0" + phone[4:]
    elif phone.startswith("98") and len(phone) == 12:
        phone = "0" + phone[2:]
    return phone


def valid_phone(value: str | None) -> bool:
    return bool(PHONE_RE.match(normalize_phone(value)))


def current_user(request: Request, conn) -> dict | None:
    data = loads(request.cookies.get(SESSION_COOKIE))
    if not data or not data.get("uid"):
        return None
    row = conn.execute(
        "SELECT id, name, email, phone, is_admin FROM users WHERE id = ?", (data["uid"],)
    ).fetchone()
    return dict(row) if row else None


def read_cart(request: Request) -> dict[int, int]:
    data = loads(request.cookies.get(CART_COOKIE)) or {}
    raw = data.get("i")
    cart: dict[int, int] = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            try:
                product_id, qty = int(key), int(value)
            except (TypeError, ValueError):
                continue
            if product_id > 0 and qty > 0:
                cart[product_id] = min(qty, 10)
    return cart


def read_id_list(request: Request, cookie: str) -> list[int]:
    data = loads(request.cookies.get(cookie)) or {}
    raw = data.get("ids")
    ids: list[int] = []
    if isinstance(raw, list):
        for value in raw:
            try:
                ids.append(int(value))
            except (TypeError, ValueError):
                continue
    return ids


def read_orders(request: Request) -> list[str]:
    data = loads(request.cookies.get(ORDERS_COOKIE)) or {}
    raw = data.get("codes")
    return [str(code) for code in raw][:20] if isinstance(raw, list) else []


def cart_lines(request: Request, conn) -> list[dict]:
    lines = []
    for product_id, qty in read_cart(request).items():
        row = conn.execute(
            "SELECT * FROM products WHERE id = ? AND is_active = 1", (product_id,)
        ).fetchone()
        if not row:
            continue
        price = row["price"] or 0
        lines.append(
            {
                "product": row,
                "qty": qty,
                "price": price,
                "line_total": price * qty,
                "image": store_db.product_images(row)[0],
            }
        )
    return lines


def cart_totals(request: Request, conn, discount_row=None) -> dict:
    lines = cart_lines(request, conn)
    subtotal = sum(line["line_total"] for line in lines)
    settings = store_db.load_settings(conn)
    discount_amount = 0
    if discount_row and subtotal:
        discount_amount = min(subtotal, round(subtotal * int(discount_row["percent"]) / 100))
    shipping = 0
    try:
        shipping = int(settings.get("shipping_cost") or 0)
    except ValueError:
        shipping = 0
    if not lines:
        shipping = 0
    total = max(0, subtotal - discount_amount + shipping)
    return {
        "lines": lines,
        "count": sum(line["qty"] for line in lines),
        "subtotal": subtotal,
        "discount": discount_amount,
        "shipping": shipping,
        "total": total,
        "settings": settings,
    }


def whatsapp_url(settings: dict) -> str:
    number = normalize_digits(settings.get("whatsapp_number") or settings.get("support_phone") or "")
    number = number.lstrip("0")
    if number.startswith("98"):
        pass
    elif number:
        number = "98" + number
    text = quote("سلام، برای انتخاب مودم مناسب راهنمایی می‌خواهم.")
    return f"https://wa.me/{number}?text={text}" if number else "#"


def tel_url(settings: dict) -> str:
    number = normalize_digits(settings.get("support_phone") or "")
    return f"tel:{number}" if number else "#"


def base_context(request: Request, conn) -> dict:
    settings = store_db.load_settings(conn)
    cart = read_cart(request)
    user = current_user(request, conn)
    params = request.query_params
    return {
        "request": request,
        "settings": settings,
        "categories": store_db.categories(conn),
        "user": user,
        "cart_count": sum(cart.values()),
        "fav_ids": read_id_list(request, FAV_COOKIE),
        "compare_ids": read_id_list(request, COMPARE_COOKIE),
        "csrf": request.cookies.get(CSRF_COOKIE) or getattr(request.state, "csrf_token", ""),
        "path": request.url.path,
        "query": params,
        "flash": FLASH_MESSAGES.get(params.get("ok", ""), ""),
        "error": ERROR_MESSAGES.get(params.get("err", ""), ""),
        "support_phone_fa": fa_digits(settings.get("support_phone") or ""),
        "whatsapp_url": whatsapp_url(settings),
        "tel_url": tel_url(settings),
        "faqs": store_db.FAQS,
        "order_statuses": store_db.ORDER_STATUSES,
    }


def render(request: Request, template: str, status_code: int = 200, **extra):
    with store_db.db() as conn:
        context = base_context(request, conn)
    context.update(extra)
    return templates.TemplateResponse(template, context, status_code=status_code)


def set_cookie(response, key: str, value: str, max_age: int = COOKIE_MAX_AGE) -> None:
    response.set_cookie(
        key, value, max_age=max_age, httponly=True, samesite="lax", path="/"
    )


def save_cart(response, cart: dict[int, int]) -> None:
    set_cookie(response, CART_COOKIE, dumps({"i": {str(k): v for k, v in cart.items()}}))


def save_ids(response, cookie: str, ids: list[int]) -> None:
    set_cookie(response, cookie, dumps({"ids": ids}))


def session_cookie(user_id: int) -> str:
    return dumps({"uid": user_id}, max_age=SESSION_MAX_AGE)


def clear_cookie(response, key: str) -> None:
    response.delete_cookie(key, path="/")

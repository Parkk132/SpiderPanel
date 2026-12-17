"""Authenticated admin dashboard."""

from __future__ import annotations

import json
import os
import re
import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from kangan import content, repo
from kangan.web import build_context, templates
from kangan.csrf import verify_csrf
from kangan.db import execute
from kangan.formatting import ORDER_STATUS_LABELS, digits_to_ascii, money
from kangan.security import COOKIE_NAME, SESSION_TTL, sign_session, verify_password

router = APIRouter(prefix="/admin")

UPLOAD_DIR = Path(os.environ.get("KANGAN_UPLOAD_DIR", "/tmp/kangan/uploads"))
ALLOWED_IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}


def _guard(request: Request) -> RedirectResponse | None:
    user = getattr(request.state, "user", None)
    if not user or user.get("role") != "admin":
        return RedirectResponse("/admin/login", status_code=303)
    return None


def _admin_context(request: Request, **extra: Any) -> dict[str, Any]:
    return build_context(request, admin_section=extra.pop("admin_section", ""), **extra)


def _int(value: Any, default: int = 0) -> int:
    text = re.sub(r"[^\d]", "", digits_to_ascii(value or ""))
    return int(text) if text else default


def _slugify(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\u0600-\u06FF-]+", "-", (value or "").strip()).strip("-")
    return cleaned.lower() or fallback


# --------------------------------------------------------------------- login ---
@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, error: str = "") -> HTMLResponse:
    if getattr(request.state, "user", None):
        return RedirectResponse("/admin", status_code=303)
    return templates.TemplateResponse(
        "admin/login.html",
        build_context(request, page_title="ورود مدیر | کنگان مودم", error=error, body_class="page-admin"),
    )


@router.post("/login")
def login_submit(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    csrf_token: str = Form(""),
):
    verify_csrf(request, csrf_token)
    user = repo.find_user(email)
    if not user or user["role"] != "admin" or not verify_password(password, user["password_hash"]):
        return RedirectResponse("/admin/login?error=1", status_code=303)
    token = sign_session({"uid": user["id"], "role": "admin"})
    response = RedirectResponse("/admin", status_code=303)
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_TTL, httponly=True, samesite="lax")
    return response


@router.post("/logout")
def logout(request: Request, csrf_token: str = Form("")):
    verify_csrf(request, csrf_token)
    response = RedirectResponse("/admin/login", status_code=303)
    response.delete_cookie(COOKIE_NAME)
    return response


# ----------------------------------------------------------------- dashboard ---
@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    stats = repo.order_stats()
    return templates.TemplateResponse(
        "admin/dashboard.html",
        _admin_context(
            request,
            admin_section="dashboard",
            page_title="داشبورد مدیریت | کنگان مودم",
            body_class="page-admin",
            stats=stats,
            product_total=repo.product_count(),
            customer_total=repo.customer_count(),
            recent_orders=repo.list_orders()[:6],
            messages=repo.list_contact_messages()[:5],
        ),
    )


# ------------------------------------------------------------------ products ---
def _product_form_context(request: Request, product: dict[str, Any] | None, saved: str = ""):
    return _admin_context(
        request,
        admin_section="products",
        page_title=("ویرایش محصول | کنگان مودم" if product else "محصول جدید | کنگان مودم"),
        body_class="page-admin",
        product=product,
        spec_fields=content.SPEC_FIELDS,
        saved=saved,
    )


@router.get("/products", response_class=HTMLResponse)
def products_list(request: Request, saved: str = "") -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/products.html",
        _admin_context(
            request,
            admin_section="products",
            page_title="مدیریت محصولات | کنگان مودم",
            body_class="page-admin",
            products=repo.list_products(include_inactive=True),
            saved=saved,
        ),
    )


@router.get("/products/new", response_class=HTMLResponse)
def product_new(request: Request) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    blank = {
        "id": 0,
        "name": "",
        "slug": "",
        "brand": "",
        "category_slug": "",
        "generation": "",
        "price": 0,
        "old_price": None,
        "stock": "ask",
        "badge": "",
        "short_description": "",
        "description": "",
        "specs": {},
        "advantages": [],
        "images": [],
        "warranty": "",
        "shipping_info": "",
        "compatibility": "",
        "is_featured": 0,
        "is_active": 1,
        "sort_order": 0,
    }
    return templates.TemplateResponse("admin/product_form.html", _product_form_context(request, blank))


@router.get("/products/{product_id}/edit", response_class=HTMLResponse)
def product_edit(request: Request, product_id: int, saved: str = "") -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    product = repo.get_product_by_id(product_id)
    if not product:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        "admin/product_form.html", _product_form_context(request, product, saved)
    )


async def _collect_product_form(request: Request) -> dict[str, Any]:
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))

    specs = {
        key: str(form.get(f"spec_{key}", "")).strip() for key, _label in content.SPEC_FIELDS
    }
    advantages = [
        line.strip() for line in str(form.get("advantages", "")).splitlines() if line.strip()
    ]
    images = [line.strip() for line in str(form.get("images", "")).splitlines() if line.strip()]

    upload = form.get("image_file")
    if upload is not None and getattr(upload, "filename", ""):
        saved = await _save_upload(upload)
        if saved:
            images.insert(0, saved)

    old_price = _int(form.get("old_price"), 0) or None
    return {
        "name": str(form.get("name", "")).strip(),
        "slug": _slugify(str(form.get("slug", "")) or str(form.get("name", "")), f"product-{secrets.token_hex(3)}"),
        "brand": str(form.get("brand", "")).strip(),
        "category_slug": str(form.get("category_slug", "")).strip(),
        "generation": str(form.get("generation", "")).strip(),
        "price": _int(form.get("price"), 0),
        "old_price": old_price,
        "stock": str(form.get("stock", "ask")),
        "badge": str(form.get("badge", "")).strip(),
        "short_description": str(form.get("short_description", "")).strip(),
        "description": str(form.get("description", "")).strip(),
        "specs": json.dumps(specs, ensure_ascii=False),
        "advantages": json.dumps(advantages, ensure_ascii=False),
        "images": json.dumps(images, ensure_ascii=False),
        "warranty": str(form.get("warranty", "")).strip(),
        "shipping_info": str(form.get("shipping_info", "")).strip(),
        "compatibility": str(form.get("compatibility", "")).strip(),
        "is_featured": 1 if form.get("is_featured") else 0,
        "is_active": 1 if form.get("is_active") else 0,
        "sort_order": _int(form.get("sort_order"), 0),
    }


async def _save_upload(upload: UploadFile) -> str:
    extension = ALLOWED_IMAGE_TYPES.get(upload.content_type or "")
    if not extension:
        return ""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(8)}{extension}"
    data = await upload.read()
    if len(data) > 8 * 1024 * 1024:
        return ""
    (UPLOAD_DIR / name).write_bytes(data)
    return f"/uploads/{name}"


@router.post("/products/new")
async def product_create(request: Request):
    redirect = _guard(request)
    if redirect:
        return redirect
    payload = await _collect_product_form(request)
    if not payload["name"]:
        return RedirectResponse("/admin/products/new", status_code=303)
    execute(
        """
        INSERT INTO products(name, slug, brand, category_slug, generation, price, old_price,
            stock, badge, short_description, description, specs, advantages, images, warranty,
            shipping_info, compatibility, is_featured, is_active, sort_order)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        tuple(payload.values()),
    )
    return RedirectResponse("/admin/products?saved=1", status_code=303)


@router.post("/products/{product_id}/edit")
async def product_update(request: Request, product_id: int):
    redirect = _guard(request)
    if redirect:
        return redirect
    payload = await _collect_product_form(request)
    execute(
        """
        UPDATE products SET name = ?, slug = ?, brand = ?, category_slug = ?, generation = ?,
            price = ?, old_price = ?, stock = ?, badge = ?, short_description = ?,
            description = ?, specs = ?, advantages = ?, images = ?, warranty = ?,
            shipping_info = ?, compatibility = ?, is_featured = ?, is_active = ?, sort_order = ?
        WHERE id = ?
        """,
        tuple(payload.values()) + (product_id,),
    )
    return RedirectResponse(f"/admin/products/{product_id}/edit?saved=1", status_code=303)


@router.post("/products/{product_id}/delete")
def product_delete(request: Request, product_id: int, csrf_token: str = Form("")):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    execute("DELETE FROM products WHERE id = ?", (product_id,))
    return RedirectResponse("/admin/products", status_code=303)


@router.get("/uploads/{name}")
def uploaded_file(name: str):
    safe = re.sub(r"[^A-Za-z0-9._-]", "", name)
    path = UPLOAD_DIR / safe
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path)


# ---------------------------------------------------------------- categories ---
@router.get("/categories", response_class=HTMLResponse)
def categories_page(request: Request) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/categories.html",
        _admin_context(
            request,
            admin_section="categories",
            page_title="دسته‌بندی‌ها | کنگان مودم",
            body_class="page-admin",
            categories=repo.list_categories(),
        ),
    )


@router.post("/categories/new")
def category_create(
    request: Request,
    title: str = Form(""),
    slug: str = Form(""),
    description: str = Form(""),
    image: str = Form(""),
    sort_order: str = Form("0"),
    csrf_token: str = Form(""),
):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    if title.strip():
        execute(
            "INSERT OR IGNORE INTO categories(slug, title, description, image, sort_order)"
            " VALUES(?, ?, ?, ?, ?)",
            (
                _slugify(slug or title, f"cat-{secrets.token_hex(2)}"),
                title.strip(),
                description.strip(),
                image.strip(),
                _int(sort_order, 0),
            ),
        )
    return RedirectResponse("/admin/categories", status_code=303)


@router.post("/categories/{category_id}/delete")
def category_delete(request: Request, category_id: int, csrf_token: str = Form("")):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    execute("DELETE FROM categories WHERE id = ?", (category_id,))
    return RedirectResponse("/admin/categories", status_code=303)


# -------------------------------------------------------------------- orders ---
@router.get("/orders", response_class=HTMLResponse)
def orders_page(request: Request, status: str = "") -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/orders.html",
        _admin_context(
            request,
            admin_section="orders",
            page_title="سفارش‌ها | کنگان مودم",
            body_class="page-admin",
            orders=repo.list_orders(status or None),
            active_status=status,
            statuses=ORDER_STATUS_LABELS,
        ),
    )


@router.get("/orders/{order_id}", response_class=HTMLResponse)
def order_detail(request: Request, order_id: int, saved: str = "") -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    order = repo.get_order_by_id(order_id)
    if not order:
        raise HTTPException(status_code=404)
    from kangan.formatting import ORDER_STATUS_LABELS

    return templates.TemplateResponse(
        "admin/order.html",
        _admin_context(
            request,
            admin_section="orders",
            page_title=f"سفارش {order['code']} | کنگان مودم",
            body_class="page-admin",
            order=order,
            statuses=ORDER_STATUS_LABELS,
            saved=saved,
        ),
    )


@router.post("/orders/{order_id}/status")
def order_status(request: Request, order_id: int, status: str = Form("pending"), csrf_token: str = Form("")):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    from kangan.formatting import ORDER_STATUS_LABELS

    if status in ORDER_STATUS_LABELS:
        repo.update_order_status(order_id, status)
    return RedirectResponse(f"/admin/orders/{order_id}?saved=1", status_code=303)


# ------------------------------------------------------------------ articles ---
@router.get("/articles", response_class=HTMLResponse)
def articles_page(request: Request, saved: str = "") -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/articles.html",
        _admin_context(
            request,
            admin_section="articles",
            page_title="مقالات | کنگان مودم",
            body_class="page-admin",
            articles=repo.list_articles(include_drafts=True),
            saved=saved,
        ),
    )


@router.get("/articles/new", response_class=HTMLResponse)
def article_new(request: Request) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/article_form.html",
        _admin_context(
            request,
            admin_section="articles",
            page_title="مقاله جدید | کنگان مودم",
            body_class="page-admin",
            article={"id": 0, "kind": "blog", "title": "", "slug": "", "excerpt": "", "body": "", "cover": "", "reading_time": 5, "is_published": 1, "sort_order": 0},
        ),
    )


@router.get("/articles/{article_id}/edit", response_class=HTMLResponse)
def article_edit(request: Request, article_id: int) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    article = repo.get_article_by_id(article_id)
    if not article:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        "admin/article_form.html",
        _admin_context(
            request,
            admin_section="articles",
            page_title="ویرایش مقاله | کنگان مودم",
            body_class="page-admin",
            article=article,
        ),
    )


@router.post("/articles/new")
async def article_create(request: Request):
    redirect = _guard(request)
    if redirect:
        return redirect
    payload = await _collect_article_form(request)
    execute(
        "INSERT INTO articles(slug, kind, title, excerpt, body, cover, reading_time,"
        " is_published, sort_order) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
        payload,
    )
    return RedirectResponse("/admin/articles?saved=1", status_code=303)


@router.post("/articles/{article_id}/edit")
async def article_update(request: Request, article_id: int):
    redirect = _guard(request)
    if redirect:
        return redirect
    payload = await _collect_article_form(request)
    execute(
        "UPDATE articles SET slug = ?, kind = ?, title = ?, excerpt = ?, body = ?, cover = ?,"
        " reading_time = ?, is_published = ?, sort_order = ? WHERE id = ?",
        payload + (article_id,),
    )
    return RedirectResponse("/admin/articles?saved=1", status_code=303)


async def _collect_article_form(request: Request) -> tuple:
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))
    title = str(form.get("title", "")).strip()
    return (
        _slugify(str(form.get("slug", "")) or title, f"post-{secrets.token_hex(3)}"),
        str(form.get("kind", "blog")),
        title,
        str(form.get("excerpt", "")).strip(),
        str(form.get("body", "")).strip(),
        str(form.get("cover", "")).strip(),
        _int(form.get("reading_time"), 5),
        1 if form.get("is_published") else 0,
        _int(form.get("sort_order"), 0),
    )


@router.post("/articles/{article_id}/delete")
def article_delete(request: Request, article_id: int, csrf_token: str = Form("")):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    execute("DELETE FROM articles WHERE id = ?", (article_id,))
    return RedirectResponse("/admin/articles", status_code=303)


# ------------------------------------------------------------------- reviews ---
@router.get("/reviews", response_class=HTMLResponse)
def reviews_page(request: Request) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/reviews.html",
        _admin_context(
            request,
            admin_section="reviews",
            page_title="نظرات مشتریان | کنگان مودم",
            body_class="page-admin",
            reviews=repo.list_reviews(),
        ),
    )


@router.post("/reviews/{review_id}/approve")
def review_approve(request: Request, review_id: int, csrf_token: str = Form("")):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    execute("UPDATE reviews SET is_approved = 1, is_sample = 0 WHERE id = ?", (review_id,))
    return RedirectResponse("/admin/reviews", status_code=303)


@router.post("/reviews/{review_id}/delete")
def review_delete(request: Request, review_id: int, csrf_token: str = Form("")):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    execute("DELETE FROM reviews WHERE id = ?", (review_id,))
    return RedirectResponse("/admin/reviews", status_code=303)


# ------------------------------------------------------------------- coupons ---
@router.get("/coupons", response_class=HTMLResponse)
def coupons_page(request: Request) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/coupons.html",
        _admin_context(
            request,
            admin_section="coupons",
            page_title="کدهای تخفیف | کنگان مودم",
            body_class="page-admin",
            coupons=repo.list_coupons(),
        ),
    )


@router.post("/coupons/new")
def coupon_create(
    request: Request,
    code: str = Form(""),
    percent: str = Form("0"),
    amount: str = Form("0"),
    csrf_token: str = Form(""),
):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    code = code.strip().upper()
    if code:
        execute(
            "INSERT OR REPLACE INTO coupons(code, percent, amount, is_active) VALUES(?, ?, ?, 1)",
            (code, _int(percent, 0), _int(amount, 0)),
        )
    return RedirectResponse("/admin/coupons", status_code=303)


@router.post("/coupons/{coupon_id}/delete")
def coupon_delete(request: Request, coupon_id: int, csrf_token: str = Form("")):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    execute("DELETE FROM coupons WHERE id = ?", (coupon_id,))
    return RedirectResponse("/admin/coupons", status_code=303)


# ------------------------------------------------------------------- banners ---
@router.get("/banners", response_class=HTMLResponse)
def banners_page(request: Request) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/banners.html",
        _admin_context(
            request,
            admin_section="banners",
            page_title="بنرهای تبلیغاتی | کنگان مودم",
            body_class="page-admin",
            banners=repo.list_banners(),
        ),
    )


@router.post("/banners/{banner_id}/edit")
def banner_update(
    request: Request,
    banner_id: int,
    title: str = Form(""),
    subtitle: str = Form(""),
    cta_label: str = Form(""),
    cta_url: str = Form(""),
    is_active: str = Form(""),
    csrf_token: str = Form(""),
):
    redirect = _guard(request)
    if redirect:
        return redirect
    verify_csrf(request, csrf_token)
    execute(
        "UPDATE banners SET title = ?, subtitle = ?, cta_label = ?, cta_url = ?, is_active = ?"
        " WHERE id = ?",
        (title, subtitle, cta_label, cta_url, 1 if is_active else 0, banner_id),
    )
    return RedirectResponse("/admin/banners", status_code=303)


# ------------------------------------------------------------------ settings ---
@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: str = "") -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/settings.html",
        _admin_context(
            request,
            admin_section="settings",
            page_title="تنظیمات فروشگاه | کنگان مودم",
            body_class="page-admin",
            saved=bool(saved),
        ),
    )


SETTING_KEYS = [
    "brand_name",
    "brand_tagline",
    "support_phone",
    "whatsapp_number",
    "support_note",
    "hero_eyebrow",
    "hero_title",
    "hero_subtitle",
    "hero_description",
    "promo_title",
    "promo_subtitle",
    "newsletter_title",
    "newsletter_description",
    "shipping_cost",
    "shipping_note",
    "stats_enabled",
    "stat_products",
    "stat_orders",
    "stat_customers",
    "stat_years",
    "social_instagram",
    "social_telegram",
    "social_whatsapp",
    "social_aparat",
    "contact_address",
    "contact_email",
    "seo_title",
    "seo_description",
]


@router.post("/settings")
async def settings_save(request: Request):
    redirect = _guard(request)
    if redirect:
        return redirect
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))
    for key in SETTING_KEYS:
        if key in form:
            repo.set_setting(key, str(form.get(key, "")).strip())
    for flag in ("stats_enabled",):
        repo.set_setting(flag, "1" if form.get(flag) else "0")
    return RedirectResponse("/admin/settings?saved=1", status_code=303)


# ------------------------------------------------------------------ messages ---
@router.get("/messages", response_class=HTMLResponse)
def messages_page(request: Request) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/messages.html",
        _admin_context(
            request,
            admin_section="messages",
            page_title="پیام‌ها و خبرنامه | کنگان مودم",
            body_class="page-admin",
            messages=repo.list_contact_messages(),
            subscribers=repo.list_newsletter(),
        ),
    )


@router.get("/users", response_class=HTMLResponse)
def users_page(request: Request) -> HTMLResponse:
    redirect = _guard(request)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "admin/users.html",
        _admin_context(
            request,
            admin_section="users",
            page_title="کاربران | کنگان مودم",
            body_class="page-admin",
            users=repo.list_users(),
        ),
    )

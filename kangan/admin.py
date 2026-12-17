"""Admin dashboard routes (authenticated, role based)."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse

from . import db as store_db
from .security import (
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    hash_password,
    valid_csrf,
    verify_password,
)
from .web import (
    AdminRequired,
    clear_cookie,
    current_user,
    normalize_phone,
    render,
    session_cookie,
    set_cookie,
)

router = APIRouter(prefix="/admin")

IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/svg+xml", "image/gif"}
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,80}$")


def require_admin(request: Request) -> dict:
    with store_db.db() as conn:
        user = current_user(request, conn)
    if not user or not user["is_admin"]:
        raise AdminRequired()
    return user


def back(target: str, key: str = "ok", value: str = "saved") -> RedirectResponse:
    separator = "&" if "?" in target else "?"
    return RedirectResponse(f"{target}{separator}{key}={value}", status_code=303)


def parse_lines(value: str) -> list[str]:
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


def parse_specs(value: str) -> list[dict]:
    specs = []
    for line in parse_lines(value):
        if "|" in line:
            label, spec_value = line.split("|", 1)
        elif ":" in line:
            label, spec_value = line.split(":", 1)
        else:
            label, spec_value = line, ""
        specs.append({"label": label.strip(), "value": spec_value.strip()})
    return specs


def slugify(value: str, fallback: str) -> str:
    slug = (value or "").strip().lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-")
    return slug if SLUG_RE.match(slug) else fallback


@router.get("/login")
def login_form(request: Request):
    return render(request, "admin/login.html", meta_title="ورود مدیر", noindex=True)


@router.post("/login")
def login_submit(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/login?err=csrf", status_code=303)
    with store_db.db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE lower(email) = lower(?) AND is_admin = 1",
            (email.strip(),),
        ).fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        return RedirectResponse("/admin/login?err=credentials", status_code=303)
    response = RedirectResponse("/admin", status_code=303)
    set_cookie(response, SESSION_COOKIE, session_cookie(row["id"]), SESSION_MAX_AGE)
    return response


@router.post("/logout")
def logout(request: Request, csrf: str = Form("")):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/login?err=csrf", status_code=303)
    response = RedirectResponse("/admin/login", status_code=303)
    clear_cookie(response, SESSION_COOKIE)
    return response


@router.get("")
def dashboard(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        stats = {
            "products": conn.execute("SELECT COUNT(*) AS n FROM products").fetchone()["n"],
            "orders": conn.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"],
            "pending": conn.execute(
                "SELECT COUNT(*) AS n FROM orders WHERE status = 'pending'"
            ).fetchone()["n"],
            "revenue": conn.execute(
                "SELECT COALESCE(SUM(total), 0) AS n FROM orders WHERE status != 'canceled'"
            ).fetchone()["n"],
            "customers": conn.execute(
                "SELECT COUNT(*) AS n FROM users WHERE is_admin = 0"
            ).fetchone()["n"],
            "messages": conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"],
            "subscribers": conn.execute("SELECT COUNT(*) AS n FROM newsletter").fetchone()["n"],
            "reviews": conn.execute(
                "SELECT COUNT(*) AS n FROM reviews WHERE status = 'pending'"
            ).fetchone()["n"],
        }
        orders = conn.execute(
            "SELECT * FROM orders ORDER BY id DESC LIMIT 8"
        ).fetchall()
        products = conn.execute(
            "SELECT * FROM products ORDER BY stock ASC, id ASC LIMIT 6"
        ).fetchall()
        messages = conn.execute(
            "SELECT * FROM messages ORDER BY id DESC LIMIT 4"
        ).fetchall()
    return render(
        request,
        "admin/dashboard.html",
        admin=admin,
        stats=stats,
        orders=orders,
        products=products,
        messages=messages,
        meta_title="داشبورد مدیریت",
        noindex=True,
    )


# ---------------------------------------------------------------- products


@router.get("/products")
def products(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        rows = conn.execute(
            "SELECT p.*, c.name AS category_name FROM products p "
            "LEFT JOIN categories c ON c.id = p.category_id ORDER BY p.id DESC"
        ).fetchall()
    return render(request, "admin/products.html", admin=admin, products=rows, meta_title="مدیریت محصولات", noindex=True)


@router.get("/products/new")
def product_new(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        cats = store_db.categories(conn)
    return render(
        request,
        "admin/product_form.html",
        admin=admin,
        product=None,
        cats=cats,
        specs_text="",
        features_text="",
        images_text="",
        meta_title="افزودن محصول",
        noindex=True,
    )


@router.get("/products/{product_id}/edit")
def product_edit(request: Request, product_id: int, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        product = store_db.product_by_id(conn, product_id)
        cats = store_db.categories(conn)
    if not product:
        raise HTTPException(status_code=404)
    specs_text = "\n".join(
        f"{s.get('label', '')} | {s.get('value', '')}" for s in store_db.product_specs(product)
    )
    return render(
        request,
        "admin/product_form.html",
        admin=admin,
        product=product,
        cats=cats,
        specs_text=specs_text,
        features_text="\n".join(store_db.product_features(product)),
        images_text="\n".join(store_db.product_images(product)),
        meta_title="ویرایش محصول",
        noindex=True,
    )


@router.post("/products/save")
def product_save(
    request: Request,
    admin: dict = Depends(require_admin),
    product_id: int = Form(0),
    name: str = Form(""),
    slug: str = Form(""),
    brand: str = Form(""),
    model: str = Form(""),
    network: str = Form(""),
    category_id: int = Form(0),
    price: str = Form(""),
    old_price: str = Form(""),
    stock: int = Form(0),
    badge: str = Form(""),
    short_desc: str = Form(""),
    description: str = Form(""),
    specs_text: str = Form(""),
    features_text: str = Form(""),
    images_text: str = Form(""),
    is_featured: str = Form(""),
    is_active: str = Form(""),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/products?err=csrf", status_code=303)
    if len(name.strip()) < 3:
        target = f"/admin/products/{product_id}/edit" if product_id else "/admin/products/new"
        return back(target, "err", "required")

    def to_int(value: str):
        digits = normalize_phone(value).replace("٬", "").replace(",", "").replace(" ", "")
        try:
            return int(digits)
        except ValueError:
            return None

    values = (
        name.strip()[:160],
        slugify(slug or model or name, f"product-{uuid.uuid4().hex[:6]}"),
        brand.strip()[:60],
        model.strip()[:60],
        network.strip()[:20],
        category_id or None,
        to_int(price),
        to_int(old_price),
        max(0, stock),
        badge.strip()[:40],
        short_desc.strip()[:300],
        description.strip(),
        json.dumps(parse_specs(specs_text), ensure_ascii=False),
        json.dumps(parse_lines(features_text), ensure_ascii=False),
        json.dumps(parse_lines(images_text), ensure_ascii=False),
        1 if is_featured else 0,
        1 if is_active else 0,
    )
    with store_db.db() as conn:
        if product_id:
            conn.execute(
                "UPDATE products SET name=?, slug=?, brand=?, model=?, network=?, category_id=?, "
                "price=?, old_price=?, stock=?, badge=?, short_desc=?, description=?, specs=?, "
                "features=?, images=?, is_featured=?, is_active=? WHERE id=?",
                (*values, product_id),
            )
        else:
            conn.execute(
                "INSERT INTO products (name, slug, brand, model, network, category_id, price, "
                "old_price, stock, badge, short_desc, description, specs, features, images, "
                "is_featured, is_active, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, store_db.now()),
            )
    return back("/admin/products")


@router.post("/products/{product_id}/delete")
def product_delete(request: Request, product_id: int, csrf: str = Form(""), admin: dict = Depends(require_admin)):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/products?err=csrf", status_code=303)
    with store_db.db() as conn:
        conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
    return back("/admin/products", "ok", "deleted")


@router.post("/products/{product_id}/upload")
def product_upload(
    request: Request,
    product_id: int,
    csrf: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    admin: dict = Depends(require_admin),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/products?err=csrf", status_code=303)
    with store_db.db() as conn:
        product = store_db.product_by_id(conn, product_id)
        if not product:
            raise HTTPException(status_code=404)
        images = store_db.product_images(product)
        for upload in files:
            if upload.content_type not in IMAGE_TYPES:
                continue
            suffix = Path(upload.filename or "").suffix.lower() or ".jpg"
            if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".svg", ".gif"}:
                continue
            target = store_db.UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
            data = upload.file.read(6 * 1024 * 1024)
            target.write_bytes(data)
            images.append(f"/uploads/{target.name}")
        conn.execute(
            "UPDATE products SET images = ? WHERE id = ?",
            (json.dumps(images, ensure_ascii=False), product_id),
        )
    return back(f"/admin/products/{product_id}/edit")


# ---------------------------------------------------------------- orders


@router.get("/orders")
def orders(request: Request, status: str = "", admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        if status and status in store_db.ORDER_STATUSES:
            rows = conn.execute(
                "SELECT * FROM orders WHERE status = ? ORDER BY id DESC", (status,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    return render(request, "admin/orders.html", admin=admin, orders=rows, status=status, meta_title="سفارش‌ها", noindex=True)


@router.get("/orders/{order_id}")
def order_detail(request: Request, order_id: int, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not order:
            raise HTTPException(status_code=404)
        items = conn.execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (order_id,)
        ).fetchall()
    return render(request, "admin/order_detail.html", admin=admin, order=order, items=items, meta_title=f"سفارش {order['code']}", noindex=True)


@router.post("/orders/{order_id}/status")
def order_status(
    request: Request,
    order_id: int,
    status: str = Form(""),
    csrf: str = Form(""),
    admin: dict = Depends(require_admin),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/orders?err=csrf", status_code=303)
    if status in store_db.ORDER_STATUSES:
        with store_db.db() as conn:
            conn.execute(
                "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
                (status, store_db.now(), order_id),
            )
    return back(f"/admin/orders/{order_id}")


# ---------------------------------------------------------------- categories


@router.get("/categories")
def categories(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        rows = conn.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM products p WHERE p.category_id = c.id) AS product_count "
            "FROM categories c ORDER BY c.sort_order, c.id"
        ).fetchall()
    return render(request, "admin/categories.html", admin=admin, cats=rows, meta_title="دسته‌بندی‌ها", noindex=True)


@router.post("/categories/save")
def category_save(
    request: Request,
    admin: dict = Depends(require_admin),
    category_id: int = Form(0),
    name: str = Form(""),
    slug: str = Form(""),
    description: str = Form(""),
    icon: str = Form("sim"),
    sort_order: int = Form(0),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/categories?err=csrf", status_code=303)
    if len(name.strip()) < 2:
        return back("/admin/categories", "err", "required")
    final_slug = slugify(slug or name, f"cat-{uuid.uuid4().hex[:5]}")
    with store_db.db() as conn:
        if category_id:
            conn.execute(
                "UPDATE categories SET name=?, slug=?, description=?, icon=?, sort_order=? WHERE id=?",
                (name.strip(), final_slug, description.strip(), icon, sort_order, category_id),
            )
        else:
            conn.execute(
                "INSERT INTO categories (slug, name, description, icon, sort_order) VALUES (?, ?, ?, ?, ?)",
                (final_slug, name.strip(), description.strip(), icon, sort_order),
            )
    return back("/admin/categories")


@router.post("/categories/{category_id}/delete")
def category_delete(request: Request, category_id: int, csrf: str = Form(""), admin: dict = Depends(require_admin)):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/categories?err=csrf", status_code=303)
    with store_db.db() as conn:
        conn.execute("UPDATE products SET category_id = NULL WHERE category_id = ?", (category_id,))
        conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
    return back("/admin/categories", "ok", "deleted")


# ---------------------------------------------------------------- articles


@router.get("/articles")
def admin_articles(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        rows = conn.execute("SELECT * FROM articles ORDER BY kind, id").fetchall()
    return render(request, "admin/articles.html", admin=admin, articles=rows, meta_title="مدیریت مقالات", noindex=True)


@router.get("/articles/new")
def article_new(request: Request, admin: dict = Depends(require_admin)):
    return render(
        request,
        "admin/article_form.html",
        admin=admin,
        article=None,
        meta_title="افزودن مقاله",
        noindex=True,
    )


@router.get("/articles/{article_id}/edit")
def article_edit(request: Request, article_id: int, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        article = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
    if not article:
        raise HTTPException(status_code=404)
    return render(
        request,
        "admin/article_form.html",
        admin=admin,
        article=article,
        meta_title="ویرایش مقاله",
        noindex=True,
    )


@router.post("/articles/save")
def article_save(
    request: Request,
    admin: dict = Depends(require_admin),
    article_id: int = Form(0),
    title: str = Form(""),
    slug: str = Form(""),
    excerpt: str = Form(""),
    body: str = Form(""),
    cover: str = Form(""),
    kind: str = Form("blog"),
    is_published: str = Form(""),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/articles?err=csrf", status_code=303)
    if len(title.strip()) < 3:
        return back("/admin/articles", "err", "required")
    values = (
        title.strip()[:180],
        slugify(slug or title, f"post-{uuid.uuid4().hex[:6]}"),
        excerpt.strip()[:400],
        body.strip(),
        cover.strip() or "/static/img/cover-5g.svg",
        "guide" if kind == "guide" else "blog",
        1 if is_published else 0,
    )
    with store_db.db() as conn:
        if article_id:
            conn.execute(
                "UPDATE articles SET title=?, slug=?, excerpt=?, body=?, cover=?, kind=?, is_published=? WHERE id=?",
                (*values, article_id),
            )
        else:
            conn.execute(
                "INSERT INTO articles (title, slug, excerpt, body, cover, kind, is_published, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, store_db.now()),
            )
    return back("/admin/articles")


@router.post("/articles/{article_id}/delete")
def article_delete(request: Request, article_id: int, csrf: str = Form(""), admin: dict = Depends(require_admin)):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/articles?err=csrf", status_code=303)
    with store_db.db() as conn:
        conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
    return back("/admin/articles", "ok", "deleted")


# ---------------------------------------------------------------- reviews


@router.get("/reviews")
def admin_reviews(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        rows = conn.execute(
            "SELECT r.*, p.name AS product_name, p.slug AS product_slug FROM reviews r "
            "LEFT JOIN products p ON p.id = r.product_id ORDER BY r.status, r.id DESC"
        ).fetchall()
    return render(request, "admin/reviews.html", admin=admin, reviews=rows, meta_title="مدیریت دیدگاه‌ها", noindex=True)


@router.post("/reviews/{review_id}/approve")
def review_approve(request: Request, review_id: int, csrf: str = Form(""), admin: dict = Depends(require_admin)):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/reviews?err=csrf", status_code=303)
    with store_db.db() as conn:
        conn.execute(
            "UPDATE reviews SET status = 'approved', is_sample = 0 WHERE id = ?", (review_id,)
        )
    return back("/admin/reviews")


@router.post("/reviews/{review_id}/delete")
def review_delete(request: Request, review_id: int, csrf: str = Form(""), admin: dict = Depends(require_admin)):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/reviews?err=csrf", status_code=303)
    with store_db.db() as conn:
        conn.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
    return back("/admin/reviews", "ok", "deleted")


# ---------------------------------------------------------------- discounts


@router.get("/discounts")
def admin_discounts(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        rows = conn.execute("SELECT * FROM discounts ORDER BY id DESC").fetchall()
    return render(request, "admin/discounts.html", admin=admin, discounts=rows, meta_title="کدهای تخفیف", noindex=True)


@router.post("/discounts/save")
def discount_save(
    request: Request,
    admin: dict = Depends(require_admin),
    code: str = Form(""),
    percent: int = Form(10),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/discounts?err=csrf", status_code=303)
    clean = code.strip().upper()[:30]
    if len(clean) < 3:
        return back("/admin/discounts", "err", "required")
    with store_db.db() as conn:
        conn.execute(
            "INSERT INTO discounts (code, percent, is_active, created_at) VALUES (?, ?, 1, ?) "
            "ON CONFLICT(code) DO UPDATE SET percent = excluded.percent, is_active = 1",
            (clean, max(1, min(int(percent), 90)), store_db.now()),
        )
    return back("/admin/discounts")


@router.post("/discounts/{discount_id}/delete")
def discount_delete(request: Request, discount_id: int, csrf: str = Form(""), admin: dict = Depends(require_admin)):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/discounts?err=csrf", status_code=303)
    with store_db.db() as conn:
        conn.execute("DELETE FROM discounts WHERE id = ?", (discount_id,))
    return back("/admin/discounts", "ok", "deleted")


# ---------------------------------------------------------------- customers


@router.get("/customers")
def admin_customers(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        rows = conn.execute(
            "SELECT u.*, (SELECT COUNT(*) FROM orders o WHERE o.user_id = u.id) AS order_count "
            "FROM users u WHERE u.is_admin = 0 ORDER BY u.id DESC"
        ).fetchall()
    return render(request, "admin/customers.html", admin=admin, customers=rows, meta_title="مشتریان", noindex=True)


@router.post("/customers/{user_id}/save")
def customer_save(
    request: Request,
    user_id: int,
    name: str = Form(""),
    phone: str = Form(""),
    csrf: str = Form(""),
    admin: dict = Depends(require_admin),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/customers?err=csrf", status_code=303)
    with store_db.db() as conn:
        conn.execute(
            "UPDATE users SET name = ?, phone = ? WHERE id = ? AND is_admin = 0",
            (name.strip()[:80], normalize_phone(phone)[:20], user_id),
        )
    return back("/admin/customers")


@router.post("/customers/{user_id}/password")
def customer_password(
    request: Request,
    user_id: int,
    password: str = Form(""),
    csrf: str = Form(""),
    admin: dict = Depends(require_admin),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin/customers?err=csrf", status_code=303)
    if len(password) < 6:
        return back("/admin/customers", "err", "password")
    with store_db.db() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ? AND is_admin = 0",
            (hash_password(password), user_id),
        )
    return back("/admin/customers")


# ---------------------------------------------------------------- messages


@router.get("/messages")
def admin_messages(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        rows = conn.execute("SELECT * FROM messages ORDER BY id DESC").fetchall()
        subscribers = conn.execute(
            "SELECT * FROM newsletter ORDER BY id DESC LIMIT 100"
        ).fetchall()
    return render(
        request,
        "admin/messages.html",
        admin=admin,
        messages=rows,
        subscribers=subscribers,
        meta_title="پیام‌ها و خبرنامه",
        noindex=True,
    )


# ---------------------------------------------------------------- settings


@router.get("/settings")
def admin_settings(request: Request, admin: dict = Depends(require_admin)):
    with store_db.db() as conn:
        settings = store_db.load_settings(conn)
    return render(request, "admin/settings.html", admin=admin, settings=settings, meta_title="تنظیمات فروشگاه", noindex=True)


@router.post("/settings")
async def settings_save(request: Request, admin: dict = Depends(require_admin)):
    form = await request.form()
    if not valid_csrf(request, str(form.get("csrf", ""))):
        return RedirectResponse("/admin/settings?err=csrf", status_code=303)
    values = {
        key: str(form.get(key, ""))
        for key in store_db.DEFAULT_SETTINGS
        if key in form
    }
    with store_db.db() as conn:
        store_db.save_settings(conn, values)
    return back("/admin/settings")


@router.get("/api/order-statuses")
def status_options(admin: dict = Depends(require_admin)):
    return JSONResponse(store_db.ORDER_STATUSES)

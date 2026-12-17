"""Data access helpers shared by the storefront and the admin dashboard."""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

from kangan import content
from kangan.db import execute, fetch_all, fetch_one, fetch_value, loads
from kangan.formatting import order_status_label, stock_label
from kangan.security import make_order_code

SORTS = {
    "newest": "p.id DESC",
    "price_asc": "p.price ASC",
    "price_desc": "p.price DESC",
    "name": "p.name ASC",
}


# ---------------------------------------------------------------- settings ----
def get_settings() -> dict[str, str]:
    rows = fetch_all("SELECT key, value FROM settings")
    return {row["key"]: row["value"] for row in rows}


def set_setting(key: str, value: str) -> None:
    execute(
        "INSERT INTO settings(key, value) VALUES(?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def setting(settings: dict[str, str], key: str, default: str = "") -> str:
    return settings.get(key, default) or default


# ---------------------------------------------------------------- catalogue ---
def list_categories() -> list[dict[str, Any]]:
    rows = fetch_all("SELECT * FROM categories ORDER BY sort_order ASC, id ASC")
    return [dict(row) for row in rows]


def get_category(slug: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM categories WHERE slug = ?", (slug,))
    return dict(row) if row else None


def _decode_product(row: Any) -> dict[str, Any]:
    product = dict(row)
    specs = loads(product.get("specs"), {})
    if not isinstance(specs, dict):
        specs = {}
    product["specs"] = specs
    product["advantages"] = loads(product.get("advantages"), [])
    images = loads(product.get("images"), [])
    product["images"] = images or []
    product["image"] = product["images"][0] if product["images"] else ""
    product["stock_label"] = stock_label(product.get("stock"))
    product["spec_rows"] = [
        (label, specs.get(key) or content.UNKNOWN_SPEC)
        for key, label in content.SPEC_FIELDS
        if specs.get(key) or key in ("brand", "model", "type", "generation")
    ]
    if product.get("old_price") and product["old_price"] > product["price"]:
        product["discount_percent"] = round(
            (product["old_price"] - product["price"]) / product["old_price"] * 100
        )
    else:
        product["discount_percent"] = 0
    return product


def list_products(
    *,
    q: str | None = None,
    gen: str | None = None,
    category: str | None = None,
    brand: str | None = None,
    sort: str = "newest",
    include_inactive: bool = False,
    featured_only: bool = False,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if not include_inactive:
        clauses.append("p.is_active = 1")
    if q:
        like = f"%{q.strip()}%"
        clauses.append(
            "(p.name LIKE ? OR p.brand LIKE ? OR p.short_description LIKE ? OR p.description LIKE ?)"
        )
        params.extend([like, like, like, like])
    if gen in ("4g", "5g"):
        clauses.append("p.generation = ?")
        params.append(gen)
    if category:
        clauses.append("p.category_slug = ?")
        params.append(category)
    if brand:
        clauses.append("p.brand = ?")
        params.append(brand)
    if featured_only:
        clauses.append("p.is_featured = 1")

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order = SORTS.get(sort, SORTS["newest"])
    sql = f"SELECT p.* FROM products p {where} ORDER BY {order}, p.sort_order ASC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return [_decode_product(row) for row in fetch_all(sql, params)]


def get_product(slug: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM products WHERE slug = ?", (slug,))
    return _decode_product(row) if row else None


def get_product_by_id(product_id: int) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM products WHERE id = ?", (product_id,))
    return _decode_product(row) if row else None


def products_by_slugs(slugs: Iterable[str]) -> list[dict[str, Any]]:
    wanted = [slug for slug in slugs if slug]
    if not wanted:
        return []
    placeholders = ",".join("?" for _ in wanted)
    rows = fetch_all(f"SELECT * FROM products WHERE slug IN ({placeholders})", wanted)
    products = {row["slug"]: _decode_product(row) for row in rows}
    return [products[slug] for slug in wanted if slug in products]


def related_products(product: dict[str, Any], limit: int = 3) -> list[dict[str, Any]]:
    rows = fetch_all(
        "SELECT * FROM products WHERE is_active = 1 AND slug != ?"
        " ORDER BY CASE WHEN generation = ? THEN 0 ELSE 1 END, sort_order ASC LIMIT ?",
        (product["slug"], product["generation"], limit),
    )
    return [_decode_product(row) for row in rows]


def list_brands() -> list[str]:
    rows = fetch_all(
        "SELECT DISTINCT brand FROM products WHERE is_active = 1 AND brand != '' ORDER BY brand"
    )
    return [row["brand"] for row in rows]


def product_count() -> int:
    return int(fetch_value("SELECT COUNT(*) FROM products WHERE is_active = 1", default=0) or 0)


# ------------------------------------------------------------------ reviews ---
def reviews_for(slug: str, include_pending: bool = False) -> list[dict[str, Any]]:
    if include_pending:
        rows = fetch_all(
            "SELECT * FROM reviews WHERE product_slug = ? ORDER BY created_at DESC", (slug,)
        )
    else:
        rows = fetch_all(
            "SELECT * FROM reviews WHERE product_slug = ? AND is_approved = 1"
            " ORDER BY created_at DESC",
            (slug,),
        )
    return [dict(row) for row in rows]


def sample_reviews(limit: int = 4) -> list[dict[str, Any]]:
    rows = fetch_all(
        "SELECT * FROM reviews WHERE is_approved = 1 ORDER BY is_sample DESC, created_at DESC LIMIT ?",
        (limit,),
    )
    return [dict(row) for row in rows]


def rating_summary(slug: str) -> dict[str, Any]:
    """Ratings come only from approved, non-sample reviews."""
    row = fetch_one(
        "SELECT COUNT(*) AS total, AVG(rating) AS average FROM reviews"
        " WHERE product_slug = ? AND is_approved = 1 AND is_sample = 0",
        (slug,),
    )
    total = int(row["total"] or 0) if row else 0
    average = round(float(row["average"]), 1) if row and row["average"] else None
    return {"total": total, "average": average}


def list_reviews() -> list[dict[str, Any]]:
    rows = fetch_all("SELECT * FROM reviews ORDER BY created_at DESC")
    return [dict(row) for row in rows]


# ----------------------------------------------------------------- articles ---
def list_articles(kind: str | None = None, include_drafts: bool = False) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if kind:
        clauses.append("kind = ?")
        params.append(kind)
    if not include_drafts:
        clauses.append("is_published = 1")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = fetch_all(f"SELECT * FROM articles {where} ORDER BY sort_order ASC, id ASC", params)
    return [dict(row) for row in rows]


def get_article(slug: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM articles WHERE slug = ?", (slug,))
    return dict(row) if row else None


def get_article_by_id(article_id: int) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM articles WHERE id = ?", (article_id,))
    return dict(row) if row else None


# ------------------------------------------------------------------ banners ---
def get_banner(key: str) -> dict[str, Any]:
    row = fetch_one("SELECT * FROM banners WHERE key = ?", (key,))
    return dict(row) if row else {}


def list_banners() -> list[dict[str, Any]]:
    return [dict(row) for row in fetch_all("SELECT * FROM banners ORDER BY id ASC")]


# ------------------------------------------------------------------ coupons ---
def find_coupon(code: str) -> dict[str, Any] | None:
    row = fetch_one(
        "SELECT * FROM coupons WHERE UPPER(code) = UPPER(?) AND is_active = 1", (code.strip(),)
    )
    return dict(row) if row else None


def list_coupons() -> list[dict[str, Any]]:
    return [dict(row) for row in fetch_all("SELECT * FROM coupons ORDER BY id DESC")]


def coupon_discount(coupon: dict[str, Any], subtotal: int) -> int:
    percent = int(coupon.get("percent") or 0)
    amount = int(coupon.get("amount") or 0)
    discount = 0
    if percent:
        discount += subtotal * percent // 100
    if amount:
        discount += amount
    return min(discount, subtotal)


# ------------------------------------------------------------------- orders ---
def create_order(
    *,
    items: list[dict[str, Any]],
    customer: dict[str, str],
    payment_method: str,
    coupon_code: str = "",
    discount: int = 0,
    shipping_cost: int = 0,
    user_id: int | None = None,
) -> dict[str, Any]:
    subtotal = sum(int(item["price"]) * int(item["quantity"]) for item in items)
    total = max(subtotal - discount, 0) + shipping_cost
    code = make_order_code()
    order_id = execute(
        """
        INSERT INTO orders(
            code, user_id, full_name, phone, email, province, city, address, postal_code,
            note, payment_method, coupon_code, discount, shipping_cost, subtotal, total, status
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
        """,
        (
            code,
            user_id,
            customer.get("full_name", ""),
            customer.get("phone", ""),
            customer.get("email", ""),
            customer.get("province", ""),
            customer.get("city", ""),
            customer.get("address", ""),
            customer.get("postal_code", ""),
            customer.get("note", ""),
            payment_method,
            coupon_code,
            discount,
            shipping_cost,
            subtotal,
            total,
        ),
    )
    for item in items:
        execute(
            "INSERT INTO order_items(order_id, product_id, name, slug, image, price, quantity)"
            " VALUES(?, ?, ?, ?, ?, ?, ?)",
            (
                order_id,
                item.get("product_id"),
                item["name"],
                item.get("slug", ""),
                item.get("image", ""),
                int(item["price"]),
                int(item["quantity"]),
            ),
        )
    return get_order_by_id(order_id) or {}


def get_order_by_id(order_id: int) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM orders WHERE id = ?", (order_id,))
    return _decode_order(row) if row else None


def get_order(code: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM orders WHERE UPPER(code) = UPPER(?)", (code.strip(),))
    return _decode_order(row) if row else None


def _decode_order(row: Any) -> dict[str, Any]:
    order = dict(row)
    order["status_label"] = order_status_label(order.get("status"))
    order["items"] = [dict(item) for item in fetch_all(
        "SELECT * FROM order_items WHERE order_id = ? ORDER BY id ASC", (order["id"],)
    )]
    order["item_count"] = sum(int(item["quantity"]) for item in order["items"])
    return order


def list_orders(status: str | None = None) -> list[dict[str, Any]]:
    if status:
        rows = fetch_all(
            "SELECT * FROM orders WHERE status = ? ORDER BY created_at DESC, id DESC", (status,)
        )
    else:
        rows = fetch_all("SELECT * FROM orders ORDER BY created_at DESC, id DESC")
    return [_decode_order(row) for row in rows]


def orders_for_user(user_id: int) -> list[dict[str, Any]]:
    rows = fetch_all(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC, id DESC", (user_id,)
    )
    return [_decode_order(row) for row in rows]


def update_order_status(order_id: int, status: str) -> None:
    execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))


def order_stats() -> dict[str, int]:
    return {
        "total": int(fetch_value("SELECT COUNT(*) FROM orders", default=0) or 0),
        "pending": int(
            fetch_value("SELECT COUNT(*) FROM orders WHERE status = 'pending'", default=0) or 0
        ),
        "revenue": int(
            fetch_value(
                "SELECT COALESCE(SUM(total), 0) FROM orders WHERE status != 'cancelled'", default=0
            )
            or 0
        ),
    }


# -------------------------------------------------------------------- users ---
def find_user(email: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email.strip(),))
    return dict(row) if row else None


def get_user(user_id: int) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM users WHERE id = ?", (user_id,))
    return dict(row) if row else None


def list_users() -> list[dict[str, Any]]:
    return [dict(row) for row in fetch_all("SELECT * FROM users ORDER BY created_at DESC")]


def customer_count() -> int:
    return int(
        fetch_value("SELECT COUNT(*) FROM users WHERE role = 'customer'", default=0) or 0
    )


# --------------------------------------------------------------- newsletter ---
def add_newsletter(email: str) -> bool:
    email = email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return False
    execute("INSERT OR IGNORE INTO newsletter(email) VALUES(?)", (email,))
    return True


def list_newsletter() -> list[dict[str, Any]]:
    return [dict(row) for row in fetch_all("SELECT * FROM newsletter ORDER BY created_at DESC")]


def add_contact_message(full_name: str, phone: str, email: str, message: str) -> None:
    execute(
        "INSERT INTO contact_messages(full_name, phone, email, message) VALUES(?, ?, ?, ?)",
        (full_name, phone, email, message),
    )


def list_contact_messages() -> list[dict[str, Any]]:
    return [dict(row) for row in fetch_all("SELECT * FROM contact_messages ORDER BY id DESC")]

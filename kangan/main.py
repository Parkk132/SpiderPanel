"""Public storefront routes."""

from __future__ import annotations

import secrets
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from . import db as store_db
from .security import (
    CART_COOKIE,
    COMPARE_COOKIE,
    FAV_COOKIE,
    ORDERS_COOKIE,
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    dumps,
    hash_password,
    valid_csrf,
    verify_password,
)
from .web import (
    ERROR_MESSAGES,
    cart_totals,
    clear_cookie,
    current_user,
    normalize_phone,
    read_cart,
    read_id_list,
    read_orders,
    render,
    save_cart,
    save_ids,
    session_cookie,
    set_cookie,
    valid_phone,
)

router = APIRouter()

COMPARE_FIELDS = [
    "برند",
    "مدل",
    "نوع مودم",
    "نسل شبکه",
    "باندهای فرکانسی",
    "استاندارد وای‌فای",
    "تعداد پورت‌های LAN",
    "تعداد کاربران هم‌زمان",
    "قابلیت اتصال آنتن خارجی",
]

TRUST_ITEMS = [
    ("shield", "ضمانت اصالت کالا", "خرید با اطمینان و خیال آسوده"),
    ("headset", "مشاوره تخصصی", "انتخاب مودم مناسب نیاز شما"),
    ("truck", "ارسال سفارش", "ارسال سفارش به سراسر کشور"),
    ("support", "پشتیبانی مشتریان", "همراه شما قبل و بعد از خرید"),
]

WHY_ITEMS = [
    ("shield", "اصالت کالا", "محصولات با مشخصات واقعی و اطلاعات شفاف معرفی می‌شوند."),
    ("headset", "مشاوره تخصصی", "پیش از خرید، بهترین گزینه برای نیاز شما پیشنهاد می‌شود."),
    ("tag", "قیمت‌گذاری شفاف", "قیمت هر محصول به‌صورت روشن و بدون هزینه پنهان اعلام می‌شود."),
    ("truck", "ارسال سفارش", "سفارش شما برای ارسال به سراسر کشور آماده می‌شود."),
    ("support", "پشتیبانی مشتریان", "پس از خرید هم در کنار شما هستیم."),
    ("chart", "اطلاعات فنی دقیق", "مشخصات نامشخص به‌جای حدس، با عنوان «اطلاعات تکمیلی به‌زودی» نمایش داده می‌شود."),
]


def wants_json(request: Request) -> bool:
    return request.headers.get("x-requested-with") == "fetch"


def safe_next(target: str | None, fallback: str = "/cart") -> str:
    if not target or not target.startswith("/") or target.startswith("//"):
        return fallback
    return target


def with_flash(target: str, key: str, value: str) -> str:
    separator = "&" if "?" in target else "?"
    return f"{target}{separator}{key}={value}"


def csrf_failure(request: Request):
    if wants_json(request):
        return JSONResponse({"ok": False, "message": ERROR_MESSAGES["csrf"]}, status_code=400)
    return RedirectResponse("/?err=csrf", status_code=303)


def card(conn, row) -> dict:
    rating, reviews = store_db.genuine_rating(conn, row["id"])
    return {
        "p": row,
        "image": store_db.product_images(row)[0],
        "rating": rating,
        "reviews": reviews,
    }


@router.get("/")
def home(request: Request):
    with store_db.db() as conn:
        rows = store_db.list_products(conn, limit=4)
        cards = [card(conn, row) for row in rows]
        blog = store_db.articles(conn, "blog")[:5]
        guides = store_db.articles(conn, "guide")
        testimonials = store_db.sample_testimonials(conn, 3)
        settings = store_db.load_settings(conn)
        stats = {
            "products": conn.execute(
                "SELECT COUNT(*) AS n FROM products WHERE is_active = 1"
            ).fetchone()["n"],
            "orders": conn.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"],
            "customers": conn.execute(
                "SELECT COUNT(*) AS n FROM users WHERE is_admin = 0"
            ).fetchone()["n"],
            "years": settings.get("years_active", ""),
        }
    return render(
        request,
        "home.html",
        cards=cards,
        blog=blog,
        guides=guides,
        testimonials=testimonials,
        stats=stats,
        trust_items=TRUST_ITEMS,
        why_items=WHY_ITEMS,
    )


@router.get("/shop")
def shop(
    request: Request,
    category: str = "",
    q: str = "",
    network: str = "",
    brand: str = "",
    sort: str = "",
):
    with store_db.db() as conn:
        rows = store_db.list_products(
            conn,
            category=category or None,
            q=q or None,
            network=network or None,
            brand=brand or None,
            sort=sort or None,
        )
        cards = [card(conn, row) for row in rows]
        brand_list = store_db.brands(conn)
        active_category = store_db.category_by_slug(conn, category) if category else None
    return render(
        request,
        "shop.html",
        cards=cards,
        brands=brand_list,
        active_category=active_category,
        filters={"category": category, "q": q, "network": network, "brand": brand, "sort": sort},
        meta_title=active_category["name"] if active_category else "فروشگاه مودم",
    )


@router.get("/product/{slug}")
def product_page(request: Request, slug: str):
    with store_db.db() as conn:
        product = store_db.product_by_slug(conn, slug)
        if not product:
            raise HTTPException(status_code=404)
        images = store_db.product_images(product)
        specs = store_db.product_specs(product)
        features = store_db.product_features(product)
        reviews = store_db.reviews_for(conn, product["id"])
        rating, review_count = store_db.genuine_rating(conn, product["id"])
        related_rows = store_db.list_products(conn, limit=4)
        related = [card(conn, row) for row in related_rows if row["id"] != product["id"]][:2]
        compare_ids = read_id_list(request, COMPARE_COOKIE)
    return render(
        request,
        "product.html",
        product=product,
        images=images,
        specs=specs,
        features=features,
        reviews=reviews,
        rating=rating,
        review_count=review_count,
        related=related,
        in_compare=product["id"] in compare_ids,
        meta_title=product["name"],
        meta_description=product["short_desc"],
    )


@router.post("/product/{slug}/review")
def product_review(
    request: Request,
    slug: str,
    author: str = Form(""),
    rating: int = Form(5),
    body: str = Form(""),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return csrf_failure(request)
    if len(author.strip()) < 2 or len(body.strip()) < 10:
        return RedirectResponse(f"/product/{slug}?err=required", status_code=303)
    with store_db.db() as conn:
        product = store_db.product_by_slug(conn, slug)
        if not product:
            raise HTTPException(status_code=404)
        conn.execute(
            "INSERT INTO reviews (product_id, author, rating, body, status, is_sample, created_at) "
            "VALUES (?, ?, ?, ?, 'pending', 0, ?)",
            (
                product["id"],
                author.strip()[:60],
                max(1, min(int(rating), 5)),
                body.strip()[:800],
                store_db.now(),
            ),
        )
    return RedirectResponse(f"/product/{slug}?ok=review-sent", status_code=303)


@router.post("/cart/add")
def cart_add(
    request: Request,
    product_id: int = Form(...),
    qty: int = Form(1),
    next: str = Form("/cart"),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return csrf_failure(request)
    cart = read_cart(request)
    added = False
    with store_db.db() as conn:
        product = conn.execute(
            "SELECT id, stock FROM products WHERE id = ? AND is_active = 1", (product_id,)
        ).fetchone()
    if product:
        limit = max(1, min(int(product["stock"] or 1), 10))
        cart[product_id] = min(cart.get(product_id, 0) + max(1, qty), limit)
        added = True
    if wants_json(request):
        response = JSONResponse(
            {
                "ok": added,
                "cart_count": sum(cart.values()),
                "message": "محصول به سبد خرید اضافه شد." if added else "این محصول موجود نیست.",
            }
        )
    else:
        target = safe_next(next)
        response = RedirectResponse(with_flash(target, "ok", "cart-added"), status_code=303)
    save_cart(response, cart)
    return response


@router.post("/cart/update")
def cart_update(
    request: Request,
    product_id: int = Form(...),
    qty: int = Form(1),
    next: str = Form("/cart"),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return csrf_failure(request)
    cart = read_cart(request)
    if qty <= 0:
        cart.pop(product_id, None)
    else:
        cart[product_id] = min(qty, 10)
    if wants_json(request):
        response = JSONResponse({"ok": True, "cart_count": sum(cart.values())})
    else:
        target = safe_next(next)
        response = RedirectResponse(with_flash(target, "ok", "cart-updated"), status_code=303)
    save_cart(response, cart)
    return response


@router.post("/cart/remove")
def cart_remove(
    request: Request,
    product_id: int = Form(...),
    next: str = Form("/cart"),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return csrf_failure(request)
    cart = read_cart(request)
    cart.pop(product_id, None)
    if wants_json(request):
        response = JSONResponse({"ok": True, "cart_count": sum(cart.values())})
    else:
        target = safe_next(next)
        response = RedirectResponse(with_flash(target, "ok", "cart-removed"), status_code=303)
    save_cart(response, cart)
    return response


@router.get("/cart")
def cart_page(request: Request):
    with store_db.db() as conn:
        totals = cart_totals(request, conn)
    return render(request, "cart.html", totals=totals)


@router.get("/favorites")
def favorites_page(request: Request):
    ids = read_id_list(request, FAV_COOKIE)
    cards = []
    if ids:
        with store_db.db() as conn:
            placeholders = ",".join("?" * len(ids))
            rows = conn.execute(
                f"SELECT * FROM products WHERE id IN ({placeholders}) AND is_active = 1", ids
            ).fetchall()
            cards = [card(conn, row) for row in rows]
    return render(request, "favorites.html", cards=cards)


@router.post("/favorites/toggle")
def favorites_toggle(
    request: Request,
    product_id: int = Form(...),
    next: str = Form("/favorites"),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return csrf_failure(request)
    ids = read_id_list(request, FAV_COOKIE)
    if product_id in ids:
        ids.remove(product_id)
        active = False
    else:
        ids.insert(0, product_id)
        active = True
    ids = ids[:50]
    if wants_json(request):
        response = JSONResponse({"ok": True, "active": active, "fav_count": len(ids)})
    else:
        target = safe_next(next)
        response = RedirectResponse(target, status_code=303)
    save_ids(response, FAV_COOKIE, ids)
    return response


@router.get("/compare")
def compare_page(request: Request):
    ids = read_id_list(request, COMPARE_COOKIE)
    products = []
    if ids:
        with store_db.db() as conn:
            placeholders = ",".join("?" * len(ids))
            rows = conn.execute(
                f"SELECT * FROM products WHERE id IN ({placeholders}) AND is_active = 1", ids
            ).fetchall()
            by_id = {row["id"]: row for row in rows}
            products = [by_id[i] for i in ids if i in by_id]
    with store_db.db() as conn:
        options = store_db.list_products(conn, limit=4)
    return render(
        request,
        "compare.html",
        products=products,
        options=options,
        fields=COMPARE_FIELDS,
    )


@router.post("/compare/toggle")
def compare_toggle(
    request: Request,
    product_id: int = Form(...),
    next: str = Form("/compare"),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return csrf_failure(request)
    ids = read_id_list(request, COMPARE_COOKIE)
    if product_id in ids:
        ids.remove(product_id)
        active = False
    else:
        if len(ids) >= 4:
            ids.pop()
        ids.append(product_id)
        active = True
    if wants_json(request):
        response = JSONResponse({"ok": True, "active": active, "compare_count": len(ids)})
    else:
        target = safe_next(next)
        response = RedirectResponse(target, status_code=303)
    save_ids(response, COMPARE_COOKIE, ids)
    return response


@router.get("/checkout")
def checkout_page(request: Request, code: str = ""):
    with store_db.db() as conn:
        discount = store_db.find_discount(conn, code)
        totals = cart_totals(request, conn, discount)
        user = current_user(request, conn)
    if not totals["lines"]:
        return RedirectResponse("/cart?err=empty-cart", status_code=303)
    return render(
        request,
        "checkout.html",
        totals=totals,
        discount=discount,
        discount_code=discount["code"] if discount else "",
        invalid_discount=bool(code) and not discount,
        form={},
        form_error="",
        user=user,
        meta_title="تکمیل سفارش",
    )


@router.post("/checkout")
def checkout_submit(
    request: Request,
    name: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    province: str = Form(""),
    city: str = Form(""),
    address: str = Form(""),
    postal_code: str = Form(""),
    note: str = Form(""),
    discount_code: str = Form(""),
    csrf: str = Form(""),
):
    form = {
        "name": name,
        "phone": phone,
        "email": email,
        "province": province,
        "city": city,
        "address": address,
        "postal_code": postal_code,
        "note": note,
    }
    with store_db.db() as conn:
        discount = store_db.find_discount(conn, discount_code)
        totals = cart_totals(request, conn, discount)
        user = current_user(request, conn)

    if not totals["lines"]:
        return RedirectResponse("/cart?err=empty-cart", status_code=303)

    error = ""
    if not valid_csrf(request, csrf):
        error = ERROR_MESSAGES["csrf"]
    elif len(name.strip()) < 3 or not city.strip() or len(address.strip()) < 10:
        error = ERROR_MESSAGES["required"]
    elif not valid_phone(phone):
        error = ERROR_MESSAGES["phone"]

    if error:
        return render(
            request,
            "checkout.html",
            totals=totals,
            discount=discount,
            discount_code=discount["code"] if discount else "",
            invalid_discount=False,
            form=form,
            form_error=error,
            user=user,
            status_code=400,
        )

    code = "KM" + secrets.token_hex(3).upper()
    stamp = store_db.now()
    with store_db.db() as conn:
        cursor = conn.execute(
            "INSERT INTO orders (code, user_id, customer_name, phone, email, province, city, "
            "address, postal_code, note, subtotal, discount_code, discount_amount, shipping, "
            "total, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
            (
                code,
                user["id"] if user else None,
                name.strip()[:80],
                normalize_phone(phone),
                email.strip()[:120],
                province.strip()[:60],
                city.strip()[:60],
                address.strip()[:400],
                postal_code.strip()[:20],
                note.strip()[:400],
                totals["subtotal"],
                discount["code"] if discount else "",
                totals["discount"],
                totals["shipping"],
                totals["total"],
                stamp,
                stamp,
            ),
        )
        order_id = cursor.lastrowid
        for line in totals["lines"]:
            conn.execute(
                "INSERT INTO order_items (order_id, product_id, name, price, qty) "
                "VALUES (?, ?, ?, ?, ?)",
                (order_id, line["product"]["id"], line["product"]["name"], line["price"], line["qty"]),
            )
            conn.execute(
                "UPDATE products SET stock = MAX(0, stock - ?) WHERE id = ?",
                (line["qty"], line["product"]["id"]),
            )

    codes = read_orders(request)
    codes.insert(0, code)
    response = RedirectResponse(f"/order/{code}?ok=order-placed", status_code=303)
    set_cookie(response, ORDERS_COOKIE, dumps({"codes": codes[:20]}))
    clear_cookie(response, CART_COOKIE)
    return response


@router.get("/order/{code}")
def order_page(request: Request, code: str):
    with store_db.db() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE code = ?", (code.strip().upper(),)
        ).fetchone()
        if not order:
            raise HTTPException(status_code=404)
        items = conn.execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (order["id"],)
        ).fetchall()
        user = current_user(request, conn)
    allowed = (
        order["code"] in read_orders(request)
        or (user and (user["id"] == order["user_id"] or user["is_admin"]))
    )
    if not allowed:
        return render(
            request,
            "track.html",
            error="برای مشاهده این سفارش، کد رهگیری و شماره تماس خود را وارد کنید.",
            code=order["code"],
            order=None,
        )
    return render(request, "order.html", order=order, items=items, meta_title=f"سفارش {order['code']}")


@router.get("/track")
def track_page(request: Request, code: str = ""):
    return render(request, "track.html", code=code, order=None, meta_title="پیگیری سفارش")


@router.post("/track")
def track_submit(request: Request, code: str = Form(""), phone: str = Form("")):
    with store_db.db() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE code = ? AND phone = ?",
            (code.strip().upper(), normalize_phone(phone)),
        ).fetchone()
    if not order:
        return RedirectResponse(
            f"/track?err=order-not-found&code={quote(code.strip())}", status_code=303
        )
    codes = read_orders(request)
    if order["code"] not in codes:
        codes.insert(0, order["code"])
    response = RedirectResponse(f"/order/{order['code']}", status_code=303)
    set_cookie(response, ORDERS_COOKIE, dumps({"codes": codes[:20]}))
    return response


@router.get("/account")
def account_page(request: Request):
    with store_db.db() as conn:
        user = current_user(request, conn)
        orders = []
        favs = []
        if user:
            orders = conn.execute(
                "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (user["id"],)
            ).fetchall()
            ids = read_id_list(request, FAV_COOKIE)
            if ids:
                placeholders = ",".join("?" * len(ids))
                favs = conn.execute(
                    f"SELECT * FROM products WHERE id IN ({placeholders}) AND is_active = 1", ids
                ).fetchall()
    return render(
        request,
        "account.html",
        account_user=user,
        orders=orders,
        favorites=favs,
        meta_title="حساب کاربری",
    )


@router.post("/account/login")
def account_login(request: Request, email: str = Form(""), password: str = Form(""), csrf: str = Form("")):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/account?err=csrf", status_code=303)
    with store_db.db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE lower(email) = lower(?)", (email.strip(),)
        ).fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        return RedirectResponse("/account?err=credentials", status_code=303)
    response = RedirectResponse("/account?ok=signed-in", status_code=303)
    set_cookie(response, SESSION_COOKIE, session_cookie(row["id"]), SESSION_MAX_AGE)
    return response


@router.post("/account/register")
def account_register(
    request: Request,
    name: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    password: str = Form(""),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/account?err=csrf", status_code=303)
    email = email.strip().lower()
    if "@" not in email or "." not in email:
        return RedirectResponse("/account?err=email", status_code=303)
    if len(password) < 6:
        return RedirectResponse("/account?err=password", status_code=303)
    if len(name.strip()) < 3:
        return RedirectResponse("/account?err=required", status_code=303)
    with store_db.db() as conn:
        exists = conn.execute("SELECT id FROM users WHERE lower(email) = ?", (email,)).fetchone()
        if exists:
            return RedirectResponse("/account?err=email-taken", status_code=303)
        cursor = conn.execute(
            "INSERT INTO users (name, email, phone, password_hash, is_admin, created_at) "
            "VALUES (?, ?, ?, ?, 0, ?)",
            (
                name.strip()[:80],
                email,
                normalize_phone(phone)[:20],
                hash_password(password),
                store_db.now(),
            ),
        )
        user_id = cursor.lastrowid
    response = RedirectResponse("/account?ok=registered", status_code=303)
    set_cookie(response, SESSION_COOKIE, session_cookie(user_id), SESSION_MAX_AGE)
    return response


@router.post("/account/logout")
def account_logout(request: Request, csrf: str = Form("")):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/?err=csrf", status_code=303)
    response = RedirectResponse("/?ok=signed-out", status_code=303)
    clear_cookie(response, SESSION_COOKIE)
    return response


@router.post("/account/profile")
def account_profile(
    request: Request,
    name: str = Form(""),
    phone: str = Form(""),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/account?err=csrf", status_code=303)
    with store_db.db() as conn:
        user = current_user(request, conn)
        if not user:
            return RedirectResponse("/account?err=login-required", status_code=303)
        conn.execute(
            "UPDATE users SET name = ?, phone = ? WHERE id = ?",
            (name.strip()[:80] or user["name"], normalize_phone(phone)[:20], user["id"]),
        )
    return RedirectResponse("/account?ok=profile-saved", status_code=303)


@router.get("/blog")
def blog_list(request: Request):
    with store_db.db() as conn:
        posts = store_db.articles(conn, "blog")
    return render(request, "articles.html", posts=posts, heading="دنیای اینترنت و تکنولوژی", meta_title="بلاگ کنگان مودم")


@router.get("/guides")
def guide_list(request: Request):
    with store_db.db() as conn:
        posts = store_db.articles(conn, "guide")
    return render(request, "articles.html", posts=posts, heading="راهنمای خرید مودم", meta_title="راهنمای خرید")


@router.get("/blog/{slug}")
def blog_post(request: Request, slug: str):
    return _article(request, slug, "blog")


@router.get("/guides/{slug}")
def guide_post(request: Request, slug: str):
    return _article(request, slug, "guide")


def _article(request: Request, slug: str, kind: str):
    with store_db.db() as conn:
        post = store_db.article_by_slug(conn, slug)
        if not post or post["kind"] != kind:
            raise HTTPException(status_code=404)
        others = [row for row in store_db.articles(conn, kind) if row["slug"] != slug][:3]
    paragraphs = [p.strip() for p in (post["body"] or "").split("\n\n") if p.strip()]
    return render(
        request,
        "article.html",
        post=post,
        paragraphs=paragraphs,
        others=others,
        meta_title=post["title"],
        meta_description=post["excerpt"],
    )


@router.get("/about")
def about(request: Request):
    return render(request, "about.html", meta_title="درباره کنگان مودم")


@router.get("/faq")
def faq(request: Request):
    return render(request, "faq.html", meta_title="سوالات متداول")


@router.get("/contact")
def contact(request: Request):
    return render(request, "contact.html", meta_title="تماس با ما")


@router.post("/contact")
def contact_submit(
    request: Request,
    name: str = Form(""),
    phone: str = Form(""),
    body: str = Form(""),
    csrf: str = Form(""),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/contact?err=csrf", status_code=303)
    if len(name.strip()) < 3 or len(body.strip()) < 10:
        return RedirectResponse("/contact?err=required", status_code=303)
    with store_db.db() as conn:
        conn.execute(
            "INSERT INTO messages (name, phone, body, created_at) VALUES (?, ?, ?, ?)",
            (name.strip()[:80], normalize_phone(phone)[:20], body.strip()[:1000], store_db.now()),
        )
    return RedirectResponse("/contact?ok=message-sent", status_code=303)


@router.post("/newsletter")
def newsletter(request: Request, email: str = Form(""), csrf: str = Form("")):
    if not valid_csrf(request, csrf):
        return csrf_failure(request)
    email = email.strip().lower()
    valid = "@" in email and "." in email.split("@")[-1] and len(email) <= 120
    if valid:
        with store_db.db() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO newsletter (email, created_at) VALUES (?, ?)",
                (email, store_db.now()),
            )
    message = "ایمیل شما در خبرنامه ثبت شد." if valid else ERROR_MESSAGES["email"]
    if wants_json(request):
        return JSONResponse({"ok": valid, "message": message}, status_code=200 if valid else 400)
    return RedirectResponse(with_flash("/", "ok" if valid else "err", "subscribed" if valid else "email"), status_code=303)

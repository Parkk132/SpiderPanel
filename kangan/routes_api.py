"""Small JSON endpoints used by the client-side cart, favourites and forms."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from kangan import repo
from kangan.csrf import verify_csrf
from kangan.formatting import money, to_persian


router = APIRouter(prefix="/api")


def _card(product: dict) -> dict:
    return {
        "id": product["id"],
        "slug": product["slug"],
        "name": product["name"],
        "brand": product["brand"],
        "price": product["price"],
        "price_display": money(product["price"]),
        "old_price": product.get("old_price"),
        "old_price_display": money(product.get("old_price")) if product.get("old_price") else "",
        "image": product["image"],
        "stock": product["stock"],
        "stock_label": product["stock_label"],
        "url": f"/product/{product['slug']}",
    }


@router.get("/products")
def api_products() -> JSONResponse:
    products = repo.list_products()
    return JSONResponse({"products": [_card(product) for product in products]})


@router.post("/newsletter")
async def api_newsletter(request: Request) -> JSONResponse:
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))
    email = str(form.get("email", "")).strip()
    if repo.add_newsletter(email):
        return JSONResponse(
            {"ok": True, "message": "عضویت شما در خبرنامه کنگان مودم ثبت شد."}
        )
    return JSONResponse(
        {"ok": False, "message": "آدرس ایمیل معتبر نیست. لطفاً دوباره بررسی کنید."},
        status_code=400,
    )


@router.post("/reviews")
async def api_review(request: Request) -> JSONResponse:
    form = await request.form()
    verify_csrf(request, form.get("csrf_token"))
    slug = str(form.get("product_slug", "")).strip()
    name = str(form.get("customer_name", "")).strip()
    body = str(form.get("body", "")).strip()
    try:
        rating = max(1, min(5, int(form.get("rating", 5))))
    except (TypeError, ValueError):
        rating = 5
    product = repo.get_product(slug)
    if not product or len(name) < 2 or len(body) < 10:
        return JSONResponse(
            {"ok": False, "message": "نام و متن نظر را کامل وارد کنید."}, status_code=400
        )
    from kangan.db import execute

    execute(
        "INSERT INTO reviews(product_slug, customer_name, product_label, rating, body,"
        " is_approved, is_sample) VALUES(?, ?, ?, ?, ?, 0, 0)",
        (slug, name, product["name"], rating, body),
    )
    return JSONResponse(
        {
            "ok": True,
            "message": "نظر شما ثبت شد و پس از بررسی در صفحه محصول نمایش داده می‌شود.",
            "count": to_persian(repo.rating_summary(slug)["total"]),
        }
    )

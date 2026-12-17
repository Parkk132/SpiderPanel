"""Public storefront routes."""

from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from kangan import content, repo
from kangan.web import build_context, templates
from kangan.formatting import digits_to_ascii, toman


router = APIRouter()


def _stats() -> dict[str, str] | None:
    settings = repo.get_settings()
    if settings.get("stats_enabled") != "1":
        return None
    values = {
        "products": settings.get("stat_products", ""),
        "orders": settings.get("stat_orders", ""),
        "customers": settings.get("stat_customers", ""),
        "years": settings.get("stat_years", ""),
    }
    if not any(value.strip() for value in values.values()):
        return None
    return values


@router.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    featured = repo.list_products(featured_only=True, limit=4)
    catalog = repo.list_products(limit=8)
    return templates.TemplateResponse(
        "home.html",
        build_context(
            request,
            page_title="کنگان مودم | فروشگاه تخصصی مودم سیم‌کارتی 4G و 5G",
            featured=featured,
            catalog=catalog,
            hero_products=repo.products_by_slugs(["zlt-x28", "huawei-h155-381"]),
            trust=content.TRUST_HIGHLIGHTS,
            why_features=content.WHY_FEATURES,
            faqs=content.FAQ_ITEMS,
            guides=repo.list_articles("guide"),
            articles=repo.list_articles("blog")[:5],
            promo=repo.get_banner("promo-5g"),
            reviews=repo.sample_reviews(4),
            stats=_stats(),
            compare_fields=content.COMPARE_FIELDS,
            compare_products=repo.products_by_slugs(["zlt-x28", "huawei-h155-381"]),
            body_class="page-home",
        ),
    )


@router.get("/shop", response_class=HTMLResponse)
def shop(
    request: Request,
    q: str = "",
    gen: str = "",
    cat: str = "",
    brand: str = "",
    sort: str = "newest",
    view: str = "grid",
) -> HTMLResponse:
    products = repo.list_products(
        q=q or None,
        gen=gen or None,
        category=cat or None,
        brand=brand or None,
        sort=sort if sort in repo.SORTS else "newest",
    )
    active_category = repo.get_category(cat) if cat else None
    heading = "فروشگاه کنگان مودم"
    if gen == "5g":
        heading = "مودم‌های 5G"
    elif gen == "4g":
        heading = "مودم‌های 4G"
    elif active_category:
        heading = active_category["title"]

    return templates.TemplateResponse(
        "shop.html",
        build_context(
            request,
            page_title=f"{heading} | کنگان مودم",
            products=products,
            brands=repo.list_brands(),
            filters={"q": q, "gen": gen, "cat": cat, "brand": brand, "sort": sort, "view": view},
            active_category=active_category,
            heading=heading,
            result_count=len(products),
            body_class="page-shop",
        ),
    )


@router.get("/product/{slug}", response_class=HTMLResponse)
def product_detail(request: Request, slug: str) -> HTMLResponse:
    product = repo.get_product(slug)
    if not product:
        raise HTTPException(status_code=404)
    reviews = repo.reviews_for(slug)
    return templates.TemplateResponse(
        "product.html",
        build_context(
            request,
            page_title=f"{product['name']} | کنگان مودم",
            page_description=product["short_description"],
            product=product,
            reviews=reviews,
            rating=repo.rating_summary(slug),
            related=repo.related_products(product),
            body_class="page-product",
        ),
    )


@router.get("/compare", response_class=HTMLResponse)
def compare(request: Request, ids: str = "") -> HTMLResponse:
    selected = [slug for slug in ids.split(",") if slug] if ids else ["zlt-x28", "huawei-h155-381"]
    products = repo.products_by_slugs(selected[:3])
    return templates.TemplateResponse(
        "compare.html",
        build_context(
            request,
            page_title="مقایسه محصولات | کنگان مودم",
            products=products,
            all_products=repo.list_products(),
            compare_fields=content.COMPARE_FIELDS,
            body_class="page-compare",
        ),
    )


@router.get("/guides", response_class=HTMLResponse)
def guides_index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "guides.html",
        build_context(
            request,
            page_title="راهنمای خرید مودم | کنگان مودم",
            guides=repo.list_articles("guide"),
            articles=repo.list_articles("blog"),
            body_class="page-guides",
        ),
    )


@router.get("/guides/{slug}", response_class=HTMLResponse)
def guide_detail(request: Request, slug: str) -> HTMLResponse:
    article = repo.get_article(slug)
    if not article or article["kind"] != "guide":
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        "article.html",
        build_context(
            request,
            page_title=f"{article['title']} | کنگان مودم",
            page_description=article["excerpt"],
            article=article,
            more=repo.list_articles("guide"),
            body_class="page-article",
        ),
    )


@router.get("/blog", response_class=HTMLResponse)
def blog_index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "blog.html",
        build_context(
            request,
            page_title="دنیای اینترنت و تکنولوژی | کنگان مودم",
            articles=repo.list_articles("blog"),
            body_class="page-blog",
        ),
    )


@router.get("/blog/{slug}", response_class=HTMLResponse)
def blog_detail(request: Request, slug: str) -> HTMLResponse:
    article = repo.get_article(slug)
    if not article or article["kind"] != "blog":
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        "article.html",
        build_context(
            request,
            page_title=f"{article['title']} | کنگان مودم",
            page_description=article["excerpt"],
            article=article,
            more=repo.list_articles("blog"),
            body_class="page-article",
        ),
    )


@router.get("/about", response_class=HTMLResponse)
def about(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "about.html",
        build_context(
            request,
            page_title="درباره کنگان مودم",
            why_features=content.WHY_FEATURES,
            trust=content.TRUST_HIGHLIGHTS,
            body_class="page-about",
        ),
    )


@router.get("/faq", response_class=HTMLResponse)
def faq(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "faq.html",
        build_context(
            request,
            page_title="سوالات متداول | کنگان مودم",
            faqs=content.FAQ_ITEMS,
            body_class="page-faq",
        ),
    )


@router.get("/contact", response_class=HTMLResponse)
def contact(request: Request, sent: str = "") -> HTMLResponse:
    return templates.TemplateResponse(
        "contact.html",
        build_context(
            request,
            page_title="تماس با ما | کنگان مودم",
            sent=sent == "1",
            body_class="page-contact",
        ),
    )


@router.post("/contact")
def contact_submit(
    request: Request,
    full_name: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    message: str = Form(""),
):
    if full_name.strip() and message.strip():
        repo.add_contact_message(
            full_name.strip(),
            digits_to_ascii(phone).strip(),
            email.strip(),
            message.strip(),
        )
    return RedirectResponse("/contact?sent=1", status_code=303)


@router.get("/terms", response_class=HTMLResponse)
def terms(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "terms.html",
        build_context(request, page_title="شرایط خرید | کنگان مودم", body_class="page-terms"),
    )

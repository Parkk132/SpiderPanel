"""SQLite schema, seed catalogue and query helpers for the store."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or BASE_DIR.parent / "data")
DB_PATH = Path(os.environ.get("KANGAN_DB_PATH") or DATA_DIR / "kangan.db")
UPLOAD_DIR = Path(os.environ.get("KANGAN_UPLOAD_DIR") or DATA_DIR / "uploads")

ORDER_STATUSES = {
    "pending": "در انتظار بررسی",
    "confirmed": "تأیید شده",
    "shipped": "ارسال شده",
    "delivered": "تحویل داده شده",
    "canceled": "لغو شده",
}

DEFAULT_SETTINGS = {
    "support_phone": "09055338929",
    "whatsapp_number": "989055338929",
    "instagram": "",
    "telegram": "",
    "email": "",
    "address": "",
    "shipping_cost": "0",
    "years_active": "",
    "promo_title": "نسل جدید اینترنت را تجربه کن",
    "promo_text": "با مودم‌های نسل پنجم، تجربه‌ای متفاوت از سرعت و اتصال را به خانه و محل کار خود بیاورید.",
    "promo_cta": "مشاهده مودم‌های 5G",
    "announcement": "ارسال سفارش به سراسر کشور | مشاوره خرید: ۰۹۰۵۵۳۳۸۹۲۹",
    "warranty_info": "شرایط گارانتی هر محصول در صفحه محصول و هنگام خرید اعلام می‌شود. برای اطلاعات دقیق درباره گارانتی، با پشتیبانی تماس بگیرید.",
    "shipping_info": "سفارش‌ها پس از تأیید، برای ارسال به سراسر کشور آماده می‌شوند. روش و زمان ارسال هنگام تأیید سفارش با شما هماهنگ می‌شود.",
    "footer_tagline": "اتصال هوشمند، تجربه اینترنت بهتر",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT,
    icon TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    brand TEXT,
    model TEXT,
    network TEXT,
    category_id INTEGER REFERENCES categories(id),
    price INTEGER,
    old_price INTEGER,
    stock INTEGER NOT NULL DEFAULT 0,
    badge TEXT,
    short_desc TEXT,
    description TEXT,
    specs TEXT NOT NULL DEFAULT '[]',
    features TEXT NOT NULL DEFAULT '[]',
    images TEXT NOT NULL DEFAULT '[]',
    is_featured INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    author TEXT NOT NULL,
    rating INTEGER NOT NULL DEFAULT 5,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    is_sample INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    user_id INTEGER REFERENCES users(id),
    customer_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT,
    province TEXT,
    city TEXT,
    address TEXT NOT NULL,
    postal_code TEXT,
    note TEXT,
    subtotal INTEGER NOT NULL DEFAULT 0,
    discount_code TEXT,
    discount_amount INTEGER NOT NULL DEFAULT 0,
    shipping INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER,
    name TEXT NOT NULL,
    price INTEGER NOT NULL,
    qty INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    excerpt TEXT,
    body TEXT,
    cover TEXT,
    kind TEXT NOT NULL DEFAULT 'blog',
    is_published INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS discounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    percent INTEGER NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS newsletter (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
"""


def now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _json(value, default):
    try:
        data = json.loads(value or "")
    except (ValueError, TypeError):
        return default
    return data if isinstance(data, type(default)) else default


def load_settings(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    settings = dict(DEFAULT_SETTINGS)
    settings.update({row["key"]: row["value"] for row in rows})
    return settings


def save_settings(conn: sqlite3.Connection, values: dict) -> None:
    for key, value in values.items():
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value or "")),
        )


def categories(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM categories ORDER BY sort_order, id").fetchall()


def category_by_slug(conn: sqlite3.Connection, slug: str):
    return conn.execute("SELECT * FROM categories WHERE slug = ?", (slug,)).fetchone()


def product_by_slug(conn: sqlite3.Connection, slug: str):
    return conn.execute(
        "SELECT p.*, c.name AS category_name, c.slug AS category_slug "
        "FROM products p LEFT JOIN categories c ON c.id = p.category_id "
        "WHERE p.slug = ? AND p.is_active = 1",
        (slug,),
    ).fetchone()


def product_by_id(conn: sqlite3.Connection, product_id: int):
    return conn.execute(
        "SELECT p.*, c.name AS category_name, c.slug AS category_slug "
        "FROM products p LEFT JOIN categories c ON c.id = p.category_id WHERE p.id = ?",
        (product_id,),
    ).fetchone()


def product_images(product: sqlite3.Row) -> list[str]:
    images = _json(product["images"], [])
    return images or ["/static/img/modem-placeholder.svg"]


def product_specs(product: sqlite3.Row) -> list[dict]:
    return [s for s in _json(product["specs"], []) if isinstance(s, dict)]


def product_features(product: sqlite3.Row) -> list[str]:
    return [str(f) for f in _json(product["features"], [])]


def spec_value(product: sqlite3.Row, label: str) -> str:
    for spec in product_specs(product):
        if str(spec.get("label", "")).strip() == label:
            value = str(spec.get("value", "")).strip()
            if value:
                return value
    return "اطلاعات تکمیلی به‌زودی"


def list_products(
    conn: sqlite3.Connection,
    *,
    category: str | None = None,
    q: str | None = None,
    network: str | None = None,
    brand: str | None = None,
    sort: str | None = None,
    limit: int | None = None,
) -> list[sqlite3.Row]:
    sql = (
        "SELECT p.*, c.name AS category_name, c.slug AS category_slug "
        "FROM products p LEFT JOIN categories c ON c.id = p.category_id "
        "WHERE p.is_active = 1"
    )
    params: list = []
    if category:
        sql += " AND c.slug = ?"
        params.append(category)
    if network:
        sql += " AND p.network = ?"
        params.append(network)
    if brand:
        sql += " AND p.brand = ?"
        params.append(brand)
    if q:
        sql += " AND (p.name LIKE ? OR p.brand LIKE ? OR p.model LIKE ? OR p.short_desc LIKE ?)"
        like = f"%{q.strip()}%"
        params.extend([like, like, like, like])
    order = {
        "price_asc": "p.price IS NULL, p.price ASC",
        "price_desc": "p.price IS NULL, p.price DESC",
        "name": "p.name ASC",
        "newest": "p.id DESC",
    }.get(sort or "", "p.is_featured DESC, p.id ASC")
    sql += f" ORDER BY {order}"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return conn.execute(sql, params).fetchall()


def brands(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT brand FROM products WHERE is_active = 1 AND brand IS NOT NULL AND brand != '' ORDER BY brand"
    ).fetchall()
    return [row["brand"] for row in rows]


def reviews_for(conn: sqlite3.Connection, product_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM reviews WHERE product_id = ? AND status = 'approved' "
        "ORDER BY is_sample ASC, id DESC",
        (product_id,),
    ).fetchall()


def genuine_rating(conn: sqlite3.Connection, product_id: int) -> tuple[float | None, int]:
    row = conn.execute(
        "SELECT AVG(rating) AS avg_rating, COUNT(*) AS total FROM reviews "
        "WHERE product_id = ? AND status = 'approved' AND is_sample = 0",
        (product_id,),
    ).fetchone()
    if not row or not row["total"]:
        return None, 0
    return round(float(row["avg_rating"]), 1), int(row["total"])


def sample_testimonials(conn: sqlite3.Connection, limit: int = 3) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT r.*, p.name AS product_name FROM reviews r "
        "LEFT JOIN products p ON p.id = r.product_id "
        "WHERE r.status = 'approved' AND r.is_sample = 1 ORDER BY r.id DESC LIMIT ?",
        (limit,),
    ).fetchall()


def articles(conn: sqlite3.Connection, kind: str = "blog") -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM articles WHERE kind = ? AND is_published = 1 ORDER BY id ASC",
        (kind,),
    ).fetchall()


def article_by_slug(conn: sqlite3.Connection, slug: str):
    return conn.execute(
        "SELECT * FROM articles WHERE slug = ? AND is_published = 1", (slug,)
    ).fetchone()


def find_discount(conn: sqlite3.Connection, code: str | None):
    if not code:
        return None
    return conn.execute(
        "SELECT * FROM discounts WHERE code = ? AND is_active = 1", (code.strip().upper(),)
    ).fetchone()


FAQS = [
    (
        "مودم سیم‌کارتی چیست؟",
        "مودم سیم‌کارتی دستگاهی است که اینترنت را از طریق سیم‌کارت اپراتورهای تلفن همراه دریافت می‌کند و آن را به صورت بی‌سیم یا با کابل در اختیار دستگاه‌های شما قرار می‌دهد؛ بدون نیاز به خط تلفن ثابت.",
    ),
    (
        "تفاوت مودم 4G و 5G چیست؟",
        "مودم‌های 4G از شبکه نسل چهارم و مودم‌های 5G از شبکه نسل پنجم استفاده می‌کنند. سرعت و کیفیت اتصال به پوشش شبکه در محل شما، اپراتور و نسخه دستگاه بستگی دارد؛ پیش از خرید، پوشش شبکه منطقه خود را بررسی کنید.",
    ),
    (
        "آیا مودم‌ها با تمام سیم‌کارت‌ها سازگار هستند؟",
        "سازگاری به مدل مودم، باندهای فرکانسی آن و سیاست اپراتور بستگی دارد. برای اطمینان از سازگاری سیم‌کارت خود با مدل انتخابی، پیش از خرید با کارشناسان کنگان مودم مشورت کنید.",
    ),
    (
        "مودم آنلاک چیست؟",
        "مودم آنلاک به سیم‌کارت یک اپراتور خاص محدود نیست و می‌توانید از سیم‌کارت اپراتورهای مختلف استفاده کنید. آنلاک بودن یا نبودن هر مدل در مشخصات محصول اعلام می‌شود.",
    ),
    (
        "چگونه مودم مناسب منطقه خود را انتخاب کنم؟",
        "پوشش شبکه، نوع سیم‌کارت، تعداد دستگاه‌های متصل، نیاز به اتصال آنتن خارجی و محل استفاده (خانه یا محل کار) مهم‌ترین معیارها هستند. راهنمای خرید ما را بخوانید یا با پشتیبانی تماس بگیرید.",
    ),
    (
        "آیا امکان خرید اینترنتی وجود دارد؟",
        "بله، می‌توانید محصول را به سبد خرید اضافه کنید و سفارش خود را از طریق سایت ثبت کنید. پس از ثبت سفارش، برای تأیید نهایی و هماهنگی ارسال با شما تماس گرفته می‌شود.",
    ),
    (
        "چگونه سفارش خود را پیگیری کنم؟",
        "پس از ثبت سفارش، کد رهگیری در اختیار شما قرار می‌گیرد. با وارد کردن کد رهگیری و شماره تماس در صفحه پیگیری سفارش، وضعیت سفارش را مشاهده می‌کنید.",
    ),
    (
        "برای دریافت مشاوره چگونه تماس بگیرم؟",
        "برای مشاوره تخصصی خرید مودم می‌توانید با شماره ۰۹۰۵۵۳۳۸۹۲۹ تماس بگیرید یا از طریق واتساپ همین شماره پیام بفرستید.",
    ),
]


SEED_CATEGORIES = [
    (
        "5g-modems",
        "مودم‌های 5G",
        "مودم‌های رومیزی نسل پنجم برای اینترنت پرسرعت خانگی و اداری.",
        "5g",
        1,
    ),
    (
        "4g-modems",
        "مودم‌های 4G",
        "مودم‌های سیم‌کارتی نسل چهارم با پوشش گسترده شبکه.",
        "4g",
        2,
    ),
    (
        "sim-modems",
        "مودم‌های سیم‌کارتی",
        "مودم‌های رومیزی و قابل حمل با پشتیبانی از سیم‌کارت اپراتورها.",
        "sim",
        3,
    ),
    (
        "network-equipment",
        "تجهیزات شبکه و آنتن",
        "آنتن خارجی، تجهیزات شبکه و لوازم جانبی مودم.",
        "network",
        4,
    ),
]

UNKNOWN = "اطلاعات تکمیلی به‌زودی"

SEED_PRODUCTS = [
    {
        "slug": "zlt-x28",
        "name": "مودم سیم‌کارتی 5G زد ال تی مدل ZLT X28",
        "brand": "ZLT",
        "model": "X28",
        "network": "5G",
        "category": "5g-modems",
        "price": 20000000,
        "stock": 5,
        "badge": "محصول ویژه",
        "short_desc": "مودم رومیزی سیم‌کارتی نسل جدید برای اینترنت پرسرعت خانگی و اداری",
        "description": "یک مودم رومیزی مدرن برای دسترسی به اینترنت سیم‌کارتی نسل جدید، مناسب استفاده خانگی و اداری.",
        "specs": [
            ("برند", "ZLT"),
            ("مدل", "X28"),
            ("نوع مودم", "مودم رومیزی سیم‌کارتی"),
            ("نسل شبکه", "5G، در صورت پشتیبانی نسخه دستگاه"),
            ("باندهای فرکانسی", UNKNOWN),
            ("استاندارد وای‌فای", UNKNOWN),
            ("تعداد پورت‌های LAN", UNKNOWN),
            ("تعداد کاربران هم‌زمان", UNKNOWN),
            ("اتصال آنتن خارجی", UNKNOWN),
            ("گارانتی", UNKNOWN),
        ],
        "features": [
            "اتصال اینترنت از طریق سیم‌کارت، بدون نیاز به خط تلفن",
            "قابلیت اتصال بی‌سیم برای دستگاه‌های خانگی و اداری",
            "طراحی رومیزی و جمع‌وجور برای قرارگیری روی میز",
            "مناسب استفاده خانگی و اداری",
            "مدیریت تنظیمات از طریق رابط وب دستگاه",
        ],
        "images": [
            "/static/img/zlt-x28-front.svg",
            "/static/img/zlt-x28-ports.svg",
            "/static/img/zlt-x28-scene.svg",
        ],
        "featured": 1,
    },
    {
        "slug": "huawei-h155-381",
        "name": "مودم سیم‌کارتی 5G هواوی مدل H155-381",
        "brand": "Huawei",
        "model": "H155-381",
        "network": "5G",
        "category": "5g-modems",
        "price": 20000000,
        "stock": 4,
        "badge": "محصول ویژه",
        "short_desc": "مودم رومیزی نسل پنجم هواوی برای اینترنت پرسرعت در خانه و محل کار",
        "description": "مودم رومیزی نسل پنجم هواوی برای تجربه اینترنت پرسرعت و اتصال بی‌سیم در خانه و محیط کار.",
        "specs": [
            ("برند", "Huawei"),
            ("مدل", "H155-381"),
            ("نوع مودم", "مودم رومیزی سیم‌کارتی"),
            ("نسل شبکه", "5G"),
            ("باندهای فرکانسی", UNKNOWN),
            ("استاندارد وای‌فای", UNKNOWN),
            ("تعداد پورت‌های LAN", UNKNOWN),
            ("تعداد کاربران هم‌زمان", UNKNOWN),
            ("اتصال آنتن خارجی", UNKNOWN),
            ("گارانتی", UNKNOWN),
        ],
        "features": [
            "برند Huawei و مدل H155-381",
            "اتصال سیم‌کارتی نسل پنجم",
            "قابلیت اتصال بی‌سیم برای دستگاه‌های خانگی و اداری",
            "طراحی رومیزی و مینیمال",
            "مناسب استفاده خانگی و اداری",
        ],
        "images": [
            "/static/img/huawei-h155-front.svg",
            "/static/img/huawei-h155-ports.svg",
            "/static/img/huawei-h155-scene.svg",
        ],
        "featured": 1,
    },
]

SEED_ARTICLES = [
    {
        "slug": "what-is-5g-modem",
        "title": "مودم 5G چیست و چه تفاوتی با 4G دارد؟",
        "excerpt": "نگاهی ساده و کاربردی به تفاوت شبکه نسل پنجم و نسل چهارم و تاثیری که بر تجربه اینترنت شما دارد.",
        "cover": "/static/img/cover-5g.svg",
        "kind": "blog",
        "body": """مودم 5G دستگاهی است که اینترنت را از شبکه نسل پنجم اپراتورهای تلفن همراه دریافت می‌کند و آن را به صورت بی‌سیم یا با کابل در اختیار دستگاه‌های شما قرار می‌دهد. مودم 4G همین کار را روی شبکه نسل چهارم انجام می‌دهد.

تفاوت اصلی در شبکه‌ای است که دستگاه به آن متصل می‌شود. شبکه نسل پنجم در مناطقی که پوشش دارد می‌تواند سرعت و ظرفیت بیشتری ارائه کند، اما تجربه واقعی شما به پوشش شبکه در محل، اپراتور، نوع سیم‌کارت و نسخه دستگاه بستگی دارد.

نکته مهم این است که داشتن مودم 5G به‌تنهایی به معنای دریافت سرعت نسل پنجم نیست. اگر در منطقه شما پوشش 5G وجود نداشته باشد، دستگاه بسته به مدل و تنظیمات، از شبکه‌های دیگر استفاده می‌کند.

پیش از خرید، پوشش شبکه منطقه خود را بررسی کنید و در صورت نیاز از کارشناسان کنگان مودم مشاوره بگیرید تا مدلی متناسب با شرایط شما انتخاب شود.""",
    },
    {
        "slug": "zlt-x28-review",
        "title": "بررسی مودم ZLT X28",
        "excerpt": "مودم رومیزی سیم‌کارتی ZLT X28 را از نزدیک بررسی می‌کنیم؛ طراحی، کاربرد و نکات مهم پیش از خرید.",
        "cover": "/static/img/cover-modem.svg",
        "kind": "blog",
        "body": """ZLT X28 یک مودم رومیزی سیم‌کارتی است که برای دسترسی به اینترنت نسل جدید در خانه و محیط اداری طراحی شده است. طراحی رومیزی آن باعث می‌شود به راحتی روی میز کار یا کنار پنجره برای دریافت بهتر سیگنال قرار بگیرد.

این دستگاه از طریق سیم‌کارت اینترنت را دریافت می‌کند و شبکه بی‌سیم را در اختیار دستگاه‌های شما قرار می‌دهد. جزئیات کامل باندهای فرکانسی، استاندارد وای‌فای و تعداد پورت‌ها به نسخه دستگاه بستگی دارد و در صفحه محصول به‌روزرسانی می‌شود.

اگر به دنبال یک مودم رومیزی با طراحی مینیمال برای استفاده روزمره هستید، ZLT X28 یکی از گزینه‌های قابل بررسی است. برای اطمینان از سازگاری با سیم‌کارت و پوشش شبکه منطقه خود، پیش از خرید با پشتیبانی تماس بگیرید.""",
    },
    {
        "slug": "huawei-h155-381-guide",
        "title": "آشنایی با مودم Huawei H155-381",
        "excerpt": "مودم رومیزی نسل پنجم هواوی؛ چه کاربردی دارد و برای چه کسانی مناسب است؟",
        "cover": "/static/img/cover-5g.svg",
        "kind": "blog",
        "body": """Huawei H155-381 یک مودم رومیزی سیم‌کارتی نسل پنجم است که برای استفاده خانگی و اداری طراحی شده است. این دستگاه اینترنت را از طریق سیم‌کارت دریافت می‌کند و اتصال بی‌سیم را برای دستگاه‌های شما فراهم می‌کند.

طراحی مینیمال و رومیزی این مودم، قرار دادن آن در محیط خانه یا دفتر کار را ساده می‌کند. مانند سایر مودم‌های سیم‌کارتی، کیفیت اتصال به پوشش شبکه محل و اپراتور سیم‌کارت شما بستگی دارد.

مشخصات فنی کامل این مدل شامل باندهای فرکانسی، استاندارد وای‌فای و تعداد پورت‌ها در صفحه محصول درج می‌شود. برای بررسی سازگاری با سیم‌کارت و نیاز اینترنتی خود، می‌توانید از مشاوره تخصصی کنگان مودم استفاده کنید.""",
    },
    {
        "slug": "sim-modem-buying-tips",
        "title": "هنگام خرید مودم سیم‌کارتی به چه نکاتی توجه کنیم؟",
        "excerpt": "چک‌لیستی کوتاه و کاربردی برای انتخاب درست مودم سیم‌کارتی.",
        "cover": "/static/img/cover-network.svg",
        "kind": "blog",
        "body": """پیش از خرید مودم سیم‌کارتی، اول از همه پوشش شبکه در محل استفاده را بررسی کنید. مودم فقط می‌تواند سیگنالی را که در محل شما وجود دارد دریافت کند.

دوم، به سازگاری سیم‌کارت و مودم توجه کنید. باندهای فرکانسی دستگاه و سیاست اپراتور تعیین می‌کند که سیم‌کارت شما با مودم کار کند یا نه.

سوم، تعداد دستگاه‌هایی را که قرار است به مودم وصل شوند در نظر بگیرید. برای خانه و دفتر کار کوچک، یک مودم رومیزی مناسب کافی است.

چهارم، امکان اتصال آنتن خارجی را بررسی کنید؛ در مناطقی که سیگنال ضعیف است این قابلیت اهمیت زیادی دارد. در پایان، درباره گارانتی و شرایط پس از فروش سؤال کنید.""",
    },
    {
        "slug": "choose-modem-for-your-area",
        "title": "چگونه مودم مناسب منطقه خود را انتخاب کنیم؟",
        "excerpt": "از بررسی پوشش شبکه تا انتخاب مدل؛ راهنمای گام‌به‌گام انتخاب مودم.",
        "cover": "/static/img/cover-network.svg",
        "kind": "blog",
        "body": """انتخاب مودم مناسب با بررسی پوشش شبکه شروع می‌شود. مشخص کنید کدام اپراتورها در محل شما پوشش مناسب دارند و سیم‌کارت شما از کدام شبکه پشتیبانی می‌کند.

در گام بعد، محل قرارگیری مودم را انتخاب کنید. نزدیک پنجره و در ارتفاع مناسب، دریافت سیگنال بهتری به همراه دارد. اگر سیگنال ضعیف است، مودم با قابلیت اتصال آنتن خارجی گزینه بهتری است.

سپس نیاز خود را مشخص کنید: استفاده خانگی سبک، تماشای ویدیو، یا استفاده اداری با چند دستگاه. مدلی را انتخاب کنید که با نیاز شما هماهنگ باشد.

در نهایت، پیش از خرید درباره سازگاری سیم‌کارت، شرایط گارانتی و پشتیبانی پس از فروش اطلاعات کامل بگیرید.""",
    },
    {
        "slug": "guide-5g-modem",
        "title": "راهنمای خرید مودم 5G",
        "excerpt": "چه زمانی مودم 5G انتخاب درستی است و پیش از خرید چه چیزهایی را باید بدانید؟",
        "cover": "/static/img/cover-5g.svg",
        "kind": "guide",
        "body": """مودم 5G زمانی انتخاب مناسبی است که در منطقه شما پوشش شبکه نسل پنجم وجود داشته باشد و سیم‌کارت شما از آن پشتیبانی کند.

پیش از خرید، پوشش اپراتور خود را بررسی کنید و مطمئن شوید دستگاه با باندهای فرکانسی شبکه محلی سازگار است.

اگر در آینده قصد ارتقای شبکه را دارید، انتخاب مودم نسل پنجم می‌تواند آینده‌نگرانه باشد؛ اما در مناطقی که پوشش 5G محدود است، یک مودم 4G با پوشش مناسب تجربه پایدارتری می‌دهد.

برای انتخاب دقیق مدل، با مشاوران کنگان مودم تماس بگیرید.""",
    },
    {
        "slug": "guide-4g-modem",
        "title": "راهنمای انتخاب مودم 4G",
        "excerpt": "مودم 4G برای چه کاربرانی مناسب است و چگونه مدل درست را انتخاب کنیم؟",
        "cover": "/static/img/cover-modem.svg",
        "kind": "guide",
        "body": """شبکه نسل چهارم در بسیاری از مناطق پوشش گسترده‌ای دارد و برای استفاده روزمره اینترنت خانگی و اداری گزینه‌ای قابل اعتماد است.

در انتخاب مودم 4G به سازگاری سیم‌کارت، تعداد دستگاه‌های متصل و امکان اتصال آنتن خارجی توجه کنید.

اگر مصرف شما متوسط است و پوشش 5G در محل شما محدود است، مودم 4G می‌تواند انتخاب اقتصادی و پایداری باشد.

برای مقایسه مدل‌ها و بررسی سازگاری شبکه، از مشاوره رایگان کنگان مودم استفاده کنید.""",
    },
    {
        "slug": "guide-home-office-modem",
        "title": "انتخاب مودم مناسب برای خانه و محل کار",
        "excerpt": "تفاوت نیاز یک خانه با یک دفتر کار کوچک در انتخاب مودم سیم‌کارتی.",
        "cover": "/static/img/cover-network.svg",
        "kind": "guide",
        "body": """در خانه، تعداد دستگاه‌ها محدود است و یک مودم رومیزی با پوشش بی‌سیم مناسب معمولاً کافی است. محل قرارگیری مودم نقش مهمی در کیفیت سیگنال دارد.

در محیط اداری، تعداد کاربران و دستگاه‌ها بیشتر است؛ بنابراین ظرفیت اتصال هم‌زمان و پایداری اتصال اهمیت بیشتری پیدا می‌کند.

در هر دو حالت، بررسی پوشش شبکه محل، سازگاری سیم‌کارت و امکان اتصال آنتن خارجی ضروری است.

کارشناسان کنگان مودم می‌توانند بر اساس نیاز شما مدل مناسب را پیشنهاد دهند.""",
    },
]

SEED_REVIEWS = [
    (
        "zlt-x28",
        "سارا محمدی",
        5,
        "نمونه دیدگاه: طراحی مودم جمع‌وجور و شیک است و راه‌اندازی آن ساده بود.",
    ),
    (
        "huawei-h155-381",
        "امیر رضایی",
        5,
        "نمونه دیدگاه: برای استفاده خانگی انتخاب خوبی بود و از مشاوره قبل از خرید راضی‌ام.",
    ),
    (
        "zlt-x28",
        "مهدی کاظمی",
        4,
        "نمونه دیدگاه: کیفیت ساخت خوب است؛ برای انتخاب مدل، مشورت با پشتیبانی کمک کرد.",
    ),
]


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value)
            )
        seeded = conn.execute("SELECT COUNT(*) AS n FROM products").fetchone()["n"]
        if seeded:
            return

        stamp = now()
        for slug, name, description, icon, order in SEED_CATEGORIES:
            conn.execute(
                "INSERT INTO categories (slug, name, description, icon, sort_order) "
                "VALUES (?, ?, ?, ?, ?)",
                (slug, name, description, icon, order),
            )
        category_ids = {
            row["slug"]: row["id"] for row in conn.execute("SELECT id, slug FROM categories")
        }

        for item in SEED_PRODUCTS:
            specs = [{"label": label, "value": value} for label, value in item["specs"]]
            conn.execute(
                "INSERT INTO products (slug, name, brand, model, network, category_id, price, "
                "old_price, stock, badge, short_desc, description, specs, features, images, "
                "is_featured, is_active, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
                (
                    item["slug"],
                    item["name"],
                    item["brand"],
                    item["model"],
                    item["network"],
                    category_ids.get(item["category"]),
                    item["price"],
                    item["stock"],
                    item["badge"],
                    item["short_desc"],
                    item["description"],
                    json.dumps(specs, ensure_ascii=False),
                    json.dumps(item["features"], ensure_ascii=False),
                    json.dumps(item["images"], ensure_ascii=False),
                    item["featured"],
                    stamp,
                ),
            )

        product_ids = {
            row["slug"]: row["id"] for row in conn.execute("SELECT id, slug FROM products")
        }
        for slug, author, rating, body in SEED_REVIEWS:
            conn.execute(
                "INSERT INTO reviews (product_id, author, rating, body, status, is_sample, created_at) "
                "VALUES (?, ?, ?, ?, 'approved', 1, ?)",
                (product_ids.get(slug), author, rating, body, stamp),
            )

        for article in SEED_ARTICLES:
            conn.execute(
                "INSERT INTO articles (slug, title, excerpt, body, cover, kind, is_published, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
                (
                    article["slug"],
                    article["title"],
                    article["excerpt"],
                    article["body"],
                    article["cover"],
                    article["kind"],
                    stamp,
                ),
            )

        admin_password = os.environ.get("ADMIN_PASSWORD") or "kangan-admin"
        conn.execute(
            "INSERT OR IGNORE INTO users (name, email, phone, password_hash, is_admin, created_at) "
            "VALUES (?, ?, ?, ?, 1, ?)",
            (
                "مدیر کنگان مودم",
                "admin@kanganmodem.ir",
                "09055338929",
                _hash(admin_password),
                stamp,
            ),
        )


def _hash(password: str) -> str:
    from .security import hash_password

    return hash_password(password)


def ensure_admin(password: str | None = None) -> None:
    """Create the admin account if it does not exist yet."""
    from .security import hash_password

    with db() as conn:
        exists = conn.execute(
            "SELECT id FROM users WHERE email = 'admin@kanganmodem.ir'"
        ).fetchone()
        if exists:
            return
        conn.execute(
            "INSERT INTO users (name, email, phone, password_hash, is_admin, created_at) "
            "VALUES (?, ?, ?, ?, 1, ?)",
            (
                "مدیر کنگان مودم",
                "admin@kanganmodem.ir",
                "09055338929",
                hash_password(password or os.environ.get("ADMIN_PASSWORD") or "kangan-admin"),
                now(),
            ),
        )

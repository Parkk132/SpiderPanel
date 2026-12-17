"""Persian number, currency and date formatting helpers."""

from __future__ import annotations

from datetime import date, datetime, timezone

PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_DIGIT_TABLE = str.maketrans("0123456789", PERSIAN_DIGITS)
THOUSANDS = "\u066c"  # Arabic thousands separator, the one used in Persian typography.
ZERO_WIDTH_NON_JOINER = "\u200c"

JALALI_MONTHS = (
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
)

STOCK_LABELS = {
    "in_stock": "موجود در انبار",
    "out_of_stock": "ناموجود",
    "preorder": "پیش‌خرید",
    "ask": "استعلام موجودی",
}

ORDER_STATUS_LABELS = {
    "pending": "در انتظار بررسی",
    "confirmed": "تأیید شده",
    "processing": "در حال آماده‌سازی",
    "shipped": "ارسال شده",
    "delivered": "تحویل داده شده",
    "cancelled": "لغو شده",
}


def to_persian(value: object) -> str:
    """Render any value with Persian (Eastern Arabic) digits."""
    if value is None:
        return ""
    return str(value).translate(_DIGIT_TABLE)


def group_digits(number: object) -> str:
    """Group an integer with Persian thousands separators."""
    try:
        return f"{int(number):,}".replace(",", THOUSANDS)
    except (TypeError, ValueError):
        return ""


def money(amount: object) -> str:
    """``20000000`` -> ``۲۰٬۰۰۰٬۰۰۰`` (no currency word)."""
    grouped = group_digits(amount)
    return to_persian(grouped) if grouped else ""


def toman(amount: object) -> str:
    """``20000000`` -> ``۲۰٬۰۰۰٬۰۰۰ تومان``."""
    grouped = money(amount)
    return f"{grouped} تومان" if grouped else ""


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    """Convert a Gregorian date to the Solar Hijri (Jalali) calendar."""
    month_days = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        365 * gy
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        - 80
        + gd
        + month_days[gm - 1]
    )
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def jalali_date(value: object) -> str:
    """Format a stored timestamp as ``۱۴۰۴/۰۹/۲۶``."""
    if not value:
        return ""
    if isinstance(value, (date, datetime)):
        moment = value
    else:
        text = str(value).replace("T", " ").replace("Z", "")
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            return to_persian(value)
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    jy, jm, jd = gregorian_to_jalali(moment.year, moment.month, moment.day)
    return to_persian(f"{jy:04d}/{jm:02d}/{jd:02d}")


def jalali_long(value: object) -> str:
    """Format a stored timestamp as ``۲۶ آذر ۱۴۰۴``."""
    if not value:
        return ""
    if isinstance(value, (date, datetime)):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value).replace("T", " ").replace("Z", ""))
        except ValueError:
            return to_persian(value)
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    jy, jm, jd = gregorian_to_jalali(moment.year, moment.month, moment.day)
    return f"{to_persian(jd)} {JALALI_MONTHS[jm - 1]} {to_persian(jy)}"


def stock_label(status: object) -> str:
    return STOCK_LABELS.get(str(status or ""), STOCK_LABELS["ask"])


def order_status_label(status: object) -> str:
    return ORDER_STATUS_LABELS.get(str(status or ""), ORDER_STATUS_LABELS["pending"])


def digits_to_ascii(text: object) -> str:
    """Normalise Persian/Arabic digits in user input back to ASCII."""
    if text is None:
        return ""
    table = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    return str(text).translate(table)

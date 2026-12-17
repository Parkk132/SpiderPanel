"""Persian number, price and date formatting."""

from __future__ import annotations

from datetime import datetime

FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
THOUSAND = "٬"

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


def fa_digits(value) -> str:
    return str(value).translate(FA_DIGITS)


def fa_number(value) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return "—"
    return f"{number:,}".replace(",", THOUSAND).translate(FA_DIGITS)


def money(value) -> str:
    if value in (None, ""):
        return "قیمت پس از استعلام"
    return f"{fa_number(value)} تومان"


def _to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    month_days = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + 365 * gy
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        + gd
        + month_days[gm - 1]
    )
    jy = -1595 + 33 * (days // 12053)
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


def fa_date(value, *, with_time: bool = False) -> str:
    """Format an ISO timestamp (or datetime) as a Jalali Persian date."""
    if not value:
        return "—"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return "—"
    jy, jm, jd = _to_jalali(value.year, value.month, value.day)
    text = f"{fa_digits(jd)} {JALALI_MONTHS[jm - 1]} {fa_digits(jy)}"
    if with_time:
        text += f" ساعت {fa_digits(value.strftime('%H:%M'))}"
    return text


def reading_time(text: str) -> int:
    words = len((text or "").split())
    return max(2, round(words / 180) + 1)

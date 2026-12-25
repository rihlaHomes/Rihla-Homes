"""Conservative rental price extraction & ETB normalization.

Rule: Normalize to ETB ONLY when the currency is explicitly clear (ETB, Birr,
br, ብር). Never convert USD/EUR or guess ambiguous bare numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# Explicit ETB currency tokens
_ETB_WORD = r"(?:etb|birr|ብር|br\.?)"
# Explicit non-ETB currency tokens
_USD_WORD = r"(?:usd|\$|dollar(?:s)?|ዶላር)"
_EUR_WORD = r"(?:eur|€|euro(?:s)?)"
_GBP_WORD = r"(?:gbp|£|pound(?:s)?)"
_NON_ETB = rf"(?:{_USD_WORD}|{_EUR_WORD}|{_GBP_WORD})"

# Amount pattern like "45,000", "45000", "45.5", "1.2", "45 000"
_AMT = r"(\d{1,3}(?:[,\s]\d{3})+|\d+(?:\.\d{1,2})?)\s*([kKmM]|ሺህ?)?"

# Pattern A: currency before amount (e.g., "Price (ETB):250,000", "ETB 60,000", "$1,200")
_CURR_BEFORE_AMT_ETB = re.compile(
    rf"\b{_ETB_WORD}\b[\s)\]:：\-–—]*{_AMT}",
    re.IGNORECASE,
)
_CURR_BEFORE_AMT_NON_ETB = re.compile(
    rf"(?<!\w){_NON_ETB}[\s)\]:：\-–—]*{_AMT}",
    re.IGNORECASE,
)

# Pattern B: amount before currency (e.g., "45,000 ETB", "120k birr", "50 ሺህ ብር")
_AMT_BEFORE_CURR_ETB = re.compile(
    rf"{_AMT}\s*{_ETB_WORD}(?!\w)",
    re.IGNORECASE,
)
_AMT_BEFORE_CURR_NON_ETB = re.compile(
    rf"{_AMT}\s*{_NON_ETB}(?!\w)",
    re.IGNORECASE,
)

# Pattern C: labeled price without explicit currency (e.g., "Price: 50,000" or "Price 180,000")
_LABELED_PRICE_NO_CURR = re.compile(
    r"(?:price|rent|ዋጋ|ኪራይ)\s*(?:[:：\-–—=]+\s*|\s+)" + _AMT,
    re.IGNORECASE,
)

# Period hints
_DAILY_RE = re.compile(r"(?:/\s*day|per\s+day|per\s+night|/\s*night|daily|በቀን)", re.IGNORECASE)
_MONTHLY_RE = re.compile(r"(?:/\s*month|/\s*mo|per\s+month|monthly|በወር)", re.IGNORECASE)
_YEARLY_RE = re.compile(r"(?:/\s*year|per\s+year|yearly|annual(?:ly)?|በዓመት|በአመት)", re.IGNORECASE)


@dataclass
class PriceResult:
    price_raw: Optional[str]
    price_etb: Optional[int]
    price_period: Optional[str]
    price_status: str  # "normalized_etb" | "non_etb_currency" | "ambiguous_currency" | "not_found"


def _parse_amount(num_str: str, suffix: Optional[str]) -> Optional[float]:
    cleaned = num_str.replace(",", "").replace(" ", "")
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if suffix:
        s = suffix.lower()
        if s in ("k", "ሺ", "ሺህ"):
            val *= 1_000
        elif s == "m":
            val *= 1_000_000
    return val


def _detect_period(text: str, start: int, end: int) -> str:
    window = text[max(0, start - 20) : min(len(text), end + 35)]
    if _DAILY_RE.search(window):
        return "daily"
    if _YEARLY_RE.search(window):
        return "yearly"
    if _MONTHLY_RE.search(window):
        return "monthly"
    # Fall back to whole text only if unambiguous
    if _DAILY_RE.search(text) and not _MONTHLY_RE.search(text):
        return "daily"
    if _MONTHLY_RE.search(text) and not _DAILY_RE.search(text):
        return "monthly"
    return "unknown"


def _is_plausible_rental_etb(value: float, period: str) -> bool:
    """Sanity guard to skip phone fragments or obvious sale prices misread as rent."""
    if period == "daily":
        return 500 <= value <= 100_000
    if period == "yearly":
        return 30_000 <= value <= 20_000_000
    # Default monthly or unknown residential rent in Addis Ababa
    return 1_500 <= value <= 2_500_000


def normalize_price(text: str, price_hint: Optional[str] = None) -> PriceResult:
    """Extract and normalize rental price to ETB only when currency is explicit."""
    # Prefer structured price_hint (e.g., from a website's dedicated price element) first
    sources = [s for s in (price_hint, text) if s]
    for src in sources:
        # 1. Explicit ETB (amount before currency, e.g. "45,000 ብር" or "85k birr")
        for m in _AMT_BEFORE_CURR_ETB.finditer(src):
            val = _parse_amount(m.group(1), m.group(2))
            period = _detect_period(src, m.start(), m.end())
            if val is not None and _is_plausible_rental_etb(val, period):
                return PriceResult(
                    price_raw=m.group(0).strip(),
                    price_etb=int(round(val)),
                    price_period=period,
                    price_status="normalized_etb",
                )

        # 2. Explicit ETB (currency before amount, e.g. "Price (ETB): 45,000")
        for m in _CURR_BEFORE_AMT_ETB.finditer(src):
            val = _parse_amount(m.group(1), m.group(2))
            period = _detect_period(src, m.start(), m.end())
            if val is not None and _is_plausible_rental_etb(val, period):
                return PriceResult(
                    price_raw=m.group(0).strip(),
                    price_etb=int(round(val)),
                    price_period=period,
                    price_status="normalized_etb",
                )

        # 3. Explicit non-ETB currency (USD, EUR, GBP) — do NOT convert!
        m = _AMT_BEFORE_CURR_NON_ETB.search(src) or _CURR_BEFORE_AMT_NON_ETB.search(src)
        if m:
            period = _detect_period(src, m.start(), m.end())
            return PriceResult(
                price_raw=m.group(0).strip(),
                price_etb=None,
                price_period=period,
                price_status="non_etb_currency",
            )

        # 4. Labeled price with unclear currency (e.g., "Price: 50,000" or "Price: 65")
        m = _LABELED_PRICE_NO_CURR.search(src)
        if m:
            val = _parse_amount(m.group(1), m.group(2))
            # Skip tiny numbers like "Price: 1" or "0" from malformed text
            if val is not None and val >= 10:
                period = _detect_period(src, m.start(), m.end())
                return PriceResult(
                    price_raw=m.group(0).strip(),
                    price_etb=None,
                    price_period=period,
                    price_status="ambiguous_currency",
                )

    return PriceResult(price_raw=None, price_etb=None, price_period=None, price_status="not_found")


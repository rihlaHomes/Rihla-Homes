"""Deterministic offline baseline extractor for English, Amharic, and mixed ads.

Used when:
- No LLM API key is configured (`LLM_PROVIDER=auto` or `heuristic`).
- Optional fallback is enabled (`EXTRACTION_FALLBACK_ON_ERROR=true`).
- Benchmarking LLM accuracy against a simple rule-based baseline.

This extractor is deliberately conservative: it leaves uncertain fields as None
rather than guessing.
"""

from __future__ import annotations

import re
from typing import Optional

from extract.normalizer import (
    NEIGHBORHOOD_ALIASES,
    detect_language,
    normalize_city,
    normalize_furnishing,
    normalize_property_type,
    sanitize_extracted_property,
)
from extract.schema import ExtractedProperty, ExtractionResult, RentPeriod

_NUMBER_WORDS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "አንድ": 1,
    "ሁለት": 2,
    "ሶስት": 3,
    "ሦስት": 3,
    "አራት": 4,
    "አምስት": 5,
    "ስድስት": 6,
}

_NUM_TOKEN = r"(\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|አንድ|ሁለት|ሶስት|ሦስት|አራት|አምስት|ስድስት)"

_BEDROOM_PATTERNS = [
    re.compile(rf"(?<!\w){_NUM_TOKEN}\s*[-\s]?(?:bedrooms?|bed\s*rooms?|beds?|br|bhk|bd)\b", re.IGNORECASE),
    re.compile(rf"\b(?:bedrooms?|br)\s*[:=-]?\s*{_NUM_TOKEN}\b", re.IGNORECASE),
    re.compile(rf"(?:ባለ\s*)?{_NUM_TOKEN}\s*መኝታ"),
    re.compile(r"መኝታ\s*[:=-]?\s*(\d+)"),
]

_BATHROOM_PATTERNS = [
    re.compile(rf"(?<!\w){_NUM_TOKEN}\s*[-\s]?(?:bathrooms?|bath\s*rooms?|baths?|toilets?|wc|washrooms?)\b", re.IGNORECASE),
    re.compile(rf"\b(?:bathrooms?|baths?|wc)\s*[:=-]?\s*{_NUM_TOKEN}\b", re.IGNORECASE),
    re.compile(rf"{_NUM_TOKEN}\s*(?:መታጠቢያ|ሽንት\s*ቤት)"),
    re.compile(r"(?:መታጠቢያ|ሽንት\s*ቤት)\s*[:=-]?\s*(\d+)"),
]

# Property types ordered so more specific phrases match before generic "house" / "ቤት".
_PROPERTY_TYPE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bcompound\s+house\b", re.IGNORECASE), "Compound House"),
    (re.compile(r"\bcondominiums?\b|\bcondos?\b|ኮንዶሚኒየም|ኮንዶ", re.IGNORECASE), "Condominium"),
    (re.compile(r"\bapartments?\b|\bapt\.?\b|\bflats?\b|\bpenthouse\b|አፓርትመንት|አፓርታማ", re.IGNORECASE), "Apartment"),
    (re.compile(r"\bstudios?\b|ስቱዲዮ", re.IGNORECASE), "Studio"),
    (re.compile(r"\bvillas?\b|ቪላ", re.IGNORECASE), "Villa"),
    (re.compile(r"\bg\+\d+\b|\btownhouse\b|\bhouse\b|\bhome\b|መኖሪያ\s*ቤት|(?<![\u1200-\u137F])ቤት(?![\u1200-\u137F])", re.IGNORECASE), "House"),
    (re.compile(r"\bsingle\s+room\b|\broom\b|ክፍል", re.IGNORECASE), "Room"),
]

# Furnishing patterns ordered so "semi-furnished" and "unfurnished" match before "furnished".
_FURNISHING_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bsemi[-\s]?furnished\b|\bpart(?:ly|ially)?\s+furnished\b|ከፊል\s*የተሟላ|በከፊል\s*የተሟላ", re.IGNORECASE), "Semi-Furnished"),
    (re.compile(r"\bun[-\s]?furnished\b|\bnot\s+furnished\b|ያለ\s*እቃ|እቃ\s*የሌለው|(?<![\u1200-\u137F])ባዶ(?![\u1200-\u137F])", re.IGNORECASE), "Unfurnished"),
    (re.compile(r"\b(?:fully[-\s]?)?furnished\b|በእቃ\s*የተሟላ|እቃ\s*የተሟላለት|ሙሉ\s*በሙሉ\s*የተሟላ|(?<![\u1200-\u137F])የተሟላ(?![\u1200-\u137F])", re.IGNORECASE), "Furnished"),
]

_CITY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\baddis\s+ababa\b|\baddis\b|አዲስ\s*አበባ|አ\.አ", re.IGNORECASE), "Addis Ababa"),
    (re.compile(r"\badama\b|አዳማ", re.IGNORECASE), "Adama"),
    (re.compile(r"\bhawassa\b|ሀዋሳ", re.IGNORECASE), "Hawassa"),
    (re.compile(r"\bbahir\s+dar\b|ባህር\s*ዳር", re.IGNORECASE), "Bahir Dar"),
    (re.compile(r"\bbishoftu\b|ቢሾፍቱ", re.IGNORECASE), "Bishoftu"),
]

_NEGOTIABLE_RE = re.compile(
    r"\bnegotiable\b|\bneg\.?\b|\bobo\b|ድርድር|በስምምነት|ስምምነት", re.IGNORECASE
)

_USD_RE = re.compile(r"\$\s*\d[\d,\.]*|\b\d[\d,\.]*\s*(?:usd|us\$|dollars?)\b|\busd\s*\d[\d,\.]*", re.IGNORECASE)
_EUR_RE = re.compile(r"€\s*\d[\d,\.]*|\b\d[\d,\.]*\s*(?:eur|euros?)\b|\beur\s*\d[\d,\.]*", re.IGNORECASE)

_YEARLY_RE = re.compile(r"\b(?:per\s+year|yearly|annual(?:ly)?|/\s*year|/\s*yr)\b|በዓመት|በአመት|ለአንድ\s*ዓመት", re.IGNORECASE)
_SEMI_ANNUAL_RE = re.compile(r"\b(?:semi[-\s]?annual|6\s*months?\s+total|per\s+6\s*months?)\b|በ6\s*ወር|ለ6\s*ወር", re.IGNORECASE)
_DAILY_RE = re.compile(r"\b(?:per\s+(?:day|night)|daily|nightly|/\s*night|/\s*day)\b|በቀን", re.IGNORECASE)
_MONTHLY_RE = re.compile(r"\b(?:monthly|per\s+month|/\s*month|/\s*mo|a\s+month)\b|በወር|ወርሃዊ|የወር", re.IGNORECASE)

# Rent patterns ordered from highest precision (with shorthand or currency/label) to generic.
_SHORTHAND_PRICE_RE = re.compile(
    r"(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>ሺህ|ሺ|k|K)(?:\s*(?:ብር|birr|etb|br\.?))?",
    re.IGNORECASE,
)
_CURRENCY_AFTER_RE = re.compile(
    r"(?P<num>\d{1,3}(?:[,\s]\d{3})+|\d{4,7})(?:\.\d+)?\s*(?:etb|birr|br\.?|ብር)",
    re.IGNORECASE,
)
_CURRENCY_BEFORE_RE = re.compile(
    r"(?:etb|birr|ብር|price|rent|ዋጋ|ኪራይ)\s*[:=-]?\s*(?P<num>\d{1,3}(?:[,\s]\d{3})+|\d{4,7})(?:\.\d+)?",
    re.IGNORECASE,
)
_LABELED_SHORTHAND_RE = re.compile(
    r"(?:price|rent|ዋጋ|ኪራይ|በወር)\s*[:=-]?\s*(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>ሺህ|ሺ|k|K)",
    re.IGNORECASE,
)


def _to_int(token: str) -> Optional[int]:
    low = token.strip().lower()
    if low.isdigit():
        return int(low)
    return _NUMBER_WORDS.get(low)


def _extract_first_int(text: str, patterns: list[re.Pattern[str]]) -> Optional[int]:
    for pat in patterns:
        match = pat.search(text)
        if match:
            value = _to_int(match.group(1))
            if value is not None and 0 <= value <= 20:
                return value
    return None


def _extract_neighborhood(text: str) -> Optional[str]:
    lowered = text.lower()
    for alias, canonical in NEIGHBORHOOD_ALIASES:
        if any("\u1200" <= ch <= "\u137f" for ch in alias):
            if alias in text:
                return canonical
        elif len(alias) >= 4:
            if re.search(rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])", lowered):
                return canonical
        else:
            if re.search(rf"\b{re.escape(alias)}\b", lowered):
                return canonical
    return None


def _extract_property_type(text: str) -> Optional[str]:
    # Strip bathroom phrases ("መታጠቢያ ቤት", "ሽንት ቤት") so "ቤት" isn't misread as House.
    cleaned = re.sub(r"(?:መታጠቢያ|ሽንት)\s*ቤት", " ", text)
    # Try specific types first while ignoring "መኝታ ቤት" (bedroom).
    without_bedroom_bet = re.sub(r"መኝታ\s*ቤት", "መኝታ", cleaned)
    for pat, label in _PROPERTY_TYPE_PATTERNS:
        if pat.search(without_bedroom_bet):
            return normalize_property_type(label)
    # Fallback: in Amharic, "ባለ 2 መኝታ ቤት" with no other type mentioned refers to a House.
    if re.search(r"መኝታ\s*ቤት", cleaned):
        return "House"
    return None


def _extract_furnishing(text: str) -> Optional[str]:
    for pat, label in _FURNISHING_PATTERNS:
        if pat.search(text):
            return normalize_furnishing(label)
    return None


def _extract_city(text: str, neighborhood: Optional[str]) -> Optional[str]:
    for pat, label in _CITY_PATTERNS:
        if pat.search(text):
            return normalize_city(label, neighborhood)
    return normalize_city(None, neighborhood)


def _detect_currency(text: str) -> Optional[str]:
    if _USD_RE.search(text):
        return "USD"
    if _EUR_RE.search(text):
        return "EUR"
    if re.search(r"\b(?:etb|birr|br\.?)\b|ብር", text, re.IGNORECASE):
        return "ETB"
    return None


def _detect_rent_period(text: str) -> RentPeriod:
    if _YEARLY_RE.search(text):
        return "yearly"
    if _SEMI_ANNUAL_RE.search(text):
        return "semi_annual"
    if _DAILY_RE.search(text):
        return "daily"
    if _MONTHLY_RE.search(text):
        return "monthly"
    return "unknown"


def _parse_number(raw: str) -> Optional[float]:
    cleaned = raw.replace(",", "").replace(" ", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def _extract_rent_etb(text: str) -> Optional[float]:
    # Strip area/size mentions like "120 sqm" or "120 ካሬ" and phone placeholders.
    scrubbed = re.sub(r"\[(phone|email|handle) removed\]", " ", text)
    scrubbed = re.sub(r"\d+(?:\.\d+)?\s*(?:sqm|sq\.?\s*m|m2|m²|ካሬ|kare)", " ", scrubbed, flags=re.IGNORECASE)

    # Check labeled shorthand first (e.g. "ዋጋ 25 ሺ", "Rent: 30k").
    match = _LABELED_SHORTHAND_RE.search(scrubbed)
    if match:
        base = _parse_number(match.group("num"))
        if base is not None:
            return base * 1000.0

    # Check explicit currency after number (e.g. "25,000 ETB", "30000 ብር").
    match = _CURRENCY_AFTER_RE.search(scrubbed)
    if match:
        value = _parse_number(match.group("num"))
        if value is not None:
            return value

    # Check currency/label before number (e.g. "ETB 25,000", "ዋጋ 25000", "Rent: 45,000").
    match = _CURRENCY_BEFORE_RE.search(scrubbed)
    if match:
        value = _parse_number(match.group("num"))
        if value is not None:
            return value

    # Check general shorthand (e.g. "25 ሺ", "35.5k").
    match = _SHORTHAND_PRICE_RE.search(scrubbed)
    if match:
        base = _parse_number(match.group("num"))
        if base is not None:
            return base * 1000.0

    return None


def extract_with_heuristic(
    sanitized_text: str,
    *,
    redacted_contact_info: bool = False,
    extra_warnings: Optional[list[str]] = None,
) -> ExtractionResult:
    """Run conservative rule-based extraction over sanitized EN/AM/mixed ad text."""
    warnings = list(extra_warnings or [])
    language = detect_language(sanitized_text)

    property_type = _extract_property_type(sanitized_text)
    neighborhood = _extract_neighborhood(sanitized_text)
    city = _extract_city(sanitized_text, neighborhood)
    bedrooms = _extract_first_int(sanitized_text, _BEDROOM_PATTERNS)
    bathrooms = _extract_first_int(sanitized_text, _BATHROOM_PATTERNS)
    furnishing_status = _extract_furnishing(sanitized_text)

    raw_currency = _detect_currency(sanitized_text)
    rent_period = _detect_rent_period(sanitized_text)
    negotiable = bool(_NEGOTIABLE_RE.search(sanitized_text))

    asking_rent_etb: Optional[float] = None
    if raw_currency in {"USD", "EUR"}:
        warnings.append(
            f"Rent listed in {raw_currency}; omitted from asking_rent_etb to avoid currency mismatch."
        )
    else:
        asking_rent_etb = _extract_rent_etb(sanitized_text)
        if asking_rent_etb is not None and raw_currency is None:
            raw_currency = "ETB"
        if asking_rent_etb is None and negotiable:
            warnings.append("Price is negotiable with no numeric amount stated.")
        if asking_rent_etb is not None and rent_period == "unknown":
            rent_period = "monthly"

    raw_prop = ExtractedProperty(
        property_type=property_type,
        neighborhood=neighborhood,
        city=city,
        bedrooms=bedrooms,
        bathrooms=bathrooms,
        furnishing_status=furnishing_status,
        asking_rent_etb=asking_rent_etb,
    )
    cleaned_prop, final_warnings = sanitize_extracted_property(
        raw_prop,
        raw_currency=raw_currency,
        rent_period=rent_period,
        warnings=warnings,
    )

    return ExtractionResult(
        property=cleaned_prop,
        language=language,
        provider="heuristic",
        model="heuristic-v1",
        raw_currency=raw_currency,
        rent_period=rent_period,
        price_negotiable=True if negotiable else None,
        redacted_contact_info=redacted_contact_info,
        warnings=final_warnings,
        cache_hit=False,
    )


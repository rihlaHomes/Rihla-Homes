"""Fallback English/Amharic rule-based field extractor for RentScope.

Member B (AI Engineer) can swap `extract_property_fields` with her LLM extractor
as long as it returns the same dictionary keys and uses `None` for missing fields.
"""

from __future__ import annotations

import re
from typing import Any

# Common Addis Ababa neighborhoods (English + Amharic aliases)
NEIGHBORHOOD_MAP: dict[str, str] = {
    "bole": "Bole",
    "ቦሌ": "Bole",
    "kazanchis": "Kazanchis",
    "ካዛንቺስ": "Kazanchis",
    "cmc": "CMC",
    "ሲኤምሲ": "CMC",
    "ayat": "Ayat",
    "አያት": "Ayat",
    "sarbet": "Sarbet",
    "ሳርቤት": "Sarbet",
    "old airport": "Old Airport",
    "piassa": "Piassa",
    "ፒያሳ": "Piassa",
    "megenagna": "Megenagna",
    "መገናኛ": "Megenagna",
    "summit": "Summit",
    "ሰሚት": "Summit",
    "gerji": "Gerji",
    "ገርጂ": "Gerji",
    "lebu": "Lebu",
    "ለቡ": "Lebu",
    "jemo": "Jemo",
    "ጀሞ": "Jemo",
    "gotera": "Gotera",
    "ጎተራ": "Gotera",
    "hayahulet": "Hayahulet",
    "22": "Hayahulet",
    "ሀያ ሁለት": "Hayahulet",
}

PROPERTY_TYPE_PATTERNS: list[tuple[str, str]] = [
    (r"\bstudio\b|ስቱዲዮ", "studio"),
    (r"\bcondo(?:minium)?\b|ኮንዶሚኒየም", "condominium"),
    (r"\bvilla\b|ቪላ", "villa"),
    (r"\b(?:g\+\d+|house|compound)\b|ቤት", "house"),
    (r"\b(?:apartment|apt|flat)\b|አፓርታማ", "apartment"),
]


def _extract_rent_etb(text: str) -> float | None:
    lower = text.lower().replace(",", "")
    # e.g. "45k", "45.5k"
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*k\b", lower)
    if m:
        val = float(m.group(1)) * 1000
        if 2000 <= val <= 5_000_000:
            return val

    # e.g. "45000 birr", "45000 etb", "45000 ብር"
    m = re.search(r"\b(\d{4,7}(?:\.\d+)?)\s*(?:etb|birr|ብር)\b", lower)
    if m:
        val = float(m.group(1))
        if 2000 <= val <= 5_000_000:
            return val

    # Standalone realistic monthly rent number (avoid phone numbers like 09...)
    for m in re.finditer(r"(?<!\d)(\d{4,6})(?!\d)", lower):
        num = m.group(1)
        if num.startswith("0"):
            continue
        val = float(num)
        if 3000 <= val <= 1_000_000:
            return val

    return None


def _extract_bedrooms(text: str) -> int | None:
    lower = text.lower()
    if "studio" in lower or "ስቱዲዮ" in text:
        return 0
    m = re.search(r"\b(\d+)\s*(?:bed(?:room)?s?|br|bdr)\b", lower)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*መኝታ", text)
    if m:
        return int(m.group(1))
    return None


def _extract_bathrooms(text: str) -> int | None:
    lower = text.lower()
    m = re.search(r"\b(\d+)\s*(?:bath(?:room)?s?|ba)\b", lower)
    if m:
        return int(m.group(1))
    return None


def _extract_furnishing(text: str) -> str | None:
    lower = text.lower()
    if "unfurnished" in lower or "ያልተሟላ" in text:
        return "unfurnished"
    if "semi-furnished" in lower or "semi furnished" in lower:
        return "semi-furnished"
    if "furnished" in lower or "ሙሉ እቃ" in text:
        return "furnished"
    return None


def extract_property_fields(raw_text: str) -> dict[str, Any]:
    """Extract structured listing fields from raw English/Amharic text.

    Returns None for any field that is not clearly present — never guesses.
    """
    text = (raw_text or "").strip()
    lower = text.lower()

    neighborhood = None
    for alias, canonical in NEIGHBORHOOD_MAP.items():
        if alias in lower or alias in text:
            neighborhood = canonical
            break

    property_type = None
    for pattern, label in PROPERTY_TYPE_PATTERNS:
        if re.search(pattern, lower):
            property_type = label
            break

    return {
        "property_type": property_type,
        "neighborhood": neighborhood,
        "city": "Addis Ababa" if neighborhood or "addis" in lower or "አዲስ" in text else None,
        "bedrooms": _extract_bedrooms(text),
        "bathrooms": _extract_bathrooms(text),
        "furnishing_status": _extract_furnishing(text),
        "asking_rent_etb": _extract_rent_etb(text),
    }

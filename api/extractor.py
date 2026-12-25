"""Property field extractor for RentScope.

Uses Member B's AI extraction module (`extract.extract_listing`) when available,
and falls back to the built-in English/Amharic rule-based parser if `extract`
is unavailable or fails (ensuring reliable failure recovery).
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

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

TARGET_FIELDS = (
    "property_type",
    "neighborhood",
    "city",
    "bedrooms",
    "bathrooms",
    "furnishing_status",
    "asking_rent_etb",
)


def _extract_rent_etb(text: str) -> float | None:
    # Handle European/Amharic decimal comma like "0,045 million" -> "0.045 million"
    normalized = re.sub(r"(\d),(\d{1,3})\s*(million|m|ሚሊዮን)", r"\1.\2 \3", text.lower())
    lower = normalized.replace(",", "")

    m = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:million|ሚሊዮን|m)\b", lower)
    if m:
        val = float(m.group(1)) * 1_000_000
        if 2000 <= val <= 5_000_000:
            return val

    m = re.search(r"\b(\d+(?:\.\d+)?)\s*k\b", lower)
    if m:
        val = float(m.group(1)) * 1000
        if 2000 <= val <= 5_000_000:
            return val

    m = re.search(r"\b(\d{4,7}(?:\.\d+)?)\s*(?:etb|birr|ብር)\b", lower)
    if m:
        val = float(m.group(1))
        if 2000 <= val <= 5_000_000:
            return val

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


def _regex_extract(raw_text: str) -> dict[str, Any]:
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


def _coerce_ai_result(result: Any) -> dict[str, Any]:
    """Normalize ExtractionResult or ExtractedProperty into the 7-field dict."""
    for attr in ("property", "extracted", "data"):
        inner = getattr(result, attr, None)
        if inner is not None:
            result = inner
            break

    if hasattr(result, "model_dump"):
        raw_dict = result.model_dump()
    elif isinstance(result, dict):
        raw_dict = result
    else:
        raw_dict = {k: getattr(result, k, None) for k in TARGET_FIELDS}

    return {k: raw_dict.get(k) for k in TARGET_FIELDS}


def extract_property_fields(raw_text: str, use_ai: bool = True) -> dict[str, Any]:
    """Extract structured listing fields from raw English/Amharic text.

    Uses Member B's `extract.extract_listing` when `use_ai=True` and available,
    falling back to `_regex_extract` on any error. Never guesses missing fields.
    """
    text = (raw_text or "").strip()
    if not text:
        return {k: None for k in TARGET_FIELDS}

    if use_ai:
        try:
            from extract import extract_listing  # type: ignore[import-not-found]

            ai_res = extract_listing(text)
            parsed = _coerce_ai_result(ai_res)
            # Fill any fields the AI missed (e.g. "0.045 million ETB") using the regex parser
            fallback = _regex_extract(text)
            for key in TARGET_FIELDS:
                if parsed.get(key) is None and fallback.get(key) is not None:
                    parsed[key] = fallback[key]
            if any(v is not None for v in parsed.values()):
                return parsed
        except Exception as exc:  # noqa: BLE001
            logger.warning("AI extractor unavailable/failed (%s); using regex fallback.", exc)

    return _regex_extract(text)

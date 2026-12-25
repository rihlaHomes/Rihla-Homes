"""Canonicalization, language detection, and guardrails for Addis Ababa listings."""

from __future__ import annotations

import re
from typing import Optional

from extract.schema import ExtractedProperty, LanguageCode, RentPeriod

# Canonical Addis Ababa neighborhoods mapped from English variants & Amharic names.
# Longer phrases are checked first so "Bole Medhanialem" beats "Bole".
NEIGHBORHOOD_ALIASES: list[tuple[str, str]] = [
    # Multi-word / specific areas first
    ("bole medhanialem", "Bole Medhanialem"),
    ("bole medhanealem", "Bole Medhanialem"),
    ("ቦሌ መድኃኔዓለም", "Bole Medhanialem"),
    ("ቦሌ መድሀኔአለም", "Bole Medhanialem"),
    ("bole bulbula", "Bole Bulbula"),
    ("ቦሌ ቡልቡላ", "Bole Bulbula"),
    ("bole michael", "Bole Michael"),
    ("ቦሌ ሚካኤል", "Bole Michael"),
    ("bole atlas", "Bole Atlas"),
    ("ቦሌ አትላስ", "Bole Atlas"),
    ("bole arabssa", "Bole Arabsa"),
    ("bole arabsa", "Bole Arabsa"),
    ("ቦሌ አራብሳ", "Bole Arabsa"),
    ("akaki kality", "Akaki Kality"),
    ("akaki-kality", "Akaki Kality"),
    ("አቃቂ ቃሊቲ", "Akaki Kality"),
    ("gurd shola", "Gurd Shola"),
    ("ጉርድ ሾላ", "Gurd Shola"),
    ("old airport", "Old Airport"),
    ("ኦልድ ኤርፖርት", "Old Airport"),
    ("bisrate gabriel", "Bisrate Gabriel"),
    ("bisrate gebriel", "Bisrate Gabriel"),
    ("ብስራተ ገብርኤል", "Bisrate Gabriel"),
    ("22 mazoria", "22 Mazoria"),
    ("haya hulet", "22 Mazoria"),
    ("22 ማዞሪያ", "22 Mazoria"),
    ("ሃያ ሁለት", "22 Mazoria"),
    ("arat kilo", "Arat Kilo"),
    ("4 kilo", "Arat Kilo"),
    ("አራት ኪሎ", "Arat Kilo"),
    ("sidist kilo", "Sidist Kilo"),
    ("6 kilo", "Sidist Kilo"),
    ("ስድስት ኪሎ", "Sidist Kilo"),
    ("tor hailoch", "Tor Hailoch"),
    ("torhailoch", "Tor Hailoch"),
    ("ጦር ሃይሎች", "Tor Hailoch"),
    ("nifas silk", "Nifas Silk"),
    ("ንፋስ ስልክ", "Nifas Silk"),
    ("cmc michael", "CMC"),
    ("ሲኤምሲ ሚካኤል", "CMC"),
    ("hayat", "Ayat"),
    # Single-word / common neighborhoods
    ("kazanchis", "Kazanchis"),
    ("kasanchis", "Kazanchis"),
    ("ካዛንቺስ", "Kazanchis"),
    ("ካሳንቺስ", "Kazanchis"),
    ("megenagna", "Megenagna"),
    ("መገናኛ", "Megenagna"),
    ("sarbet", "Sarbet"),
    ("ሳርቤት", "Sarbet"),
    ("sar bet", "Sarbet"),
    ("gerji", "Gerji"),
    ("ገርጂ", "Gerji"),
    ("ayat", "Ayat"),
    ("አያት", "Ayat"),
    ("ሀያት", "Ayat"),
    ("cmc", "CMC"),
    ("ሲኤምሲ", "CMC"),
    ("yeka", "Yeka"),
    ("የካ", "Yeka"),
    ("yeka abado", "Yeka Abado"),
    ("yeqa", "Yeka"),
    ("summit", "Summit"),
    ("ሰሚት", "Summit"),
    ("lebu", "Lebu"),
    ("ለቡ", "Lebu"),
    ("jemo", "Jemo"),
    ("ጀሞ", "Jemo"),
    ("piassa", "Piassa"),
    ("piazza", "Piassa"),
    ("ፒያሳ", "Piassa"),
    ("mexico", "Mexico"),
    ("ሜክሲኮ", "Mexico"),
    ("kotebe", "Kotebe"),
    ("ኮተቤ", "Kotebe"),
    ("figa", "Figa"),
    ("ፊጋ", "Figa"),
    ("goro", "Goro"),
    ("ጎሮ", "Goro"),
    ("lafto", "Lafto"),
    ("ላፍቶ", "Lafto"),
    ("kality", "Kality"),
    ("ቃሊቲ", "Kality"),
    ("akaki", "Akaki"),
    ("አቃቂ", "Akaki"),
    ("bethel", "Bethel"),
    ("ቤተል", "Bethel"),
    ("asko", "Asko"),
    ("አስኮ", "Asko"),
    ("kebena", "Kebena"),
    ("ቀበና", "Kebena"),
    ("merkato", "Merkato"),
    ("መርካቶ", "Merkato"),
    ("legehar", "Legehar"),
    ("ለገሀር", "Legehar"),
    ("bulbula", "Bole Bulbula"),
    ("ቡልቡላ", "Bole Bulbula"),
    ("arabsa", "Bole Arabsa"),
    ("አራብሳ", "Bole Arabsa"),
    ("yerer", "Yerer"),
    ("የረር", "Yerer"),
    ("jackros", "Jackros"),
    ("ጃክሮስ", "Jackros"),
    ("lancha", "Lancha"),
    ("ላንቻ", "Lancha"),
    ("gotera", "Gotera"),
    ("ጎተራ", "Gotera"),
    ("kera", "Kera"),
    ("ቄራ", "Kera"),
    ("lideta", "Lideta"),
    ("ልደታ", "Lideta"),
    ("bole", "Bole"),
    ("ቦሌ", "Bole"),
]

# Sort longest-first so specific areas win over prefixes like "Bole".
NEIGHBORHOOD_ALIASES.sort(key=lambda item: len(item[0]), reverse=True)

_NEIGHBORHOOD_LOOKUP = {alias.lower(): canonical for alias, canonical in NEIGHBORHOOD_ALIASES}

_PROPERTY_TYPE_MAP: dict[str, str] = {
    "apartment": "Apartment",
    "apt": "Apartment",
    "apt.": "Apartment",
    "flat": "Apartment",
    "አፓርትመንት": "Apartment",
    "አፓርታማ": "Apartment",
    "condominium": "Condominium",
    "condo": "Condominium",
    "ኮንዶሚኒየም": "Condominium",
    "ኮንዶ": "Condominium",
    "studio": "Studio",
    "ስቱዲዮ": "Studio",
    "villa": "Villa",
    "ቪላ": "Villa",
    "compound house": "Compound House",
    "compound": "Compound House",
    "g+1": "House",
    "g+2": "House",
    "g+3": "House",
    "house": "House",
    "residential house": "House",
    "home": "House",
    "townhouse": "House",
    "ቤት": "House",
    "መኖሪያ ቤት": "House",
    "room": "Room",
    "single room": "Room",
    "ክፍል": "Room",
    "penthouse": "Apartment",
}

_FURNISHING_MAP: dict[str, str] = {
    "furnished": "Furnished",
    "fully furnished": "Furnished",
    "full furnished": "Furnished",
    "full-furnished": "Furnished",
    "fully-furnished": "Furnished",
    "በእቃ የተሟላ": "Furnished",
    "እቃ የተሟላለት": "Furnished",
    "የተሟላ": "Furnished",
    "ሙሉ በሙሉ የተሟላ": "Furnished",
    "semi-furnished": "Semi-Furnished",
    "semi furnished": "Semi-Furnished",
    "semifurnished": "Semi-Furnished",
    "partly furnished": "Semi-Furnished",
    "partially furnished": "Semi-Furnished",
    "ከፊል የተሟላ": "Semi-Furnished",
    "በከፊል የተሟላ": "Semi-Furnished",
    "unfurnished": "Unfurnished",
    "un-furnished": "Unfurnished",
    "not furnished": "Unfurnished",
    "empty": "Unfurnished",
    "bare": "Unfurnished",
    "ያለ እቃ": "Unfurnished",
    "እቃ የሌለው": "Unfurnished",
    "ባዶ": "Unfurnished",
}

_CITY_MAP: dict[str, str] = {
    "addis ababa": "Addis Ababa",
    "addis": "Addis Ababa",
    "aa": "Addis Ababa",
    "a.a": "Addis Ababa",
    "a.a.": "Addis Ababa",
    "አዲስ አበባ": "Addis Ababa",
    "አ.አ": "Addis Ababa",
    "adama": "Adama",
    "አዳማ": "Adama",
    "hawassa": "Hawassa",
    "ሀዋሳ": "Hawassa",
    "bahir dar": "Bahir Dar",
    "ባህር ዳር": "Bahir Dar",
    "bishoftu": "Bishoftu",
    "ቢሾፍቱ": "Bishoftu",
}

_ETHIOPIC_RE = re.compile(r"[\u1200-\u137F]")
_LATIN_RE = re.compile(r"[A-Za-z]")

_MIN_PLAUSIBLE_MONTHLY_ETB = 500.0
_MAX_PLAUSIBLE_MONTHLY_ETB = 2_000_000.0


def detect_language(text: str) -> LanguageCode:
    """Detect whether ad text is English, Amharic (Ethiopic), or mixed.

    Any ad containing meaningful text in both Ethiopic and Latin scripts
    (after stripping privacy placeholders) is labeled "mixed" so short
    code-switched ads like "Kazanchis studio ይከራያል" are classified accurately.
    """
    cleaned = re.sub(r"\[(phone|email|handle) removed\]", "", text)
    am_chars = len(_ETHIOPIC_RE.findall(cleaned))
    en_chars = len(_LATIN_RE.findall(cleaned))

    if am_chars == 0 and en_chars == 0:
        return "unknown"
    if am_chars > 0 and en_chars == 0:
        return "am"
    if en_chars > 0 and am_chars == 0:
        return "en"

    if am_chars >= 1 and en_chars >= 2:
        return "mixed"
    return "am" if am_chars > en_chars else "en"


def normalize_property_type(value: Optional[str]) -> Optional[str]:
    """Map English/Amharic property-type variants to canonical labels."""
    if not value:
        return None
    key = " ".join(value.strip().lower().split())
    if key in _PROPERTY_TYPE_MAP:
        return _PROPERTY_TYPE_MAP[key]
    for alias, canonical in _PROPERTY_TYPE_MAP.items():
        if alias in key:
            return canonical
    return value.strip().title()


def normalize_furnishing(value: Optional[str]) -> Optional[str]:
    """Map English/Amharic furnishing variants to canonical labels."""
    if not value:
        return None
    key = " ".join(value.strip().lower().split())
    if key in _FURNISHING_MAP:
        return _FURNISHING_MAP[key]
    if "semi" in key or "ከፊል" in key or "part" in key:
        return "Semi-Furnished"
    if "unfurn" in key or "not furn" in key or "ያለ እቃ" in key or "እቃ የሌለው" in key or "ባዶ" in key:
        return "Unfurnished"
    if "furn" in key or "የተሟላ" in key:
        return "Furnished"
    return None


def normalize_neighborhood(value: Optional[str]) -> Optional[str]:
    """Map English/Amharic Addis Ababa neighborhood variants to canonical names."""
    if not value:
        return None
    cleaned = " ".join(value.strip().split()).rstrip(",.;:")
    lowered = cleaned.lower()
    if lowered in _NEIGHBORHOOD_LOOKUP:
        return _NEIGHBORHOOD_LOOKUP[lowered]
    for alias, canonical in NEIGHBORHOOD_ALIASES:
        if len(alias) >= 4 or any("\u1200" <= ch <= "\u137f" for ch in alias):
            if alias in lowered:
                return canonical
        elif re.search(rf"\b{re.escape(alias)}\b", lowered):
            return canonical
    return cleaned.title() if cleaned.isascii() else cleaned


def normalize_city(value: Optional[str], neighborhood: Optional[str] = None) -> Optional[str]:
    """Normalize city names; infer Addis Ababa only if a known Addis area matched."""
    if value:
        key = " ".join(value.strip().lower().split()).rstrip(",.;:")
        if key in _CITY_MAP:
            return _CITY_MAP[key]
        return value.strip().title() if value.strip().isascii() else value.strip()

    if neighborhood and neighborhood in _NEIGHBORHOOD_LOOKUP.values():
        return "Addis Ababa"
    return None


def sanitize_extracted_property(
    prop: ExtractedProperty,
    *,
    raw_currency: Optional[str] = None,
    rent_period: RentPeriod = "unknown",
    warnings: Optional[list[str]] = None,
) -> tuple[ExtractedProperty, list[str]]:
    """Canonicalize values and apply safety checks to prevent bad numbers/units."""
    out_warnings = list(warnings or [])

    property_type = normalize_property_type(prop.property_type)
    neighborhood = normalize_neighborhood(prop.neighborhood)
    city = normalize_city(prop.city, neighborhood)
    furnishing_status = normalize_furnishing(prop.furnishing_status)
    asking_rent_etb = prop.asking_rent_etb

    currency_upper = (raw_currency or "").strip().upper() or None
    if currency_upper and currency_upper not in {"ETB", "BIRR", "BR"}:
        if asking_rent_etb is not None:
            out_warnings.append(
                f"Rent listed in {currency_upper}; omitted from asking_rent_etb to avoid currency mismatch."
            )
            asking_rent_etb = None

    if rent_period in {"yearly", "semi_annual", "quarterly", "daily"} and asking_rent_etb is not None:
        out_warnings.append(
            f"Rent period is '{rent_period}', not monthly; omitted from asking_rent_etb to avoid misleading comparisons."
        )
        asking_rent_etb = None

    if asking_rent_etb is not None:
        if asking_rent_etb < _MIN_PLAUSIBLE_MONTHLY_ETB:
            out_warnings.append(
                f"Extracted rent ({asking_rent_etb:g} ETB) looks implausibly low for Addis Ababa monthly rent."
            )
        elif asking_rent_etb > _MAX_PLAUSIBLE_MONTHLY_ETB:
            out_warnings.append(
                f"Extracted rent ({asking_rent_etb:g} ETB) looks implausibly high (possible typo or phone number); omitted."
            )
            asking_rent_etb = None

    cleaned = ExtractedProperty(
        property_type=property_type,
        neighborhood=neighborhood,
        city=city,
        bedrooms=prop.bedrooms,
        bathrooms=prop.bathrooms,
        furnishing_status=furnishing_status,
        asking_rent_etb=asking_rent_etb,
    )
    return cleaned, out_warnings


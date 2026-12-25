"""Filters to keep only residential rental listings in Addis Ababa."""

from __future__ import annotations

import re
from typing import Optional

# Rental intent (English + Amharic + common transliteration)
RENT_INTENT_RE = re.compile(
    r"\b(?:for\s+rent|rent(?:al|ing)?|to\s+let|lease|kiray|yemikeray|short[\s\-]?stay|daily\s+rent)\b"
    r"|ኪራይ|የሚከራይ|መከራየት|ለኪራይ|ይከራያል",
    re.IGNORECASE,
)

# Sale intent — strong negative unless explicitly also marked as rent
SALE_ONLY_RE = re.compile(
    r"\b(?:for\s+sale|selling|on\s+sale|bank\s+loan|down\s+payment|mortgage|yemishet|"
    r"invest\s+your\s+money|semi\s*finished|handover|title\s+deed)\b"
    r"|ለሽያጭ|የሚሸጥ|ይሸጣል|ሽያጭ|ቅድመ\s*ክፍያ|የሐራጅ|የተናጥል\s*ካርታ|የባንክ\s*ብድር|ቢያከራዩት|መልሰው\s*ቢሸጡት|ጫራታ",
    re.IGNORECASE,
)
# Standalone "SALE" header word (e.g., "🏡 SALE🏡" in Telegram channels)
SALE_HEADER_RE = re.compile(r"\bsale\b|ሽያጭ|ለሽያጭ|የሚሸጥ|የሐራጅ|ቅድመ\s*ክፍያ", re.IGNORECASE)
# Non-listing noise (rental contract templates, auction notices, spam)
TEMPLATE_NOISE_RE = re.compile(
    r"ኪራይ\s*ዉል|ኪራይ\s*ውል|ጫራታ|የሐራጅ|smart\s+people\s+invest",
    re.IGNORECASE,
)

# Commercial / non-residential property types (exclude when clearly not residential)
COMMERCIAL_RE = re.compile(
    r"\b(?:office\s+(?:space\s+)?for\s+rent|commercial\s+(?:space|building|property)|"
    r"warehouse|showroom|factory|shop\s+for\s+rent|store\s+for\s+rent|"
    r"land\s+for\s+rent|bare\s+land|farm\s+land|parking\s+space\s+only|"
    r"car\s+for\s+rent|vehicle\s+for\s+rent)\b"
    r"|ቢሮ\s*ኪራይ|መጋዘን|ሱቅ\s*ኪራይ|የንግድ\s*ቤት|መሬት\s*ኪራይ|መኪና\s*ኪራይ",
    re.IGNORECASE,
)

# Residential property signals
RESIDENTIAL_RE = re.compile(
    r"\b(?:apartment|flat|house|home|villa|condo(?:minium)?|studio|townhouse|"
    r"duplex|penthouse|compound|service\s+quarter|guest\s*house|room|"
    r"bedroom|bed\s*room|br\b|bdr|g\+\d|real\s*estate|residential|furnished|unfurnished)\b"
    r"|አፓርታማ|አፓርትመንት|ቪላ|ኮንዶሚኒየም|ቤት|ክፍል|መኝታ|ስቱዲዮ|ሰርቪስ|ጊቢ|መኖሪያ",
    re.IGNORECASE,
)

# Non-Addis cities (only used to exclude listings that explicitly belong elsewhere)
OTHER_CITIES_RE = re.compile(
    r"\b(?:adama|nazret|hawassa|awassa|bahir\s*dar|mekelle|dire\s*dawa|"
    r"bishoftu|debre\s*zeit|jimma|gondar|dessie|shashemene|arbaminch|hosanna|jijiga|harar|ambo)\b"
    r"|አዳማ|ሀዋሳ|ባህር\s*ዳር|መቐለ|ድሬዳዋ|ቢሾፍቱ|ጅማ|ጎንደር",
    re.IGNORECASE,
)

# Addis Ababa city & major neighborhood signals
ADDIS_RE = re.compile(
    r"\b(?:addis(?:\s+ababa)?|bole|cmc|ayat|gerji|kazanchis|sarbet|old\s*airport|"
    r"megenagna|hayahulet|22\b|4\s*kilo|6\s*kilo|piassa|piazza|mexico|lideta|kirkos|"
    r"arada|yeka|nifas\s*silk|lafto|lebu|jemmo|jemo|akaki|kality|summit|figa|"
    r"gurd\s*shola|shola|kotebe|wossen|saris|gotera|kera|olompia|olympia|meskel|"
    r"bisrate\s*gabriel|tor\s*hailoch|ayertena|kolfe|gulele|ferensay|shiromeda|"
    r"semit|jackros|jakros|cmc|kara|tulu\s*dimtu|koye\s*feche|koye|hayat|sar\s*bet|"
    r"atlas|rwanda|japan|embassy|wolosefer|wollo\s*sefer|bambis|flamingo|dembel|"
    r"bulgaria|african\s*union|au\b|uneca|eca\b|kebena|sidist\s*kilo|arat\s*kilo)\b"
    r"|አዲስ\s*አበባ|ቦሌ|ሲኤምሲ|አያት|ገርጂ|ካዛንቺስ|ሳርቤት|መገናኛ|ሀያሁለት|ፒያሳ|ሜክሲኮ|ለቡ|ጀሞ|ሰሚት|ቆጤቤ|ሳሪስ|ጎተራ|ኦሎምፒያ",
    re.IGNORECASE,
)

# Common spam / channel promo / empty noise
NOISE_MIN_LENGTH = 25


def is_addis_residential_rental(
    text: str,
    title: Optional[str] = None,
    category_hint: Optional[str] = None,
    location_hint: Optional[str] = None,
    assume_addis_source: bool = True,
) -> tuple[bool, str]:
    """Return (keep, reason) deciding whether a raw listing matches project scope."""
    combined = " \n ".join(part for part in (title, category_hint, location_hint, text) if part)
    if len(combined.strip()) < NOISE_MIN_LENGTH:
        return False, "too_short"

    if TEMPLATE_NOISE_RE.search(combined):
        return False, "non_listing_noise"

    # Must look like a rental (unless collector already guaranteed category == rent)
    cat_is_rent = bool(category_hint and re.search(r"rent|kiray|ኪራይ", category_hint, re.I))
    has_rent = cat_is_rent or bool(RENT_INTENT_RE.search(combined))
    has_sale = bool(SALE_ONLY_RE.search(combined))

    if not cat_is_rent:
        # Telegram channels often put "🏡 SALE🏡" in the header or pitch sales w/ "down payment"
        header = combined[:140]
        if SALE_HEADER_RE.search(header) and not RENT_INTENT_RE.search(header):
            return False, "sale_listing"
        if re.search(r"ቅድመ\s*ክፍያ|የተናጥል\s*ካርታ|የባንክ\s*ብድር|ቢያከራዩት|bank\s+loan|down\s+payment", combined, re.I):
            return False, "sale_listing"
        if has_sale and not has_rent:
            return False, "sale_listing"

    if not has_rent:
        return False, "not_rental"

    # Exclude clear commercial-only ads
    if COMMERCIAL_RE.search(combined) and not re.search(
        r"\b(?:apartment|villa|condo(?:minium)?|studio|bedroom|house|home)\b|አፓርታማ|ቪላ|ኮንዶሚኒየም|መኝታ",
        combined,
        re.IGNORECASE,
    ):
        return False, "commercial_non_residential"

    # Must have some residential signal (avoid random promos saying "rent")
    if not RESIDENTIAL_RE.search(combined):
        return False, "not_residential"

    # Location check: exclude explicit non-Addis cities unless Addis is also mentioned
    has_addis = bool(ADDIS_RE.search(combined))
    has_other_city = bool(OTHER_CITIES_RE.search(combined))
    if has_other_city and not has_addis:
        return False, "outside_addis_ababa"
    if not assume_addis_source and not has_addis:
        return False, "location_unknown"

    return True, "accepted"

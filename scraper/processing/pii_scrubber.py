"""PII scrubber tailored for Ethiopian residential rental listings (EN/AM/mixed).

Replaces personal identifiers with explicit placeholder tokens so the AI
Extraction team keeps the original messy sentence structure and knows where
contact information appeared, without leaking any personal data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Translate Arabic-Indic / Extended Arabic-Indic / Fullwidth digits temporarily
# when scanning phone numbers, while leaving original non-PII text untouched.
_DIGIT_TRANSLATION = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹０１２３４５６７８９",
    "012345678901234567890123456789",
)

# 1. Emails
EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)

# 2. Personal messaging / contact URLs (Telegram, WhatsApp, Viber, IMO, Facebook profile)
CONTACT_LINK_RE = re.compile(
    r"(?:https?://)?(?:www\.)?"
    r"(?:t\.me|telegram\.me|wa\.me|api\.whatsapp\.com|chat\.whatsapp\.com|"
    r"viber\.com|m\.me|fb\.com|facebook\.com/profile\.php)[^\s<>)\]]*",
    re.IGNORECASE,
)

# 3. @usernames / Telegram handles (not emails, since emails run first)
HANDLE_RE = re.compile(
    r"(?<![\w.])@([A-Za-z][A-Za-z0-9_]{3,31})\b"
)

# 4. Ethiopian & international phone numbers (mobile 09/07, landline 011, +251/00251/251)
#    Handles spaces, hyphens, dots, slashes, parentheses between digit groups.
_SEP = r"[\s.\-()]*"
ETH_PHONE_RE = re.compile(
    r"(?<!\d)"
    r"(?:"
    # +251 / 00251 / 251 prefix followed by 9 digits (mobile 9/7 or Addis landline 11)
    r"(?:\+|00)?251" + _SEP + r"(?:0" + _SEP + r")?(?:9|7|11)(?:" + _SEP + r"\d){7,8}"
    r"|"
    # Local 09xxxxxxxx or 07xxxxxxxx (10 digits total)
    r"0" + _SEP + r"[97](?:" + _SEP + r"\d){8}"
    r"|"
    # Local Addis Ababa landline 011xxxxxxx (10 digits total)
    r"0" + _SEP + r"1" + _SEP + r"1(?:" + _SEP + r"\d){7}"
    r"|"
    # Missing leading 0 mobile (rare broker shorthand like 911-22-33-44 or 9 11 22 33 44)
    r"(?:call|tel|phone|mob|mobile|contact|ስልክ|ይደውሉ)[\s:\-–—\.]{0,6}[97](?:" + _SEP + r"\d){8}"
    r"|"
    # Generic international phone +XX... (8-15 digits)
    r"\+(?!251)\d{1,3}[\s.\-]?(?:\(?\d{1,4}\)?[\s.\-]?){2,5}\d{2,4}"
    r")"
    r"(?!\d)",
    re.IGNORECASE,
)

# Keep label prefix when matching "Call 911-22-33-44"
_PHONE_LABEL_PREFIX_RE = re.compile(
    r"^((?:call|tel|phone|mob|mobile|contact|ስልክ|ይደውሉ)[\s:\-–—\.]{0,6})",
    re.IGNORECASE,
)

# 5. Short-code / bare unspaced phone right after an explicit phone label
#    e.g., "Phone: 0947-00-22-33" or "ስልክ፡ 0911223344" (fallback safety)
LABELED_PHONE_RE = re.compile(
    r"((?:phone|tel|telephone|mobile|mob|whatsapp|viber|telegram|call|sms|ስልክ(?:\s*ቁጥር)?|ቴሌግራም|ዋትስአፕ)"
    r"\s*(?:\([^)]{0,15}\))?\s*[:：\-–—=]+\s*)"
    r"((?:\+?\d[\d\s.\-()]{6,18}\d))",
    re.IGNORECASE,
)

# 6. Explicit seller / broker / agent / owner / contact names (supports both
#    line-start and inline labels, English and Amharic, incl. Ethiopic colon '፡').
LABELED_NAME_RE = re.compile(
    r"(?im)("
    r"(?:contact(?:\s+person|\s+name)?|seller(?:\s+name)?|owner(?:\s+name)?|"
    r"agent(?:\s+name)?|broker(?:\s+name)?|listed\s+by|posted\s+by|"
    r"advertiser|realtor|property\s+advisor|advisor|sales\s+agent|"
    r"name|ስም|ደላላ|ባለቤት|ወኪል|አገናኝ)"
    r"\s*[:：፡\-–—=]+\s*)"
    r"([^\n\r\[|,;]{2,55}?)"
    r"(?=\s*(?:$|\n|\r|\||,|;|\[PHONE_REMOVED\]|\[HANDLE_REMOVED\]|\[EMAIL_REMOVED\]))"
)

# Inline "Contact Ermi" / "Call Abebe" / "Ask for Dawit" when followed by line end, punctuation, or redacted token
INLINE_CONTACT_NAME_RE = re.compile(
    r"\b((?:call|contact|ask\s+for|reach|whatsapp|text)\s+)"
    r"((?:mr\.?|mrs\.?|ms\.?|ato|w/ro|ወ/ሮ|አቶ)\s+)?([A-Z][a-z]{2,20}(?:\s+[A-Z][a-z]{2,20}){0,2})"
    r"(?=\s*(?:$|[.,!?;:\n\r]|on\b|at\b|via\b|\[PHONE_REMOVED\]|\[HANDLE_REMOVED\]))",
)

# Common non-name words that might follow "Contact" or "Call" (avoid false positives)
_NON_NAME_WORDS = {
    "us", "me", "now", "today", "anytime", "directly", "owner", "agent",
    "broker", "office", "admin", "support", "team", "details", "more",
    "info", "information", "viewing", "visit", "appointment", "price",
    "house", "home", "apartment", "villa", "condo", "condominium",
    "property", "addis", "ababa", "bole", "cmc", "ayat", "gerji",
    "kazanchis", "sarbet", "mexico", "piassa", "lebu", "jemmo", "jemo",
    "meganagna", "megenagna", "old", "airport", "summit", "hayahulet",
    "haya", "hulet", "whatsapp", "telegram", "viber", "phone", "number",
    "for", "the", "and", "our", "this", "that", "here", "please",
    "serious", "buyers", "tenants", "renters", "available", "free",
    "commission", "direct", "negotiable", "furnished", "unfurnished",
    "studio", "bedroom", "modern", "luxury", "best", "good", "nice",
}

# Remove literal "[PHONE_REMOVED]" double-nesting etc.
_TOKEN_WORDS = {"[PHONE_REMOVED]", "[EMAIL_REMOVED]", "[HANDLE_REMOVED]", "[CONTACT_LINK_REMOVED]", "[NAME_REMOVED]"}

# Remaining bare 9-10 digit sequences that look like Ethiopian phone numbers without separators
_STRICT_09_CHECK_RE = re.compile(r"\b(?:09|07|011|\+?251[97])\d{7,8}\b")


@dataclass
class ScrubResult:
    text: str
    total_redacted: int = 0
    counts: dict[str, int] = field(default_factory=dict)


def _inc(counts: dict[str, int], key: str, n: int = 1) -> None:
    if n > 0:
        counts[key] = counts.get(key, 0) + n


def _is_likely_person_name(candidate: str) -> bool:
    s = candidate.strip()
    if not s or s in _TOKEN_WORDS or s.startswith("["):
        return False
    # If it contains digits (e.g., "0911..." or "2 bedrooms"), not purely a name
    if re.search(r"\d", s):
        return False
    words = [w.strip(".,:;!?()-").lower() for w in s.split() if w.strip(".,:;!?()-")]
    if not words:
        return False
    # Reject if every word is a generic real-estate / contact word
    if all(w in _NON_NAME_WORDS for w in words):
        return False
    return True


def _replace_phone_digits(text: str, counts: dict[str, int]) -> str:
    # Normalize non-ASCII digits for matching while tracking original indices 1:1
    norm = text.translate(_DIGIT_TRANSLATION)
    out_parts: list[str] = []
    last = 0
    for m in ETH_PHONE_RE.finditer(norm):
        start, end = m.span()
        matched_orig = text[start:end]
        prefix_m = _PHONE_LABEL_PREFIX_RE.match(matched_orig)
        if prefix_m:
            # Keep the label ("Phone: ") and only redact the number
            keep = prefix_m.group(1)
            out_parts.append(text[last:start] + keep + "[PHONE_REMOVED]")
        else:
            out_parts.append(text[last:start] + "[PHONE_REMOVED]")
        _inc(counts, "phone")
        last = end
    out_parts.append(text[last:])
    return "".join(out_parts)


def scrub_pii(text: str) -> ScrubResult:
    """Scrub phones, emails, handles, personal contact links, and labeled names."""
    if not text:
        return ScrubResult(text="")

    counts: dict[str, int] = {}
    out = text

    # 1. Emails first (so '@domain' isn't eaten as a handle)
    def _email_sub(_m: re.Match) -> str:
        _inc(counts, "email")
        return "[EMAIL_REMOVED]"

    out = EMAIL_RE.sub(_email_sub, out)

    # 2. Messaging / personal contact links
    def _link_sub(_m: re.Match) -> str:
        _inc(counts, "contact_link")
        return "[CONTACT_LINK_REMOVED]"

    out = CONTACT_LINK_RE.sub(_link_sub, out)

    # 3. Telegram / social @handles
    def _handle_sub(_m: re.Match) -> str:
        _inc(counts, "handle")
        return "[HANDLE_REMOVED]"

    out = HANDLE_RE.sub(_handle_sub, out)

    # 4. Ethiopian & international phone numbers (handles non-ASCII digits too)
    out = _replace_phone_digits(out, counts)

    # 5. Labeled phone numbers fallback (e.g., unusual spacing/grouping)
    def _labeled_phone_sub(m: re.Match) -> str:
        raw_num = m.group(2)
        digits = re.sub(r"\D", "", raw_num.translate(_DIGIT_TRANSLATION))
        if len(digits) >= 7:
            _inc(counts, "phone")
            return m.group(1) + "[PHONE_REMOVED]"
        return m.group(0)

    out = LABELED_PHONE_RE.sub(_labeled_phone_sub, out)

    # 6. Labeled seller/broker/contact names (e.g., "Contact :- Ermi the Ethiopia")
    def _labeled_name_sub(m: re.Match) -> str:
        label, val = m.group(1), m.group(2)
        # Skip if value is already a redacted token or clearly a generic phrase like "us anytime"
        if _is_likely_person_name(val):
            _inc(counts, "name")
            return label + "[NAME_REMOVED]"
        return m.group(0)

    out = LABELED_NAME_RE.sub(_labeled_name_sub, out)

    # 7. Inline "Call Abebe" / "Contact Mr. Dawit"
    def _inline_name_sub(m: re.Match) -> str:
        prefix = m.group(1)
        title = m.group(2) or ""
        name = m.group(3)
        full = (title + name).strip()
        if title or _is_likely_person_name(name):
            # Extra guardrail for inline (no colon): skip common English words capitalized at line start
            first_word = name.split()[0].lower()
            if title or first_word not in _NON_NAME_WORDS:
                _inc(counts, "name")
                return prefix + "[NAME_REMOVED]"
        return m.group(0)

    out = INLINE_CONTACT_NAME_RE.sub(_inline_name_sub, out)

    # Collapse repeated adjacent identical phone placeholders separated only by "/", "|", ",", "or", whitespace
    out = re.sub(
        r"(\[PHONE_REMOVED\])(?:\s*(?:/|\||,|or|ወይም)\s*\[PHONE_REMOVED\])+",
        r"\1",
        out,
        flags=re.IGNORECASE,
    )

    total = sum(counts.values())
    return ScrubResult(text=out, total_redacted=total, counts=counts)


def has_possible_leaked_phone(text: str) -> bool:
    """QA helper: returns True if any unredacted Ethiopian phone pattern remains."""
    norm = text.translate(_DIGIT_TRANSLATION)
    return bool(_STRICT_09_CHECK_RE.search(norm) or ETH_PHONE_RE.search(norm))

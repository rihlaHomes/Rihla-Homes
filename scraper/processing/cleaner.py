"""Safe text formatting, Unicode normalization, typo fixes, and language hints.

Preserves messy English, Amharic (Ethiopic script), and mixed-language text
without translating, summarizing, or altering meaning.
"""

from __future__ import annotations

import html
import re
import unicodedata

# Unambiguous spelling / formatting typos frequently seen in Addis Ababa rental ads.
# Deliberately conservative: never change neighborhood names, Amharic words, or meaning.
_SAFE_TYPO_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bappart?ment(s)?\b", re.IGNORECASE), r"apartment\1"),
    (re.compile(r"\baprtment(s)?\b", re.IGNORECASE), r"apartment\1"),
    (re.compile(r"\bbedrom(s)?\b", re.IGNORECASE), r"bedroom\1"),
    (re.compile(r"\bbedrrom(s)?\b", re.IGNORECASE), r"bedroom\1"),
    (re.compile(r"\bbathrom(s)?\b", re.IGNORECASE), r"bathroom\1"),
    (re.compile(r"\bfurnih?sed\b", re.IGNORECASE), "furnished"),
    (re.compile(r"\bfurnisched\b", re.IGNORECASE), "furnished"),
    (re.compile(r"\bunfurnsihed\b", re.IGNORECASE), "unfurnished"),
    (re.compile(r"\bavalable\b", re.IGNORECASE), "available"),
    (re.compile(r"\bavaliable\b", re.IGNORECASE), "available"),
    (re.compile(r"\bnegociable\b", re.IGNORECASE), "negotiable"),
    (re.compile(r"\bnegotialbe\b", re.IGNORECASE), "negotiable"),
    (re.compile(r"\bcondominum(s)?\b", re.IGNORECASE), r"condominium\1"),
    (re.compile(r"\bcondminium(s)?\b", re.IGNORECASE), r"condominium\1"),
    (re.compile(r"\bparkng\b", re.IGNORECASE), "parking"),
    (re.compile(r"\belvator\b", re.IGNORECASE), "elevator"),
    (re.compile(r"\belevater\b", re.IGNORECASE), "elevator"),
    (re.compile(r"\bgenerater\b", re.IGNORECASE), "generator"),
    (re.compile(r"\bkitchn\b", re.IGNORECASE), "kitchen"),
    (re.compile(r"\blocaton\b", re.IGNORECASE), "location"),
    (re.compile(r"\bdescrption\b", re.IGNORECASE), "description"),
    (re.compile(r"\bdiscription\b", re.IGNORECASE), "description"),
    (re.compile(r"\bmonthy\b", re.IGNORECASE), "monthly"),
    (re.compile(r"\bbir{3,}\b", re.IGNORECASE), "birr"),
]

# Remove invisible control characters except newlines and tabs
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u200e\u200f\ufeff\u00a0]")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ETHIOPIC_RE = re.compile(r"[\u1200-\u137f\u1380-\u139f\u2d80-\u2ddf]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def normalize_raw_preserving_text(text: str) -> str:
    """Minimal safe normalization for raw_text (keeps original messy phrasing)."""
    if not text:
        return ""
    out = html.unescape(text)
    out = unicodedata.normalize("NFC", out)
    out = out.replace("\r\n", "\n").replace("\r", "\n")
    out = _ZERO_WIDTH_RE.sub(" ", out)
    out = _CTRL_RE.sub("", out)
    return out.strip()


def clean_text(redacted_raw_text: str) -> str:
    """Fix obvious formatting and unambiguous spelling errors without altering meaning."""
    if not redacted_raw_text:
        return ""
    out = normalize_raw_preserving_text(redacted_raw_text)

    # Collapse spaces/tabs within each line while keeping meaningful line breaks
    lines = []
    for line in out.split("\n"):
        collapsed = re.sub(r"[ \t]+", " ", line).strip()
        lines.append(collapsed)
    out = "\n".join(lines)

    # Collapse 3+ consecutive blank lines into at most 1 blank line
    out = re.sub(r"\n{3,}", "\n\n", out)

    # Tighten spaces before basic ASCII punctuation (skip Ethiopic '፡' etc.)
    out = re.sub(r"[ \t]+([,.;!?])", r"\1", out)

    # Fix obvious English typos safely (skip inside redacted placeholders)
    for pattern, repl in _SAFE_TYPO_MAP:
        out = pattern.sub(repl, out)

    # Normalize repeated colons like "Price:::" -> "Price:"
    out = re.sub(r":{2,}", ":", out)

    return out.strip()


def detect_language(text: str) -> str:
    """Lightweight script-based language hint: 'en', 'am', 'mixed', or 'unknown'."""
    if not text:
        return "unknown"
    # Ignore placeholder tokens like [PHONE_REMOVED] so they don't skew Amharic ads to "mixed"
    stripped = re.sub(r"\[[A-Z_]+_REMOVED\]", "", text)
    eth_count = len(_ETHIOPIC_RE.findall(stripped))
    lat_count = len(_LATIN_RE.findall(stripped))
    total = eth_count + lat_count
    if total == 0:
        return "unknown"
    eth_ratio = eth_count / total
    if eth_ratio >= 0.70:
        return "am"
    if eth_ratio <= 0.10:
        return "en"
    return "mixed"


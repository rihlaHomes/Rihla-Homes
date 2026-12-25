"""Privacy scrubbing for rental advertisements before LLM extraction.

Matches the contact-redaction convention from the Telegram bot branch so
scraped listings (which bypass the bot) never leak phone numbers or emails.
"""

from __future__ import annotations

import re

# Matches Ethiopian mobile/landline phone formats without touching rent prices
# like "25,000 ETB" or "120000". Supports spaces or hyphens between digit groups.
_PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:\+251|00251|0)[-\s]?(?:9|7|11)(?:[-\s]?\d){7,8}(?!\w)"
)
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_TELEGRAM_HANDLE_PATTERN = re.compile(r"(?<!\w)@[A-Za-z][A-Za-z0-9_]{4,31}\b")


def redact_personal_contacts(text: str, *, redact_handles: bool = False) -> tuple[str, bool]:
    """Remove phone numbers and email addresses (and optionally @handles).

    Returns (cleaned_text, was_redacted).
    """
    redacted = False

    def _replace_phone(_match: re.Match[str]) -> str:
        nonlocal redacted
        redacted = True
        return "[phone removed]"

    def _replace_email(_match: re.Match[str]) -> str:
        nonlocal redacted
        redacted = True
        return "[email removed]"

    def _replace_handle(_match: re.Match[str]) -> str:
        nonlocal redacted
        redacted = True
        return "[handle removed]"

    cleaned = _PHONE_PATTERN.sub(_replace_phone, text)
    cleaned = _EMAIL_PATTERN.sub(_replace_email, cleaned)
    if redact_handles:
        cleaned = _TELEGRAM_HANDLE_PATTERN.sub(_replace_handle, cleaned)
    return cleaned, redacted


def normalize_whitespace(text: str) -> str:
    """Collapse excessive spaces/tabs while preserving line breaks."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


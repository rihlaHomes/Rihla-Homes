"""Input validation and privacy redaction for rental advertisement messages."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.exceptions import InvalidAdvertisementError

MIN_AD_LENGTH = 10
MIN_AD_WORDS = 2
MAX_AD_LENGTH = 2000

# Matches Ethiopian mobile/landline phone formats without touching rent prices
# like "25,000 ETB" or "120000". Supports spaces or hyphens between digit groups.
_PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:\+251|00251|0)[-\s]?(?:9|7|11)(?:[-\s]?\d){7,8}(?!\w)"
)
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


@dataclass(frozen=True)
class ValidatedAdvertisement:
    """Validated, privacy-scrubbed advertisement text ready for analysis."""

    text: str
    redacted_contact_info: bool = False


def redact_personal_contacts(text: str) -> tuple[str, bool]:
    """Remove phone numbers and email addresses before forwarding text."""
    redacted = False

    def _replace_phone(_match: re.Match[str]) -> str:
        nonlocal redacted
        redacted = True
        return "[phone removed]"

    def _replace_email(_match: re.Match[str]) -> str:
        nonlocal redacted
        redacted = True
        return "[email removed]"

    cleaned = _PHONE_PATTERN.sub(_replace_phone, text)
    cleaned = _EMAIL_PATTERN.sub(_replace_email, cleaned)
    return cleaned, redacted


def validate_advertisement(raw_text: str | None) -> ValidatedAdvertisement:
    """Validate user-submitted advertisement text and strip contact details.

    Supports English, Amharic (Ethiopic script), and mixed-language adverts.
    Does not extract property fields or compute prices.
    """
    if raw_text is None or not raw_text.strip():
        raise InvalidAdvertisementError(
            "Your message is empty. Please send a rental advertisement describing "
            "the property, neighborhood, and monthly rent."
        )

    normalized = re.sub(r"[ \t]+", " ", raw_text).strip()
    if len(normalized) > MAX_AD_LENGTH:
        raise InvalidAdvertisementError(
            f"That message is too long ({len(normalized)} characters). "
            f"Please send a single rental listing under {MAX_AD_LENGTH} characters."
        )

    cleaned, redacted = redact_personal_contacts(normalized)

    words = [word for word in cleaned.split() if word not in {"[phone", "removed]", "[email"}]
    if len(cleaned) < MIN_AD_LENGTH or len(words) < MIN_AD_WORDS:
        raise InvalidAdvertisementError(
            "That looks too short to be a rental advertisement. "
            "Please include details such as property type, neighborhood, and asking rent."
        )

    return ValidatedAdvertisement(text=cleaned, redacted_contact_info=redacted)

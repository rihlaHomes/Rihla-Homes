"""Pydantic schemas for RentScope AI Extraction.

`ExtractedProperty` intentionally mirrors `PropertyDetails` from
`docs/telegram_bot_api_proposal.md` and the Telegram bot branch's `app/models.py`
so the FastAPI backend can pass extracted fields straight into `AnalysisResult`.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

LanguageCode = Literal["en", "am", "mixed", "unknown"]
RentPeriod = Literal["monthly", "yearly", "semi_annual", "quarterly", "daily", "unknown"]


class ExtractedProperty(BaseModel):
    """Structured rental property attributes (all optional — never guess!)."""

    model_config = ConfigDict(extra="ignore")

    property_type: Optional[str] = None
    neighborhood: Optional[str] = None
    city: Optional[str] = None
    bedrooms: Optional[int] = Field(default=None, ge=0)
    bathrooms: Optional[int] = Field(default=None, ge=0)
    furnishing_status: Optional[str] = None
    asking_rent_etb: Optional[float] = Field(default=None, ge=0)

    @field_validator("property_type", "neighborhood", "city", "furnishing_status", mode="before")
    @classmethod
    def _clean_optional_str(cls, value: object) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            return None
        stripped = value.strip()
        if not stripped or stripped.lower() in {"null", "none", "n/a", "unknown", "-"}:
            return None
        return stripped

    @field_validator("bedrooms", "bathrooms", mode="before")
    @classmethod
    def _coerce_optional_int(cls, value: object) -> Optional[int]:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value if 0 <= value <= 20 else None
        if isinstance(value, float):
            if value.is_integer() and 0 <= int(value) <= 20:
                return int(value)
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned or cleaned.lower() in {"null", "none", "n/a", "unknown", "-"}:
                return None
            if cleaned.isdigit():
                num = int(cleaned)
                return num if 0 <= num <= 20 else None
        return None

    @field_validator("asking_rent_etb", mode="before")
    @classmethod
    def _coerce_optional_float(cls, value: object) -> Optional[float]:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            num = float(value)
            return num if num >= 0 else None
        if isinstance(value, str):
            cleaned = value.strip().replace(",", "")
            if not cleaned or cleaned.lower() in {"null", "none", "n/a", "unknown", "negotiable", "-"}:
                return None
            try:
                num = float(cleaned)
            except ValueError:
                return None
            return num if num >= 0 else None
        return None

    def to_property_details_dict(self) -> dict[str, object]:
        """Return only the exact 7 keys expected by PropertyDetails."""
        return self.model_dump()


class ExtractionResult(BaseModel):
    """Full result returned by the AI Extraction module."""

    model_config = ConfigDict(extra="ignore")

    property: ExtractedProperty = Field(default_factory=ExtractedProperty)
    language: LanguageCode = "unknown"
    provider: str = "heuristic"
    model: Optional[str] = None
    raw_currency: Optional[str] = None
    rent_period: RentPeriod = "unknown"
    price_negotiable: Optional[bool] = None
    redacted_contact_info: bool = False
    warnings: list[str] = Field(default_factory=list)
    cache_hit: bool = False

    def to_property_details_dict(self) -> dict[str, object]:
        """Convenience helper returning the exact backend `property` dict."""
        return self.property.to_property_details_dict()


class ExtractionError(RuntimeError):
    """Base error raised by the extraction module."""


class ExtractionProviderError(ExtractionError):
    """Raised when an LLM provider request fails or returns invalid data."""


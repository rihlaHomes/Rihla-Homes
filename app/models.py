"""Temporary proposed data contracts for the RentScope Telegram bot.

NOTE: As of implementation time, no shared schema or `docs/api_contract.md`
existed in the repository. See `docs/telegram_bot_api_proposal.md` for the
proposed contract to align with the backend and AI extraction developers.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Verdict(str, Enum):
    """Canonical rental-price comparison verdicts."""

    GOOD_DEAL = "Good Deal"
    FAIR_PRICE = "Fair Price"
    OVERPRICED = "Overpriced"
    INSUFFICIENT_DATA = "Insufficient Data"


_VERDICT_ALIASES: dict[str, Verdict] = {
    "good deal": Verdict.GOOD_DEAL,
    "good_deal": Verdict.GOOD_DEAL,
    "underpriced": Verdict.GOOD_DEAL,
    "fair price": Verdict.FAIR_PRICE,
    "fair_price": Verdict.FAIR_PRICE,
    "fair": Verdict.FAIR_PRICE,
    "overpriced": Verdict.OVERPRICED,
    "over_priced": Verdict.OVERPRICED,
    "above market": Verdict.OVERPRICED,
    "insufficient data": Verdict.INSUFFICIENT_DATA,
    "insufficient_data": Verdict.INSUFFICIENT_DATA,
    "not enough data": Verdict.INSUFFICIENT_DATA,
}


class AnalyzeRequest(BaseModel):
    """Request payload sent from the Telegram bot to the backend API."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, description="Sanitized rental advertisement text.")
    channel: str = Field(default="telegram", description="Source interface identifier.")


class PropertyDetails(BaseModel):
    """Extracted property attributes returned by the backend (all optional)."""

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
            raise ValueError("Expected a string or null.")
        stripped = value.strip()
        return stripped or None


class ComparableStats(BaseModel):
    """Comparable market statistics computed by the backend (all optional)."""

    model_config = ConfigDict(extra="ignore")

    median_rent_etb: Optional[float] = Field(default=None, ge=0)
    percentile_25_etb: Optional[float] = Field(default=None, ge=0)
    percentile_75_etb: Optional[float] = Field(default=None, ge=0)
    comparable_count: Optional[int] = Field(default=None, ge=0)
    currency: str = Field(default="ETB")
    sample_period: Optional[str] = None

    @field_validator("currency", mode="before")
    @classmethod
    def _default_currency(cls, value: object) -> str:
        if value is None:
            return "ETB"
        if isinstance(value, str) and value.strip():
            return value.strip().upper()
        raise ValueError("Currency must be a non-empty string.")


class AnalysisResult(BaseModel):
    """Structured analysis response consumed by the Telegram bot formatter."""

    model_config = ConfigDict(extra="ignore")

    verdict: Verdict
    property: PropertyDetails = Field(default_factory=PropertyDetails)
    market_stats: ComparableStats = Field(default_factory=ComparableStats)
    explanation: Optional[str] = None
    confidence: Optional[str] = None
    reliability_note: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    is_mock: bool = False

    @field_validator("verdict", mode="before")
    @classmethod
    def _normalize_verdict(cls, value: object) -> Verdict:
        if isinstance(value, Verdict):
            return value
        if isinstance(value, str):
            key = " ".join(value.strip().lower().split())
            if key in _VERDICT_ALIASES:
                return _VERDICT_ALIASES[key]
        raise ValueError(
            f"Unsupported verdict {value!r}. Expected one of: "
            + ", ".join(v.value for v in Verdict)
        )

    @field_validator("explanation", "confidence", "reliability_note", mode="before")
    @classmethod
    def _strip_optional_text(cls, value: object) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Expected a string or null.")
        stripped = value.strip()
        return stripped or None

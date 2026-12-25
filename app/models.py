"""Temporary proposed data contracts for the RentScope Telegram bot.

NOTE: As of implementation time, no shared schema or `docs/api_contract.md`
existed in the repository. See `docs/telegram_bot_api_proposal.md` for the
proposed contract to align with the backend and AI extraction developers.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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

    raw_text: str = Field(..., min_length=1, description="Sanitized rental advertisement text.")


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

    @model_validator(mode="before")
    @classmethod
    def _adapt_team_backend_schema(cls, data: object) -> object:
        """Normalize both the integrated backend schema and the original proposal."""
        if not isinstance(data, dict):
            return data

        normalized: dict[str, Any] = dict(data)

        if "property" not in normalized and "extracted" in normalized:
            normalized["property"] = normalized["extracted"]

        if "market_stats" not in normalized and isinstance(normalized.get("stats"), dict):
            stats = normalized["stats"]
            normalized["market_stats"] = {
                "median_rent_etb": stats.get("median_etb"),
                "percentile_25_etb": stats.get("p25_etb"),
                "percentile_75_etb": stats.get("p75_etb"),
                "comparable_count": stats.get("sample_count"),
                "currency": stats.get("currency", "ETB"),
                "sample_period": stats.get("sample_period"),
            }
            if "confidence" not in normalized and isinstance(stats.get("confidence"), str):
                normalized["confidence"] = stats["confidence"].strip().capitalize()

        raw_sources = normalized.get("sources")
        if isinstance(raw_sources, list):
            formatted_sources: list[str] = []
            for item in raw_sources:
                if isinstance(item, str):
                    if item.strip():
                        formatted_sources.append(item.strip())
                elif isinstance(item, dict):
                    formatted = _format_sample_source(item)
                    if formatted:
                        formatted_sources.append(formatted)
                else:
                    raise ValueError("Each item in sources must be a string or object.")
            normalized["sources"] = formatted_sources

        return normalized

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


def _format_sample_source(item: dict[str, Any]) -> str:
    """Format a SampleSource object from the backend into a readable string."""
    source_name = str(item.get("source") or "").strip()
    rent = item.get("rent_etb")
    url = str(item.get("url") or "").strip()
    parts: list[str] = []
    if source_name:
        parts.append(source_name)
    if isinstance(rent, (int, float)) and rent > 0:
        parts.append(f"{int(rent):,} ETB")
    summary = " — ".join(parts) if parts else "Comparable listing"
    if url:
        return f"{summary} ({url})"
    return summary


class SourceLink(BaseModel):
    """Structured source reference with optional clickable URL."""

    model_config = ConfigDict(extra="ignore")

    label: str
    url: Optional[str] = None


class PropertyListing(BaseModel):
    """A single real rental listing returned by /api/v1/listings/search."""

    model_config = ConfigDict(extra="ignore")

    id: int
    property_type: Optional[str] = None
    neighborhood: Optional[str] = None
    city: Optional[str] = "Addis Ababa"
    bedrooms: Optional[int] = None
    bathrooms: Optional[int] = None
    furnishing_status: Optional[str] = None
    asking_rent_etb: float
    source: str = "unknown"
    url: Optional[str] = None
    listing_date: Optional[str] = None
    image_url: Optional[str] = None


class SearchResults(BaseModel):
    """Paginated search results from /api/v1/listings/search."""

    model_config = ConfigDict(extra="ignore")

    total: int
    offset: int = 0
    limit: int = 5
    has_more: bool = False
    applied_filters: dict[str, Any] = Field(default_factory=dict)
    results: list[PropertyListing] = Field(default_factory=list)
    is_mock: bool = False

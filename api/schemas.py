"""Pydantic schemas for RentScope Backend API.

Matches docs/telegram_bot_api_proposal.md field names.
Never includes seller names or phone numbers.
"""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class ListingFields(BaseModel):
    property_type: Optional[str] = Field(None, description="e.g. apartment, condominium, villa, studio")
    neighborhood: Optional[str] = Field(None, description="e.g. Bole, Kazanchis, CMC, Ayat")
    city: Optional[str] = Field(None, description="e.g. Addis Ababa")
    bedrooms: Optional[int] = Field(None, ge=0, le=20)
    bathrooms: Optional[int] = Field(None, ge=0, le=20)
    furnishing_status: Optional[str] = Field(None, description="furnished, semi-furnished, unfurnished")
    asking_rent_etb: Optional[float] = Field(None, gt=0)


class AnalyzeRequest(BaseModel):
    raw_text: Optional[str] = Field(None, description="Raw advert text in English, Amharic, or mixed")
    fields: Optional[ListingFields] = Field(None, description="Optional pre-extracted fields")


class SampleSource(BaseModel):
    source: str
    url: Optional[str] = None
    date: Optional[str] = None
    rent_etb: float
    neighborhood: Optional[str] = None
    bedrooms: Optional[int] = None


class PriceStats(BaseModel):
    sample_count: int
    median_etb: Optional[float] = None
    p25_etb: Optional[float] = None
    p75_etb: Optional[float] = None
    min_etb: Optional[float] = None
    max_etb: Optional[float] = None
    confidence: Literal["high", "medium", "low", "insufficient"]


class AnalyzeResponse(BaseModel):
    extracted: ListingFields
    stats: PriceStats
    verdict: Literal["Good Deal", "Fair Price", "Overpriced", "Insufficient Data"]
    explanation: str
    diff_percent: Optional[float] = None
    sources: list[SampleSource] = Field(default_factory=list)


class NeighborhoodStat(BaseModel):
    neighborhood: str
    sample_count: int
    median_etb: float
    p25_etb: float
    p75_etb: float


class OverallStatsResponse(BaseModel):
    total_listings: int
    sources: dict[str, int]
    neighborhoods: list[NeighborhoodStat]


class DealItem(BaseModel):
    property_type: Optional[str] = None
    neighborhood: Optional[str] = None
    bedrooms: Optional[int] = None
    asking_rent_etb: float
    market_median_etb: float
    discount_percent: float
    source: str
    url: Optional[str] = None
    date: Optional[str] = None

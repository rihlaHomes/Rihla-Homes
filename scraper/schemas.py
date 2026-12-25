"""Shared data schemas for raw and cleaned RentScope rental listings."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Optional


@dataclass
class RawListing:
    """Unmodified listing captured directly from a public source.

    Stored ONLY under data/raw/ (gitignored) so processing can be rerun safely
    without exposing unredacted PII in version control.
    """

    listing_id: str
    source_name: str
    source_type: str  # "telegram" | "website"
    source_url: str
    source_post_id: str
    raw_text: str
    posted_date: Optional[str]  # ISO-8601 string or None
    date_precision: str  # "exact" | "date_only" | "relative_estimated" | "unknown"
    scraped_at: str  # ISO-8601 UTC string
    title: Optional[str] = None
    price_hint: Optional[str] = None
    location_hint: Optional[str] = None
    listing_category_hint: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RawListing":
        return cls(
            listing_id=data["listing_id"],
            source_name=data["source_name"],
            source_type=data["source_type"],
            source_url=data["source_url"],
            source_post_id=str(data.get("source_post_id", "")),
            raw_text=data.get("raw_text", ""),
            posted_date=data.get("posted_date"),
            date_precision=data.get("date_precision", "unknown"),
            scraped_at=data.get("scraped_at", ""),
            title=data.get("title"),
            price_hint=data.get("price_hint"),
            location_hint=data.get("location_hint"),
            listing_category_hint=data.get("listing_category_hint"),
        )


@dataclass
class CleanListing:
    """PII-scrubbed, formatted, deduplicated listing ready for AI extraction."""

    listing_id: str
    source_name: str
    source_type: str
    source_url: str
    posted_date: Optional[str]
    date_precision: str
    scraped_at: str
    raw_text: str  # Original messy phrasing with PII redacted
    cleaned_text: str  # Formatting & unambiguous typo fixes only
    language_hint: str  # "en" | "am" | "mixed" | "unknown"
    price_raw: Optional[str]
    price_etb: Optional[int]
    price_period: Optional[str]  # "monthly" | "daily" | "yearly" | "unknown" | None
    price_status: str  # "normalized_etb" | "non_etb_currency" | "ambiguous_currency" | "not_found"
    pii_redacted_count: int
    dedup_group_id: str
    dedup_group_size: int
    dedup_method: str  # "unique" | "exact_url" | "exact_text_hash" | "fuzzy_repost"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


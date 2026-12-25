"""RentScope AI Extraction module (English, Amharic, and mixed-language ads).

Public API for the FastAPI backend (Member C) and scraper pipeline (Member A):
- extract_listing(text) -> ExtractionResult
- extract_listing_async(text) -> ExtractionResult
- extract_batch(texts) -> list[ExtractionResult]
- extract_batch_async(texts) -> list[ExtractionResult]
- ExtractedProperty (exact match for the bot's PropertyDetails contract)
- ExtractionResult (ExtractedProperty + metadata/warnings)
"""

from extract.config import ExtractionSettings, load_settings
from extract.extractor import (
    ListingExtractor,
    extract_batch,
    extract_batch_async,
    extract_listing,
    extract_listing_async,
)
from extract.privacy import redact_personal_contacts
from extract.schema import ExtractedProperty, ExtractionResult

__all__ = [
    "ExtractedProperty",
    "ExtractionResult",
    "ExtractionSettings",
    "ListingExtractor",
    "extract_batch",
    "extract_batch_async",
    "extract_listing",
    "extract_listing_async",
    "load_settings",
    "redact_personal_contacts",
]


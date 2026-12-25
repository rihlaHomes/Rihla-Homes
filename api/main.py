"""FastAPI backend for RentScope (Member 3 / Person C)."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from api.database import (
    fetch_all_listings,
    fetch_matching_listings,
    init_db,
    upsert_listings,
)
from api.extractor import extract_property_fields
from api.pricing import (
    build_neighborhood_stats,
    compute_price_stats,
    evaluate_verdict,
    find_top_deals,
    pick_sample_sources,
)
from api.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    DealItem,
    ListingFields,
    OverallStatsResponse,
)

app = FastAPI(
    title="RentScope API",
    description="Market Intelligence backend for Addis Ababa rental listings (DevFest Addis 2026 - Challenge 02).",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.get("/health")
def health() -> dict[str, Any]:
    listings = fetch_all_listings()
    return {"status": "ok", "listings_count": len(listings)}


@app.get("/api/v1/listings/stats", response_model=OverallStatsResponse)
def listings_stats() -> OverallStatsResponse:
    listings = fetch_all_listings()
    sources: dict[str, int] = {}
    for row in listings:
        src = row.get("source") or "unknown"
        sources[src] = sources.get(src, 0) + 1
    neighborhoods = build_neighborhood_stats(listings)
    return OverallStatsResponse(
        total_listings=len(listings),
        sources=sources,
        neighborhoods=neighborhoods,
    )


@app.get("/api/v1/deals", response_model=list[DealItem])
def deals(limit: int = Query(default=5, ge=1, le=20)) -> list[DealItem]:
    listings = fetch_all_listings()
    return find_top_deals(listings, limit=limit)


@app.post("/api/v1/analyze", response_model=AnalyzeResponse)
def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
    if not request.raw_text and not request.fields:
        raise HTTPException(
            status_code=400,
            detail="Provide either 'raw_text' or 'fields' to analyze a listing.",
        )

    extracted_dict: dict[str, Any] = {}
    if request.raw_text:
        extracted_dict = extract_property_fields(request.raw_text)
    if request.fields:
        for key, value in request.fields.model_dump(exclude_none=True).items():
            extracted_dict[key] = value

    extracted = ListingFields(**extracted_dict)

    # Match strictly first, then broaden gracefully if too few samples
    matches = fetch_matching_listings(
        neighborhood=extracted.neighborhood,
        bedrooms=extracted.bedrooms,
        property_type=extracted.property_type,
    )
    if len(matches) < 5 and extracted.neighborhood and extracted.bedrooms is not None:
        matches = fetch_matching_listings(
            neighborhood=extracted.neighborhood,
            bedrooms=extracted.bedrooms,
        )
    if len(matches) < 5 and extracted.neighborhood:
        matches = fetch_matching_listings(neighborhood=extracted.neighborhood)

    stats = compute_price_stats(matches)
    verdict, explanation, diff_pct = evaluate_verdict(extracted.asking_rent_etb, stats)
    sources = pick_sample_sources(matches, limit=5)

    return AnalyzeResponse(
        extracted=extracted,
        stats=stats,
        verdict=verdict,  # type: ignore[arg-type]
        explanation=explanation,
        diff_percent=diff_pct,
        sources=sources,
    )


@app.post("/api/v1/listings/ingest")
def ingest_listings(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Bulk ingest endpoint for Member A's cleaned dataset (deduplicated, no PII)."""
    inserted, skipped = upsert_listings(rows)
    return {"inserted": inserted, "skipped_or_duplicate": skipped}

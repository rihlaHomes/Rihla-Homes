"""FastAPI backend for RentScope (Member 3 / Person C)."""

from __future__ import annotations

import re
from typing import Any, Optional

from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from api.database import (
    fetch_all_listings,
    fetch_listing_by_id,
    search_listings,
    fetch_matching_listings,
    init_db,
    upsert_listings,
)
from api.extractor import extract_property_fields
from api.media import fetch_listing_image_url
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
    ListingItem,
    OverallStatsResponse,
    PhotoResponse,
    SearchResponse,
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


_MAX_BUDGET_RE = re.compile(
    r"(?:under|below|less\s+than|max|up\s+to|<=?)\s*(?:etb|birr)?\s*([\d,]+(?:\.\d+)?)\s*(k)?|"
    r"([\d,]+(?:\.\d+)?)\s*(k)?\s*(?:etb|birr|ብር)?\s*(?:በታች|ወይም\s*በታች)",
    re.IGNORECASE,
)
_MIN_BUDGET_RE = re.compile(
    r"(?:over|above|more\s+than|min|at\s+least|>=?)\s*(?:etb|birr)?\s*([\d,]+(?:\.\d+)?)\s*(k)?",
    re.IGNORECASE,
)


def _parse_money_match(num_str: str, k_flag: str | None) -> float:
    val = float(num_str.replace(",", ""))
    if k_flag:
        val *= 1000.0
    return val


def _parse_search_query(query: str) -> dict[str, Any]:
    """Extract search filters from natural-language English/Amharic queries."""
    filters: dict[str, Any] = {}
    extracted = extract_property_fields(query, use_ai=False)

    if extracted.get("neighborhood"):
        filters["neighborhood"] = extracted["neighborhood"]
    if extracted.get("property_type"):
        filters["property_type"] = extracted["property_type"]
    else:
        qlow = query.lower()
        for ptype, kws in (
            ("studio", ("studios", "studio", "ስቱዲዮ")),
            ("condominium", ("condominiums", "condominium", "condos", "condo", "ኮንዶሚኒየም")),
            ("villa", ("villas", "villa", "ቪላ")),
            ("apartment", ("apartments", "apartment", "flats", "flat", "አፓርትመንት")),
            ("house", ("houses", "house", "homes", "home", "ቤት")),
        ):
            if any(re.search(rf"(?<!\w){re.escape(k)}(?!\w)", qlow) for k in kws):
                filters["property_type"] = ptype
                break
    if extracted.get("furnishing_status"):
        filters["furnishing_status"] = extracted["furnishing_status"]
    if extracted.get("bedrooms") is not None:
        if re.search(r"\d+\s*\+", query):
            filters["min_bedrooms"] = int(extracted["bedrooms"])
        else:
            filters["bedrooms"] = int(extracted["bedrooms"])

    max_m = _MAX_BUDGET_RE.search(query)
    if max_m:
        num = max_m.group(1) or max_m.group(3)
        k_flag = max_m.group(2) or max_m.group(4)
        filters["max_rent"] = _parse_money_match(num, k_flag)
    min_m = _MIN_BUDGET_RE.search(query)
    if min_m:
        filters["min_rent"] = _parse_money_match(min_m.group(1), min_m.group(2))

    # If user gave a plain budget like "Bole 25,000 ETB" with no under/over, treat as max_rent
    if "max_rent" not in filters and "min_rent" not in filters and extracted.get("asking_rent_etb"):
        filters["max_rent"] = float(extracted["asking_rent_etb"])

    return filters


@app.get("/api/v1/listings/search", response_model=SearchResponse)
def listings_search(
    neighborhood: Optional[str] = Query(default=None),
    property_type: Optional[str] = Query(default=None),
    bedrooms: Optional[int] = Query(default=None, ge=0),
    min_bedrooms: Optional[int] = Query(default=None, ge=0),
    furnishing_status: Optional[str] = Query(default=None),
    min_rent: Optional[float] = Query(default=None, ge=0),
    max_rent: Optional[float] = Query(default=None, ge=0),
    source: Optional[str] = Query(default=None),
    query: Optional[str] = Query(default=None, description="Natural-language EN/AM search"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=5, ge=1, le=200),
) -> SearchResponse:
    """Search ALL matching listings with accurate total count and pagination."""
    parsed = _parse_search_query(query) if query and query.strip() else {}

    eff_nb = neighborhood or parsed.get("neighborhood")
    eff_type = property_type or parsed.get("property_type")
    eff_br = bedrooms if bedrooms is not None else parsed.get("bedrooms")
    eff_min_br = min_bedrooms if min_bedrooms is not None else parsed.get("min_bedrooms")
    eff_furn = furnishing_status or parsed.get("furnishing_status")
    eff_min_rent = min_rent if min_rent is not None else parsed.get("min_rent")
    eff_max_rent = max_rent if max_rent is not None else parsed.get("max_rent")

    rows, total = search_listings(
        neighborhood=eff_nb,
        property_type=eff_type,
        bedrooms=eff_br,
        min_bedrooms=eff_min_br,
        furnishing_status=eff_furn,
        min_rent=eff_min_rent,
        max_rent=eff_max_rent,
        source=source,
        offset=offset,
        limit=limit,
    )

    applied: dict[str, object] = {}
    if eff_nb:
        applied["neighborhood"] = eff_nb
    if eff_type:
        applied["property_type"] = eff_type
    if eff_br is not None:
        applied["bedrooms"] = eff_br
    if eff_min_br is not None:
        applied["min_bedrooms"] = eff_min_br
    if eff_furn:
        applied["furnishing_status"] = eff_furn
    if eff_min_rent is not None:
        applied["min_rent"] = eff_min_rent
    if eff_max_rent is not None:
        applied["max_rent"] = eff_max_rent
    if source:
        applied["source"] = source

    items = [ListingItem(**row) for row in rows]
    has_more = (offset + len(items)) < total
    return SearchResponse(
        total=total,
        offset=offset,
        limit=limit,
        has_more=has_more,
        applied_filters=applied,
        results=items,
    )


@app.get("/api/v1/listings/{listing_id}/photo", response_model=PhotoResponse)
def listing_photo(listing_id: int) -> PhotoResponse:
    """Resolve the real public photo URL for a listing, or null if unavailable."""
    row = fetch_listing_by_id(listing_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Listing not found.")
    img_url = fetch_listing_image_url(row.get("url"))
    return PhotoResponse(
        id=listing_id,
        image_url=img_url,
        source=str(row.get("source") or "unknown"),
        url=row.get("url"),
    )


_WEBAPP_INDEX = Path(__file__).resolve().parent.parent / "webapp" / "index.html"


@app.get("/", include_in_schema=False)
@app.get("/miniapp", include_in_schema=False)
def miniapp() -> FileResponse:
    """Serve the RentScope Telegram Mini App / mobile web dashboard."""
    if not _WEBAPP_INDEX.exists():
        raise HTTPException(status_code=404, detail="Mini App UI not found.")
    return FileResponse(_WEBAPP_INDEX)

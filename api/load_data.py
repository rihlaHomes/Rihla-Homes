"""CLI loader to import cleaned CSV/JSON listings into SQLite with deduplication.

Supports both:
- Member A's cleaned scraper schema (`listings_clean.csv` / `.json` with
  `source_name`, `source_url`, `posted_date`, `price_etb`, `cleaned_text`, `dedup_group_id`)
- Member B's LLM-extracted schema (`property_type`, `neighborhood`, `bedrooms`, `asking_rent_etb`, etc.)

Usage:
    python -m api.load_data data/clean/listings_clean.csv
    python -m api.load_data data/clean/listings_clean.json
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

from api.database import upsert_listings
from api.extractor import extract_property_fields

SKIP_PERIODS = {"sale", "for_sale", "sell", "daily", "per_day", "night", "per_night"}


def normalize_row(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize a row from Member A or Member B into the database schema."""
    period = str(raw.get("price_period") or "").strip().lower()
    if period in SKIP_PERIODS:
        return None

    rent = raw.get("asking_rent_etb") or raw.get("price_etb") or raw.get("price")
    if rent is None or str(rent).strip() == "":
        return None
    try:
        rent_val = float(rent)
    except (TypeError, ValueError):
        return None

    # Convert yearly rent to monthly if explicitly labeled yearly/annual
    if period in {"year", "yearly", "per_year", "annual", "annually"}:
        rent_val = round(rent_val / 12.0, 0)

    # Extract missing structured fields from cleaned_text / raw_text when needed
    text = str(raw.get("cleaned_text") or raw.get("raw_text") or "")
    extracted = extract_property_fields(text, use_ai=False) if text else {}

    dedup_id = str(raw.get("dedup_group_id") or "").strip()

    return {
        "dedupe_key": dedup_id or None,
        "property_type": raw.get("property_type") or extracted.get("property_type"),
        "neighborhood": raw.get("neighborhood") or extracted.get("neighborhood"),
        "city": raw.get("city") or extracted.get("city") or "Addis Ababa",
        "bedrooms": raw.get("bedrooms") if raw.get("bedrooms") not in (None, "") else extracted.get("bedrooms"),
        "bathrooms": raw.get("bathrooms") if raw.get("bathrooms") not in (None, "") else extracted.get("bathrooms"),
        "furnishing_status": raw.get("furnishing_status") or extracted.get("furnishing_status"),
        "asking_rent_etb": rent_val,
        "source": raw.get("source") or raw.get("source_name") or "unknown",
        "url": raw.get("url") or raw.get("source_url"),
        "listing_date": raw.get("listing_date") or raw.get("posted_date") or raw.get("date"),
    }


def load_file(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            raw_rows = [dict(row) for row in csv.DictReader(f)]
    elif suffix == ".json":
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                raw_rows = data
            elif isinstance(data, dict) and isinstance(data.get("listings"), list):
                raw_rows = data["listings"]
            else:
                raise ValueError("JSON file must contain a list of listings or {'listings': [...]}")
    else:
        raise ValueError(f"Unsupported file format: {suffix}. Use .csv or .json")

    normalized: list[dict[str, Any]] = []
    for r in raw_rows:
        item = normalize_row(r)
        if item is not None:
            normalized.append(item)
    return normalized


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python -m api.load_data <path-to-csv-or-json>")
        sys.exit(1)

    path = Path(sys.argv[1])
    if not path.exists():
        print(f"File not found: {path}")
        sys.exit(1)

    rows = load_file(path)
    inserted, skipped = upsert_listings(rows)
    print(f"Loaded {path.name}: valid={len(rows)}, inserted={inserted}, skipped_or_duplicate={skipped}")


if __name__ == "__main__":
    main()

"""CLI loader to import cleaned CSV/JSON listings into SQLite with deduplication.

Usage:
    python -m api.load_data data/clean_listings.csv
    python -m api.load_data data/clean_listings.json
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

from api.database import upsert_listings


def load_file(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return [dict(row) for row in csv.DictReader(f)]
    if suffix == ".json":
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and isinstance(data.get("listings"), list):
                return data["listings"]
            raise ValueError("JSON file must contain a list of listings or {'listings': [...]}")
    raise ValueError(f"Unsupported file format: {suffix}. Use .csv or .json")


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
    print(f"Loaded {path.name}: inserted={inserted}, skipped_or_duplicate={skipped}")


if __name__ == "__main__":
    main()

"""SQLite database layer for RentScope.

Stores cleaned, deduplicated public rental listings ONLY.
No phone numbers, Telegram usernames, or seller personal details are stored.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from pathlib import Path
from typing import Any, Iterable

DB_PATH = Path(os.getenv("DB_PATH", Path(__file__).parent / "listings.db"))

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedupe_key TEXT UNIQUE NOT NULL,
    property_type TEXT,
    neighborhood TEXT,
    city TEXT DEFAULT 'Addis Ababa',
    bedrooms INTEGER,
    bathrooms INTEGER,
    furnishing_status TEXT,
    asking_rent_etb REAL NOT NULL,
    source TEXT NOT NULL,
    url TEXT,
    listing_date TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_listings_lookup
    ON listings (neighborhood, bedrooms, property_type);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path | None = None) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


def make_dedupe_key(row: dict[str, Any]) -> str:
    """Create a deterministic key to prevent duplicate listings across brokers/reposts."""
    parts = [
        str(row.get("neighborhood") or "").strip().lower(),
        str(row.get("property_type") or "").strip().lower(),
        str(row.get("bedrooms") if row.get("bedrooms") is not None else ""),
        str(row.get("furnishing_status") or "").strip().lower(),
        str(int(round(float(row.get("asking_rent_etb", 0))))),
    ]
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def upsert_listings(rows: Iterable[dict[str, Any]], db_path: Path | None = None) -> tuple[int, int]:
    """Insert cleaned listings while ignoring duplicates. Returns (inserted, skipped)."""
    init_db(db_path)
    inserted = 0
    skipped = 0

    with get_connection(db_path) as conn:
        for row in rows:
            rent = row.get("asking_rent_etb")
            if rent is None:
                skipped += 1
                continue
            try:
                rent_val = float(rent)
            except (TypeError, ValueError):
                skipped += 1
                continue
            if rent_val <= 0:
                skipped += 1
                continue

            key = row.get("dedupe_key") or make_dedupe_key({**row, "asking_rent_etb": rent_val})
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO listings (
                    dedupe_key, property_type, neighborhood, city,
                    bedrooms, bathrooms, furnishing_status,
                    asking_rent_etb, source, url, listing_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    key,
                    _clean_str(row.get("property_type")),
                    _clean_str(row.get("neighborhood")),
                    _clean_str(row.get("city")) or "Addis Ababa",
                    _clean_int(row.get("bedrooms")),
                    _clean_int(row.get("bathrooms")),
                    _clean_str(row.get("furnishing_status")),
                    rent_val,
                    _clean_str(row.get("source")) or "unknown",
                    _clean_str(row.get("url")),
                    _clean_str(row.get("listing_date") or row.get("date")),
                ),
            )
            if cur.rowcount:
                inserted += 1
            else:
                skipped += 1
        conn.commit()

    return inserted, skipped


def fetch_matching_listings(
    neighborhood: str | None = None,
    bedrooms: int | None = None,
    property_type: str | None = None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    init_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []

    if neighborhood:
        clauses.append("LOWER(neighborhood) = LOWER(?)")
        params.append(neighborhood.strip())
    if bedrooms is not None:
        clauses.append("bedrooms = ?")
        params.append(bedrooms)
    if property_type:
        clauses.append("LOWER(property_type) = LOWER(?)")
        params.append(property_type.strip())

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT property_type, neighborhood, city, bedrooms, bathrooms,
               furnishing_status, asking_rent_etb, source, url, listing_date
        FROM listings
        {where}
        ORDER BY listing_date DESC, id DESC
    """
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def fetch_all_listings(db_path: Path | None = None) -> list[dict[str, Any]]:
    return fetch_matching_listings(db_path=db_path)


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def _clean_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None

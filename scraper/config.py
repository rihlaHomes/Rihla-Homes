"""Central configuration for RentScope public data collection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
CLEAN_DIR = DATA_DIR / "clean"
REPORTS_DIR = DATA_DIR / "reports"

CLEAN_CSV_PATH = CLEAN_DIR / "listings_clean.csv"
CLEAN_JSON_PATH = CLEAN_DIR / "listings_clean.json"
REPORT_PATH = REPORTS_DIR / "collection_report.md"

USER_AGENT = "RentScopeResearchBot/1.0 (Addis Ababa rental market hackathon project; public pages only)"

# Polite throttling settings (seconds between HTTP requests)
TG_MIN_DELAY = 0.8
TG_MAX_DELAY = 1.6
WEB_MIN_DELAY = 0.7
WEB_MAX_DELAY = 1.4


@dataclass(frozen=True)
class TelegramSource:
    channel: str
    source_name: str
    limit: int
    max_pages: int = 80
    queries: tuple[Optional[str], ...] = (None,)


# Verified public Telegram channels with t.me/s/ web preview enabled (no login required)
TELEGRAM_SOURCES: list[TelegramSource] = [
    TelegramSource(
        channel="livingethio",
        source_name="tg_livingethio",
        limit=700,
        max_pages=40,
        queries=(
            "RENT", "for rent", "rental", "monthly", "per month", "/month", "/mo",
            "furnished rent", "unfurnished rent", "apartment rent", "house rent",
            "villa rent", "condo rent", "studio rent", "bole rent", "cmc rent",
            "ayat rent", "sarbet rent", "kazanchis rent", "gerji rent",
            "old airport rent", "lebu rent", "summit rent", "olompia rent",
            "mexico rent", "figa rent", "meganagna rent", "megenagna rent",
            "hayahulet rent", "1br rent", "2br rent", "3br rent", "4br rent",
            "5br rent", "g+1 rent", "g+2 rent", "ኪራይ", "የሚከራይ",
            "ለኪራይ", "ይከራያል", "አፓርታማ ኪራይ", "ቤት ኪራይ",
        ),
    ),
    TelegramSource(
        channel="kiray_bet",
        source_name="tg_kiray_bet",
        limit=180,
        max_pages=20,
        queries=(None,),
    ),
    TelegramSource(
        channel="ermitheethiopia",
        source_name="tg_ermitheethiopia",
        limit=150,
        max_pages=10,
        queries=("rent", "for rent", "apartment", "furnished", "ኪራይ", "የሚከራይ"),
    ),
    TelegramSource(
        channel="addisapartment",
        source_name="tg_addisapartment",
        limit=150,
        max_pages=20,
        queries=("rent", "ኪራይ", "የሚከራይ"),
    ),
    TelegramSource(
        channel="addishome",
        source_name="tg_addishome",
        limit=200,
        max_pages=25,
        queries=("የሚከራይ", "ኪራይ", "rent", "monthly"),
    ),
    TelegramSource(
        channel="addis_property",
        source_name="tg_addis_property",
        limit=150,
        max_pages=20,
        queries=("rent", "for rent", "rental", "monthly", "የሚከራይ", "ኪራይ"),
    ),
    TelegramSource(
        channel="addis_apartments",
        source_name="tg_addis_apartments",
        limit=150,
        max_pages=20,
        queries=("rent", "for rent", "monthly", "የሚከራይ", "ኪራይ", "bole rent", "furnished rent", "apartment rent"),
    ),
]

# Default website collection targets (robots.txt checked & respected)
JIJI_DEFAULT_LIMIT = 650
REALETHIO_DEFAULT_LIMIT = 400


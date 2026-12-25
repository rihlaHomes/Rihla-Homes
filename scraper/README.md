# RentScope — Data Scraping Module

Collects, cleans, PII-scrubs, normalizes, and deduplicates **publicly available** residential rental listings in **Addis Ababa, Ethiopia**.

## Folder Structure

```text
scraper/
├── config.py                # Verified public sources, limits, polite delays
├── schemas.py               # RawListing and CleanListing schemas
├── main.py                  # CLI entrypoint (scrape | process | all)
├── export.py                # CSV, JSON, and Markdown report exporters
├── requirements.txt
├── collectors/
│   ├── base.py              # PoliteHttpClient (throttling, retries, JSONL checkpointing)
│   ├── telegram_web.py      # Public t.me/s/<channel> collector (no login / no API keys)
│   ├── jiji_et.py           # Jiji Ethiopia Addis Ababa rentals collector
│   └── realethio.py         # Real Ethio rentals collector
├── processing/
│   ├── filters.py           # Addis Ababa residential rental filter
│   ├── pii_scrubber.py      # Ethiopian phones, emails, handles, links, labeled names
│   ├── cleaner.py           # Unicode NFC (Amharic-safe), whitespace & safe typo fixes
│   ├── price_normalizer.py  # Strict ETB normalization (only when currency is clear)
│   └── deduplicator.py      # Exact URL -> post-PII text hash -> fuzzy repost dedup
└── tests/
    └── test_processing.py
```

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r scraper\requirements.txt
```

## Usage

Run unit tests:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Scrape + clean + export everything:
```powershell
.\.venv\Scripts\python.exe -m scraper.main all
```

Re-run cleaning/deduplication/report **without re-scraping**:
```powershell
.\.venv\Scripts\python.exe -m scraper.main process
```

Run a small dry run first:
```powershell
.\.venv\Scripts\python.exe -m scraper.main all --jiji-limit 15 --realethio-limit 15 --tg-scale 0.05
```

## Outputs

- `data/raw/*.jsonl` — **Gitignored local staging only** (unredacted scraped snapshots; never commit).
- `data/clean/listings_clean.csv` — Final deduplicated, PII-scrubbed dataset (UTF-8 with BOM for Excel Amharic support; pass `--no-bom` for plain UTF-8).
- `data/clean/listings_clean.json` — Same dataset in readable UTF-8 JSON (`ensure_ascii=False`) for the AI Extraction teammate.
- `data/reports/collection_report.md` — Total collected/cleaned counts, source breakdown, dedup stats, PII audit, and methodology.


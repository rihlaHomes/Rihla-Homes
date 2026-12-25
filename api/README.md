# RentScope Backend API (Member 3 / Person C)

Independent FastAPI backend and price engine for **Challenge 02: Market Intelligence from Listings** (DevFest Addis 2026).

## Files
- `main.py` — FastAPI app with CORS enabled (`GET /health`, `GET /api/v1/listings/stats`, `GET /api/v1/deals`, `POST /api/v1/analyze`, `POST /api/v1/listings/ingest`)
- `schemas.py` — Pydantic request/response models matching `docs/telegram_bot_api_proposal.md`
- `database.py` — SQLite storage (`api/listings.db`) with deduplication and **no phone numbers or seller names**
- `extractor.py` — fallback English/Amharic parser (`extract_property_fields`) that Member B can swap with her LLM extractor
- `pricing.py` — IQR outlier removal, median, p25/p75, sample count, confidence, verdict (`Good Deal` / `Fair Price` / `Overpriced` / `Insufficient Data`), and top deals
- `load_data.py` — CLI loader for Member A's cleaned CSV/JSON dataset

## Run locally (Windows PowerShell)
```powershell
python -m pip install -r api/requirements.txt
uvicorn api.main:app --reload --port 8000
```

Interactive API docs: `http://localhost:8000/docs`

## Load real cleaned listings
```powershell
python -m api.load_data data/clean_listings.csv
```

## Connect the Telegram bot
In the bot's `.env`:
```env
USE_MOCK_API=false
BACKEND_BASE_URL=http://localhost:8000
```

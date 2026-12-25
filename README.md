# RentScope — Know the Fair Rent in Addis Ababa

> Paste any rental advert. Get the real market range in seconds.

**Live demo:** [link] | **Telegram bot:** `@your_bot` | **2-min video:** [link]

## Problem

Residential rental prices in Addis Ababa are scattered across Telegram channels and websites. Renters often overpay because there is no trusted, deduplicated price reference.

*Example:* A 2-bedroom apartment in Bole may be listed far above or below the typical asking rent with no easy way to verify.

## Solution

RentScope collects **public** rental listings, uses AI extraction to turn messy English, Amharic, and mixed-language adverts into structured data, cleans duplicates and outliers, and computes fair-price ranges (median, 25th–75th percentiles, and sample size).

Users paste any rental advert into our **Telegram bot** and get one of four honest verdicts:

- 🟢 **Good Deal** — below the typical comparable range
- 🟡 **Fair Price** — within the typical comparable range
- 🔴 **Overpriced** — above the typical comparable range
- ⚪ **Insufficient Data** — not enough comparable listings yet to judge reliably

## How It Works

```mermaid
flowchart LR
    A["Public Sources (Telegram + Web)"] --> B["Scraper & Cleaner"]
    B --> C["AI Extraction (EN / AM)"]
    C --> D["Deduplicated DB"]
    D --> E["Price Engine (FastAPI)"]
    E --> F["Telegram Bot"]
```

1. Collect public rental listings from Telegram channels and websites (no logins, no private groups).
2. Remove duplicates, outliers, and **all personal phone numbers / seller names**.
3. Extract structured fields (`property_type`, `neighborhood`, `bedrooms`, `bathrooms`, `furnishing_status`, `asking_rent_etb`).
4. Compute comparable median, 25th percentile, 75th percentile, and sample count.
5. Return the verdict and explanation directly inside Telegram — or an honest **Insufficient Data** notice when coverage is too thin.

## Key Numbers *(fill in before final submission)*

- Listings analyzed: `[N]`
- Public sources: `[N]` (at least 1 Telegram channel + 1 website)
- Extraction accuracy (50 hand-checked ads): `[XX%]`
- Automated Telegram bot tests: **54 passing** (`pytest`)

## What Is Unique

- Built specifically for **Addis Ababa** rental adverts (ETB, local neighborhoods).
- Supports **English, Amharic, and mixed-language** text.
- Runs directly inside **Telegram** — no app download or login.
- **Privacy-first:** automatically strips phone numbers and emails before analysis.
- **Honest by design:** omits missing fields and returns `Insufficient Data` instead of guessing.

## Tech Stack

- **Telegram Bot:** Python, `python-telegram-bot`, `httpx`, `pydantic`, `python-dotenv`, `pytest`
- **Backend & Price Engine:** FastAPI, pandas, SQLite / Supabase *(in progress)*
- **AI Extraction:** LLM structured extraction *(in progress)*
- **Data Collection:** Public Telegram & web scrapers *(in progress)*

## Run the Telegram Bot Locally (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Add your @BotFather token to .env (keep USE_MOCK_API=true to test without backend)
.\.venv\Scripts\python.exe -m app.bot
```

Run tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Switch to the real backend later by updating `.env`:

```env
USE_MOCK_API=false
BACKEND_BASE_URL=https://your-backend-url
ANALYZE_ENDPOINT=/api/v1/analyze
```

## Project Structure (Telegram Bot Component)

```text
app/
  bot.py          # Bot startup, polling, logging, secret-safe error handling
  config.py       # Environment configuration & validation
  handlers.py     # /start, /help, /about, advertisement & error handlers
  messages.py     # Telegram HTML message formatting (honest missing fields)
  models.py       # Proposed API contract Pydantic models
  services.py     # Shared interface: MockRentAnalysisService & RealRentAnalysisService
  validation.py   # Input validation (EN/AM) & phone/email redaction
  exceptions.py   # Domain exception hierarchy
docs/
  telegram_bot_api_proposal.md  # Proposed temporary API contract for team alignment
  SUBMISSION_DRAFT.md           # 1-page hackathon submission draft
tests/            # 54 pytest unit & async tests
```

## Limitations & Roadmap

- Current bot uses clearly labeled **mock fixtures** until the backend API is connected (`USE_MOCK_API=false`).
- Rental listings often omit details (bathrooms, furnishing); RentScope leaves them blank rather than guessing.
- **Next:** price trend charts, neighborhood comparisons, underpriced deal alerts, and optional Telegram Mini App view.

## Team

| Member | Role | Branch |
| --- | --- | --- |
| A | Data Collection & Cleaning | `feature/data-scraping` |
| B | AI Extraction (EN / AM) | `feature/ai-extraction` |
| C | Backend API & Price Engine | `feature/backend-api` |
| D | Telegram Bot, Integration & Pitch | `feature/telegram-bot` |

Built for **DevFest Addis 2026 Hackathon** (Shega × Hulugram × GDG Addis) — Challenge 02: Market Intelligence from Listings.

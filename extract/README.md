# RentScope — AI Extraction Module (`/extract`)

Branch: `feature/ai-extraction`

Converts messy **English, Amharic, and mixed-language** Addis Ababa rental advertisements into clean, validated JSON matching the exact 7-field `PropertyDetails` contract proposed by the Telegram bot branch (`docs/telegram_bot_api_proposal.md`).

## Features

- **Exact backend contract match:** `ExtractedProperty` outputs `property_type`, `neighborhood`, `city`, `bedrooms`, `bathrooms`, `furnishing_status`, and `asking_rent_etb` (all optional — returns `null` rather than guessing).
- **Privacy-first:** Automatically strips Ethiopian phone numbers (`+251...`, `09...`, `07...`, `011...`) and emails before sending text to any LLM API.
- **Multilingual & Addis-aware:** Normalizes English and Amharic names (e.g., `ቦሌ` → `Bole`, `ኮንዶ` → `Condominium`, `በእቃ የተሟላ` → `Furnished`) and parses shorthand prices (`25 ሺ`, `25k`).
- **Safety guardrails:** Excludes USD/EUR prices and non-monthly (yearly/daily) totals from `asking_rent_etb`, handles `negotiable` without inventing a price, and omits implausibly high phone-sized numbers.
- **Provider-agnostic & low-dependency:** Uses lightweight `httpx` + `pydantic` (matching the bot branch). Supports **Gemini**, **OpenAI**, **Groq**, **OpenRouter**, any custom OpenAI-compatible API, plus a built-in offline **heuristic baseline** when no API key is set.
- **Cost-saving cache:** In-memory SHA-256 caching avoids re-paying for duplicate sanitized ads.

## Setup (Windows PowerShell)

```powershell
python -m venv extract\.venv
.\extract\.venv\Scripts\python.exe -m pip install -r extract/requirements.txt
Copy-Item extract/.env.example extract/.env
# Optional: add GEMINI_API_KEY, OPENAI_API_KEY, or GROQ_API_KEY in extract/.env
```

## Run Tests

```powershell
.\extract\.venv\Scripts\python.exe -m pytest extract/tests -v -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function
```

## Run the 50-Ad Evaluation Harness

```powershell
# Run with your configured LLM (or heuristic fallback if no API key is set):
.\extract\.venv\Scripts\python.exe -m extract.evaluate

# Run explicitly with the offline heuristic baseline:
.\extract\.venv\Scripts\python.exe -m extract.evaluate --provider heuristic

# Run on 50 real anonymized ads from Member A and save a JSON report:
.\extract\.venv\Scripts\python.exe -m extract.evaluate `
  --dataset extract/eval_data/real_ads_50.jsonl `
  --report-out extract/eval_reports/latest.json
```

> **Important honesty note:** `extract/eval_data/seed_ads_50.jsonl` contains **synthetic seed ads** for development and regression testing until Member A provides 50 real anonymized public listings. Do **not** report seed-set accuracy as real-world hackathon accuracy.

## Integration Guide for Teammates

### FastAPI Backend (Member C — `feature/backend-api`)

```python
from extract import extract_listing_async

@app.post("/api/v1/analyze")
async def analyze(payload: AnalyzeRequest):
    extracted = await extract_listing_async(payload.text)
    property_dict = extracted.to_property_details_dict()
    # Pass `property_dict` straight into AnalysisResult.property!
    # Check `extracted.warnings` if you want to surface notes (e.g. USD/negotiable).
```

### Data Scraper Pipeline (Member A — `feature/data-scraping`)

```python
from extract import extract_batch

results = extract_batch(raw_scraped_texts, concurrency=5)
rows = [r.to_property_details_dict() for r in results]
```

## Files

```text
extract/
  __init__.py                  # Public exports
  config.py                    # Env config & provider selection
  privacy.py                   # Ethiopian phone/email redaction
  schema.py                    # Pydantic ExtractedProperty & ExtractionResult
  normalizer.py                # EN/AM aliases, language detection & guardrails
  prompt.py                    # LLM system/user prompt & few-shot examples
  heuristic.py                 # Offline deterministic baseline extractor
  providers.py                 # Gemini & OpenAI-compatible HTTPX clients
  extractor.py                 # Caching, validation, fallback & sync/async API
  evaluate.py                  # Field-by-field accuracy & error report CLI
  eval_data/seed_ads_50.jsonl  # 50 synthetic seed benchmark ads (EN/AM/mixed)
  tests/test_extract.py        # Automated pytest suite
  .env.example                 # Safe configuration template
  requirements.txt             # Dependencies matching the bot branch
```


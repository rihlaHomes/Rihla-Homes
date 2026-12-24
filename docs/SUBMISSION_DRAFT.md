# RentScope — 1-Page Final Submission Draft

> Fill in the bracketed `[...]` sections once Data, AI, and Backend are integrated.
> Submission deadline: **Friday 25 December, 20:00**.

## 1. Challenge
**Challenge 02 — Market Intelligence from Listings** (Residential rentals in Addis Ababa, Ethiopia).

## 2. Starting Point & What Works Now
- **Starting point:** Empty project folder at kickoff on Thursday morning.
- **Working now (Telegram Bot):** Live Telegram bot (`@your_bot`) validating English, Amharic, and mixed-language adverts, stripping phone numbers/emails for privacy, calling a dual-mode service layer (mock vs real HTTPX client), displaying structured verdicts (`Good Deal`, `Fair Price`, `Overpriced`, `Insufficient Data`), and passing `54/54` automated `pytest` tests.
- **Data / AI / Backend:** `[Update once A, B, and C merge — include real listing count, source count, extraction accuracy on 50 hand-checked ads, and live backend URL.]`

## 3. How We Used AI Tools (25% of Score)
- **What we asked:** `[Describe how you used AI to scaffold the bot / extraction prompt / tests.]`
- **How we checked its work:** Hand-checked extracted listings (`[XX%]` accuracy on 50 samples) and ran 54 automated tests covering edge cases, timeouts, missing fields, and privacy redaction.
- **Real mistake caught & fixed:**
  - *Example 1 (Bot):* During testing, `python-telegram-bot`'s `InvalidToken` error printed the rejected bot token in terminal output. We caught it and updated `app/bot.py` to catch `InvalidToken` explicitly and log only `"Unauthorized"` without echoing secrets.
  - *Example 2 (AI Extraction — Member B):* `[Add one real extraction mistake, e.g., Amharic "25 ሺ" or "negotiable" misread as a price, and how you fixed the prompt/validation.]`

## 4. Architecture & One Design Choice
```text
Telegram User → RentScope Bot (validate + redact contacts)
              → FastAPI Backend (POST /api/v1/analyze)
              → AI Extractor (EN/AM structured fields)
              → Deduplicated Listings DB (median, P25, P75, sample count)
              → Verdict + Explanation + Confidence (or Insufficient Data)
```

- **Key design choice:** We separated the bot behind a shared `RentAnalysisService` interface (`MockRentAnalysisService` vs `RealRentAnalysisService`) and switched via `USE_MOCK_API`. This let the Telegram bot be tested live end-to-end on day one without blocking on the backend, and prevented mock logic from leaking into production handlers.
- **Failure recovery:** Handles empty/short/long ads, backend timeouts, `5xx` errors, non-JSON responses, schema mismatches, and Telegram edit failures gracefully without crashing.

## 5. Buyer, Route to Market & Likely Costs
- **Primary users:** Renters in Addis Ababa checking if an advert is fair before paying.
- **Paying customers (commercial potential):** Real estate agencies, relocation services, corporate HR teams, and property portals paying for verified neighborhood benchmarks or API access.
- **Route to market:** Organic sharing inside Ethiopian Telegram rental channels where users already browse adverts.
- **Rough running costs:**
  - Hosting (bot + FastAPI + SQLite): free tier / low-cost cloud worker (`~$5–$15/month` at MVP scale).
  - LLM extraction API: pennies per thousand short listings (caching extracted results avoids re-paying).
  - Data: public listings only (zero licensing cost).

## 6. One Constraint & How We Solved It
- **Constraint:** Backend API and real scraped dataset were not ready on day one while the Telegram bot needed live testing and Checkpoint 2 proof.
- **Solution:** Defined a temporary proposed contract (`docs/telegram_bot_api_proposal.md`), built a clearly labeled mock service behind the same async interface, and kept all property/market-stat fields optional so switching to the real backend only requires changing `.env`.

## 7. Data Sources & Earlier Code Reused
- **Data sources (public only):** `[List public Telegram channels and public websites used by Member A, with no private groups/logins.]`
- **Earlier code reused:** None — built during the DevFest Addis 2026 Hackathon (using open-source libraries: `python-telegram-bot`, `httpx`, `pydantic`, `python-dotenv`, `pytest`).

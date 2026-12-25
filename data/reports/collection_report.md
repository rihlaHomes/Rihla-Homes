# RentScope Data Collection & Cleaning Report

## Summary

- **Generated at (UTC):** `2026-12-25T05:22:30Z`
- **Total raw records collected:** **1,642**
- **Passed Addis Ababa residential rental filter:** **1,414**
- **Final clean, deduplicated listings:** **1,320**
- **Number of active sources:** **8** (445 from Telegram, 875 from websites)
- **Posted date range (dated listings):** 2020-12-27 to 2026-12-25 (1,320/1,320 with dates)
- **PII items redacted (kept clean dataset):** **898** (998 across pre-dedup filtered pool)

## Sources Breakdown

| Source Name | Type | Raw Collected | Clean Deduplicated |
| :--- | :--- | ---: | ---: |
| `jiji_et` | website | 660 | 617 |
| `realethio` | website | 285 | 258 |
| `tg_addis_apartments` | telegram | 14 | 2 |
| `tg_addis_property` | telegram | 9 | 3 |
| `tg_addisapartment` | telegram | 1 | 0 |
| `tg_addishome` | telegram | 29 | 12 |
| `tg_ermitheethiopia` | telegram | 77 | 18 |
| `tg_kiray_bet` | telegram | 116 | 33 |
| `tg_livingethio` | telegram | 451 | 377 |

## Filtering Breakdown (Removed Before Dedup)

| Reason | Count |
| :--- | ---: |
| `not_rental` | 133 |
| `sale_listing` | 56 |
| `commercial_non_residential` | 21 |
| `not_residential` | 15 |
| `non_listing_noise` | 3 |

## Deduplication Breakdown

- **Input candidates (post-filter):** 1,414
- **Dropped — exact canonical URL:** 0
- **Dropped — exact normalized text hash (post-PII):** 24
- **Dropped — fuzzy near-duplicate repost:** 70
- **Kept unique listings:** 1,320
- **Unique listings with >=1 merged repost:** 60

## PII Redaction Audit

| PII Type | Redactions (Pre-Dedup Pool) |
| :--- | ---: |
| `phone` | 481 |
| `handle` | 468 |
| `name` | 37 |
| `contact_link` | 12 |
- **Total redacted in final kept dataset:** `898`
- **QA check — remaining possible Ethiopian phone patterns:** `0`

## Language Distribution (`language_hint`)

| Language | Count | Share |
| :--- | ---: | ---: |
| `en` | 1,146 | 86.8% |
| `mixed` | 133 | 10.1% |
| `am` | 41 | 3.1% |

## Price Normalization Status (`price_status`)

| Status | Count | Share |
| :--- | ---: | ---: |
| `normalized_etb` | 1,132 | 85.8% |
| `non_etb_currency` | 132 | 10.0% |
| `not_found` | 46 | 3.5% |
| `ambiguous_currency` | 10 | 0.8% |

## Date Precision (`date_precision`)

| Precision | Count |
| :--- | ---: |
| `exact` | 703 |
| `relative_estimated` | 617 |

## Methodology & Notes for AI Extraction Teammate

- **Public access only:** Collected strictly from publicly readable pages (`robots.txt` checked) with polite request throttling and no logins or private groups.
- **Raw text vs. privacy:** Truly unredacted scrapes are kept only in gitignored `data/raw/`. In committed clean datasets (`listings_clean.csv` and `listings_clean.json`), `raw_text` preserves original messy English, Amharic, and mixed phrasing with personal data replaced by explicit placeholders (`[PHONE_REMOVED]`, `[NAME_REMOVED]`, `[HANDLE_REMOVED]`, `[EMAIL_REMOVED]`, `[CONTACT_LINK_REMOVED]`).
- **Safe formatting only:** `cleaned_text` applies Unicode NFC normalization (Ethiopic-safe), collapses messy whitespace, and fixes unambiguous English typos without translating or changing meaning.
- **Strict ETB normalization:** `price_etb` is populated **only** when the currency is explicitly ETB/Birr/ብር. USD/EUR listings and bare ambiguous numbers are left `null` with `price_status` set honestly.
- **Known limitations:** Automated name redaction targets labeled seller/broker/contact lines and common inline greetings (`Call <Name>`); free-text names without labels in Amharic/English may occasionally survive and should remain a QA check item. Very short generic rental ads are intentionally not fuzzily merged to avoid collapsing distinct units.

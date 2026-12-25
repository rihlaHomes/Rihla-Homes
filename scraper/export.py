"""Export clean CSV, UTF-8 JSON, and a concise markdown collection report."""

from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import fields
from pathlib import Path
from typing import Any

from scraper.schemas import CleanListing


CSV_COLUMNS = [f.name for f in fields(CleanListing)]


def export_csv(listings: list[CleanListing], path: Path, use_bom: bool = True) -> None:
    """Write cleaned listings to CSV (UTF-8-SIG by default so Amharic opens cleanly in Excel)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    encoding = "utf-8-sig" if use_bom else "utf-8"
    with path.open("w", encoding=encoding, newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for item in listings:
            writer.writerow(item.to_dict())


def export_json(listings: list[CleanListing], path: Path) -> None:
    """Write cleaned listings to readable UTF-8 JSON (Amharic preserved unescaped)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [item.to_dict() for item in listings]
    with path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)


def export_report(
    listings: list[CleanListing],
    path: Path,
    pipeline_stats: dict[str, Any],
) -> None:
    """Write a concise, honest collection & cleaning summary report in Markdown."""
    path.parent.mkdir(parents=True, exist_ok=True)

    by_source = Counter(item.source_name for item in listings)
    by_source_type = Counter(item.source_type for item in listings)
    by_lang = Counter(item.language_hint for item in listings)
    by_price_status = Counter(item.price_status for item in listings)
    by_date_prec = Counter(item.date_precision for item in listings)
    total_pii_redactions = sum(item.pii_redacted_count for item in listings)
    with_date = sum(1 for item in listings if item.posted_date)
    dates = sorted(item.posted_date[:10] for item in listings if item.posted_date)
    date_range = f"{dates[0]} to {dates[-1]}" if dates else "N/A"
    repost_groups = sum(1 for item in listings if item.dedup_group_size > 1)

    dedup_stats = pipeline_stats.get("dedup", {})
    filter_reasons = pipeline_stats.get("filter_reasons", {})
    raw_by_source = pipeline_stats.get("raw_by_source", {})
    pii_by_type = pipeline_stats.get("pii_by_type", {})

    lines = [
        "# RentScope Data Collection & Cleaning Report",
        "",
        "## Summary",
        "",
        f"- **Generated at (UTC):** `{pipeline_stats.get('generated_at', '')}`",
        f"- **Total raw records collected:** **{pipeline_stats.get('raw_total', 0):,}**",
        f"- **Passed Addis Ababa residential rental filter:** **{pipeline_stats.get('filtered_total', 0):,}**",
        f"- **Final clean, deduplicated listings:** **{len(listings):,}**",
        f"- **Number of active sources:** **{len(by_source)}** "
        f"({by_source_type.get('telegram', 0):,} from Telegram, {by_source_type.get('website', 0):,} from websites)",
        f"- **Posted date range (dated listings):** {date_range} ({with_date:,}/{len(listings):,} with dates)",
        f"- **PII items redacted (kept clean dataset):** **{total_pii_redactions:,}** "
        f"({sum(pii_by_type.values()):,} across pre-dedup filtered pool)",
        "",
        "## Sources Breakdown",
        "",
        "| Source Name | Type | Raw Collected | Clean Deduplicated |",
        "| :--- | :--- | ---: | ---: |",
    ]
    source_types = {item.source_name: item.source_type for item in listings}
    all_sources = sorted(set(raw_by_source.keys()) | set(by_source.keys()))
    for src in all_sources:
        stype = source_types.get(src, "telegram" if src.startswith("tg_") else "website")
        lines.append(
            f"| `{src}` | {stype} | {raw_by_source.get(src, 0):,} | {by_source.get(src, 0):,} |"
        )

    lines += [
        "",
        "## Filtering Breakdown (Removed Before Dedup)",
        "",
        "| Reason | Count |",
        "| :--- | ---: |",
    ]
    for reason, cnt in sorted(filter_reasons.items(), key=lambda x: (-x[1], x[0])):
        lines.append(f"| `{reason}` | {cnt:,} |")

    lines += [
        "",
        "## Deduplication Breakdown",
        "",
        f"- **Input candidates (post-filter):** {dedup_stats.get('input_total', 0):,}",
        f"- **Dropped — exact canonical URL:** {dedup_stats.get('dropped_exact_url', 0):,}",
        f"- **Dropped — exact normalized text hash (post-PII):** {dedup_stats.get('dropped_exact_text_hash', 0):,}",
        f"- **Dropped — fuzzy near-duplicate repost:** {dedup_stats.get('dropped_fuzzy_repost', 0):,}",
        f"- **Kept unique listings:** {dedup_stats.get('kept_unique', len(listings)):,}",
        f"- **Unique listings with >=1 merged repost:** {repost_groups:,}",
        "",
        "## PII Redaction Audit",
        "",
        "| PII Type | Redactions (Pre-Dedup Pool) |",
        "| :--- | ---: |",
    ]
    for ptype, cnt in sorted(pii_by_type.items(), key=lambda x: (-x[1], x[0])):
        lines.append(f"| `{ptype}` | {cnt:,} |")
    lines += [
        f"- **Total redacted in final kept dataset:** `{total_pii_redactions:,}`",
        f"- **QA check — remaining possible Ethiopian phone patterns:** `{pipeline_stats.get('leaked_phone_qa_hits', 0)}`",
        "",
        "## Language Distribution (`language_hint`)",
        "",
        "| Language | Count | Share |",
        "| :--- | ---: | ---: |",
    ]
    total_n = max(len(listings), 1)
    for lang, cnt in by_lang.most_common():
        lines.append(f"| `{lang}` | {cnt:,} | {cnt / total_n * 100:.1f}% |")

    lines += [
        "",
        "## Price Normalization Status (`price_status`)",
        "",
        "| Status | Count | Share |",
        "| :--- | ---: | ---: |",
    ]
    for status, cnt in by_price_status.most_common():
        lines.append(f"| `{status}` | {cnt:,} | {cnt / total_n * 100:.1f}% |")

    lines += [
        "",
        "## Date Precision (`date_precision`)",
        "",
        "| Precision | Count |",
        "| :--- | ---: |",
    ]
    for prec, cnt in by_date_prec.most_common():
        lines.append(f"| `{prec}` | {cnt:,} |")

    lines += [
        "",
        "## Methodology & Notes for AI Extraction Teammate",
        "",
        "- **Public access only:** Collected strictly from publicly readable pages (`robots.txt` checked) with polite request throttling and no logins or private groups.",
        "- **Raw text vs. privacy:** Truly unredacted scrapes are kept only in gitignored `data/raw/`. In committed clean datasets (`listings_clean.csv` and `listings_clean.json`), `raw_text` preserves original messy English, Amharic, and mixed phrasing with personal data replaced by explicit placeholders (`[PHONE_REMOVED]`, `[NAME_REMOVED]`, `[HANDLE_REMOVED]`, `[EMAIL_REMOVED]`, `[CONTACT_LINK_REMOVED]`).",
        "- **Safe formatting only:** `cleaned_text` applies Unicode NFC normalization (Ethiopic-safe), collapses messy whitespace, and fixes unambiguous English typos without translating or changing meaning.",
        "- **Strict ETB normalization:** `price_etb` is populated **only** when the currency is explicitly ETB/Birr/ብር. USD/EUR listings and bare ambiguous numbers are left `null` with `price_status` set honestly.",
        "- **Known limitations:** Automated name redaction targets labeled seller/broker/contact lines and common inline greetings (`Call <Name>`); free-text names without labels in Amharic/English may occasionally survive and should remain a QA check item. Very short generic rental ads are intentionally not fuzzily merged to avoid collapsing distinct units.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


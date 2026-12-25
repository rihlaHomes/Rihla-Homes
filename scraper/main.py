"""CLI entrypoint for RentScope scraping, cleaning, deduplication, and export."""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter
from pathlib import Path
from typing import Any

from scraper import config
from scraper.collectors.base import PoliteHttpClient, utc_now_iso
from scraper.collectors.jiji_et import collect_jiji_rentals
from scraper.collectors.realethio import collect_realethio_rentals
from scraper.collectors.telegram_web import collect_telegram_channel
from scraper.export import export_csv, export_json, export_report
from scraper.processing.cleaner import clean_text, detect_language, normalize_raw_preserving_text
from scraper.processing.deduplicator import DedupCandidate, deduplicate
from scraper.processing.filters import is_addis_residential_rental
from scraper.processing.pii_scrubber import has_possible_leaked_phone, scrub_pii
from scraper.processing.price_normalizer import normalize_price
from scraper.schemas import CleanListing, RawListing

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("rentscope")


def run_scrape(
    sources: list[str],
    jiji_limit: int,
    realethio_limit: int,
    tg_scale: float = 1.0,
) -> dict[str, int]:
    """Run selected public collectors and persist raw snapshots under data/raw/."""
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    results: dict[str, int] = {}
    want_all = "all" in sources

    # 1. Public Telegram channels (t.me/s/ web preview)
    if want_all or "telegram" in sources or any(s.startswith("tg_") for s in sources):
        with PoliteHttpClient(
            user_agent=config.USER_AGENT,
            min_delay=config.TG_MIN_DELAY,
            max_delay=config.TG_MAX_DELAY,
        ) as tg_client:
            for src in config.TELEGRAM_SOURCES:
                if not (want_all or "telegram" in sources or src.source_name in sources):
                    continue
                lim = max(1, int(round(src.limit * tg_scale)))
                out_file = config.RAW_DIR / f"{src.source_name}.jsonl"
                total_wrote = 0
                for q in src.queries:
                    if total_wrote >= lim:
                        break
                    wrote = collect_telegram_channel(
                        client=tg_client,
                        channel=src.channel,
                        out_path=out_file,
                        limit=lim - total_wrote,
                        max_pages=src.max_pages,
                        query=q,
                        source_name=src.source_name,
                    )
                    total_wrote += wrote
                results[src.source_name] = total_wrote

    # 2. Jiji Ethiopia public Addis Ababa residential rentals
    if want_all or "jiji" in sources or "jiji_et" in sources or "websites" in sources:
        with PoliteHttpClient(
            user_agent=config.USER_AGENT,
            min_delay=config.WEB_MIN_DELAY,
            max_delay=config.WEB_MAX_DELAY,
        ) as web_client:
            out_file = config.RAW_DIR / "jiji_et.jsonl"
            results["jiji_et"] = collect_jiji_rentals(
                client=web_client,
                out_path=out_file,
                limit=jiji_limit,
            )

    # 3. Real Ethio public Addis Ababa residential rentals
    if want_all or "realethio" in sources or "websites" in sources:
        with PoliteHttpClient(
            user_agent=config.USER_AGENT,
            min_delay=config.WEB_MIN_DELAY,
            max_delay=config.WEB_MAX_DELAY,
        ) as web_client:
            out_file = config.RAW_DIR / "realethio.jsonl"
            results["realethio"] = collect_realethio_rentals(
                client=web_client,
                out_path=out_file,
                limit=realethio_limit,
            )

    logger.info("Scrape complete — new raw records written: %s", results)
    return results


def load_all_raw(raw_dir: Path) -> list[RawListing]:
    """Load all RawListing JSONL files from data/raw/."""
    records: list[RawListing] = []
    if not raw_dir.exists():
        return records
    for path in sorted(raw_dir.glob("*.jsonl")):
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(RawListing.from_dict(json.loads(line)))
                except (json.JSONDecodeError, KeyError) as exc:
                    logger.warning("Skipping malformed line in %s: %s", path.name, exc)
    return records


def run_process(use_bom: bool = True) -> dict[str, Any]:
    """Filter, scrub PII, normalize prices, deduplicate, export CSV/JSON/report."""
    raw_records = load_all_raw(config.RAW_DIR)
    logger.info("Loaded %d raw records from %s", len(raw_records), config.RAW_DIR)

    raw_by_source = Counter(r.source_name for r in raw_records)
    filter_reasons: Counter[str] = Counter()
    pii_by_type: Counter[str] = Counter()

    # Step 1: Filter -> PII scrub -> clean -> price normalize
    staged: list[dict[str, Any]] = []
    for r in raw_records:
        keep, reason = is_addis_residential_rental(
            text=r.raw_text,
            title=r.title,
            category_hint=r.listing_category_hint,
            location_hint=r.location_hint,
            assume_addis_source=True,
        )
        if not keep:
            filter_reasons[reason] += 1
            continue

        # Normalize raw whitespace/control chars minimally BEFORE scrubbing
        raw_norm = normalize_raw_preserving_text(r.raw_text)
        # Extract price on raw text BEFORE scrubbing (still safe; output only stores price snippet/number)
        price_res = normalize_price(raw_norm, price_hint=r.price_hint)
        # Scrub all PII from raw_text so zero personal info enters clean outputs
        scrub = scrub_pii(raw_norm)
        for k, v in scrub.counts.items():
            pii_by_type[k] += v

        # Build companion cleaned_text (formatting + obvious typos only)
        cleaned = clean_text(scrub.text)
        # Also scrub price_raw defensively in case a weird phone fragment matched
        price_raw_safe = scrub_pii(price_res.price_raw).text if price_res.price_raw else None
        lang = detect_language(scrub.text)

        staged.append(
            {
                "raw": r,
                "redacted_raw": scrub.text,
                "cleaned": cleaned,
                "lang": lang,
                "price": price_res,
                "price_raw_safe": price_raw_safe,
                "pii_count": scrub.total_redacted,
            }
        )

    logger.info(
        "After filtering: %d kept, %d removed (%s)",
        len(staged),
        sum(filter_reasons.values()),
        dict(filter_reasons),
    )

    # Step 2: Multi-stage deduplication & repost removal
    dedup_candidates = [
        DedupCandidate(
            listing_id=item["raw"].listing_id,
            source_name=item["raw"].source_name,
            source_url=item["raw"].source_url,
            source_post_id=item["raw"].source_post_id,
            posted_date=item["raw"].posted_date,
            redacted_text=item["redacted_raw"],
            price_etb=item["price"].price_etb,
        )
        for item in staged
    ]
    dedup_res = deduplicate(dedup_candidates)
    by_id = {item["raw"].listing_id: item for item in staged}

    clean_listings: list[CleanListing] = []
    leaked_phone_qa_hits = 0
    for lid in dedup_res.kept_ids:
        item = by_id[lid]
        r: RawListing = item["raw"]
        dec = dedup_res.decisions[lid]
        p = item["price"]

        if has_possible_leaked_phone(item["redacted_raw"]) or has_possible_leaked_phone(item["cleaned"]):
            leaked_phone_qa_hits += 1

        clean_listings.append(
            CleanListing(
                listing_id=r.listing_id,
                source_name=r.source_name,
                source_type=r.source_type,
                source_url=r.source_url,
                posted_date=r.posted_date,
                date_precision=r.date_precision,
                scraped_at=r.scraped_at,
                raw_text=item["redacted_raw"],
                cleaned_text=item["cleaned"],
                language_hint=item["lang"],
                price_raw=item["price_raw_safe"],
                price_etb=p.price_etb,
                price_period=p.price_period,
                price_status=p.price_status,
                pii_redacted_count=item["pii_count"],
                dedup_group_id=dec.dedup_group_id,
                dedup_group_size=dedup_res.group_sizes[dec.dedup_group_id],
                dedup_method=dec.dedup_method,
            )
        )

    # Sort clean listings newest first (undated last) for convenient inspection
    clean_listings.sort(key=lambda x: (0 if x.posted_date else 1, x.posted_date or ""), reverse=False)
    dated = [x for x in clean_listings if x.posted_date]
    undated = [x for x in clean_listings if not x.posted_date]
    dated.sort(key=lambda x: x.posted_date or "", reverse=True)
    clean_listings = dated + undated

    pipeline_stats = {
        "generated_at": utc_now_iso(),
        "raw_total": len(raw_records),
        "raw_by_source": dict(raw_by_source),
        "filtered_total": len(staged),
        "filter_reasons": dict(filter_reasons),
        "dedup": dedup_res.stats,
        "pii_by_type": dict(pii_by_type),
        "leaked_phone_qa_hits": leaked_phone_qa_hits,
    }

    export_csv(clean_listings, config.CLEAN_CSV_PATH, use_bom=use_bom)
    export_json(clean_listings, config.CLEAN_JSON_PATH)
    export_report(clean_listings, config.REPORT_PATH, pipeline_stats)

    logger.info(
        "Exported %d clean unique listings -> %s | %s | %s (phone QA hits=%d)",
        len(clean_listings),
        config.CLEAN_CSV_PATH,
        config.CLEAN_JSON_PATH,
        config.REPORT_PATH,
        leaked_phone_qa_hits,
    )
    return pipeline_stats


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="RentScope Data Collection & Cleaning CLI")
    parser.add_argument(
        "command",
        choices=["scrape", "process", "all"],
        help="Run scraping, processing only, or both.",
    )
    parser.add_argument(
        "--source",
        nargs="+",
        default=["all"],
        help="Sources to scrape: all, telegram, websites, jiji_et, realethio, or tg_<channel>.",
    )
    parser.add_argument("--jiji-limit", type=int, default=config.JIJI_DEFAULT_LIMIT)
    parser.add_argument("--realethio-limit", type=int, default=config.REALETHIO_DEFAULT_LIMIT)
    parser.add_argument(
        "--tg-scale",
        type=float,
        default=1.0,
        help="Multiplier for per-channel Telegram limits (e.g., 0.1 for dry-run).",
    )
    parser.add_argument(
        "--no-bom",
        action="store_true",
        help="Write plain UTF-8 CSV without Excel BOM.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.command in ("scrape", "all"):
        run_scrape(
            sources=args.source,
            jiji_limit=args.jiji_limit,
            realethio_limit=args.realethio_limit,
            tg_scale=args.tg_scale,
        )
    if args.command in ("process", "all"):
        run_process(use_bom=not args.no_bom)


if __name__ == "__main__":
    main()


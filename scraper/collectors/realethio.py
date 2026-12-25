"""Collector for public Addis Ababa rental listings on Real Ethio (realethio.com).

Follows robots.txt rules (only /status/for-rent/ pagination and /property/<slug>/
detail pages; never crawls disallowed filter parameter combinations).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup

from scraper.collectors.base import PoliteHttpClient, append_jsonl, load_seen_ids, utc_now_iso
from scraper.schemas import RawListing

logger = logging.getLogger(__name__)

LIST_URL_BASE = "https://realethio.com/status/for-rent/"
SOURCE_NAME = "realethio"

_DATE_PUB_RE = re.compile(r'"datePublished"\s*:\s*"([^"]+)"')
_DATE_MOD_RE = re.compile(r'"dateModified"\s*:\s*"([^"]+)"')


def _extract_slug(url: str) -> str:
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    return re.sub(r"[^A-Za-z0-9_\-]+", "_", slug)[:64]


def _parse_listing_links(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    seen: list[str] = []
    seen_set: set[str] = set()
    for a in soup.select('a[href^="https://realethio.com/property/"]'):
        href = a.get("href", "").split("?", 1)[0].split("#", 1)[0].strip()
        if not href or href.rstrip("/") == "https://realethio.com/property":
            continue
        if href not in seen_set:
            seen_set.add(href)
            seen.append(href)
    return seen


def _parse_detail_page(html: str, url: str) -> Optional[RawListing]:
    soup = BeautifulSoup(html, "html.parser")
    title_el = soup.select_one("h1")
    title = title_el.get_text(" ", strip=True) if title_el else ""

    price_el = soup.select_one(".item-price, .single-property-price, .price")
    price_hint = price_el.get_text(" ", strip=True) if price_el else None

    addr_el = soup.select_one(".item-address, .detail-address, address")
    location_hint = addr_el.get_text(" ", strip=True) if addr_el else "Addis Ababa"

    desc_el = soup.select_one(
        "#property-description-wrap .block-content-wrap, "
        ".property-description, "
        ".block-content-wrap"
    )
    desc = desc_el.get_text("\n", strip=True) if desc_el else ""

    posted_date: Optional[str] = None
    date_precision = "unknown"
    m_pub = _DATE_PUB_RE.search(html)
    if m_pub:
        posted_date = m_pub.group(1)
        date_precision = "exact"
    else:
        meta_mod = soup.select_one('meta[property="article:modified_time"]')
        if meta_mod and meta_mod.get("content"):
            posted_date = meta_mod["content"]
            date_precision = "exact"
        else:
            m_mod = _DATE_MOD_RE.search(html)
            if m_mod:
                posted_date = m_mod.group(1)
                date_precision = "exact"

    parts: list[str] = []
    if title:
        parts.append(title)
    if price_hint:
        parts.append(f"Price: {price_hint}")
    if location_hint:
        parts.append(f"Location: {location_hint}")
    if desc:
        parts.append(desc)
    raw_text = "\n".join(p for p in parts if p).strip()
    if not raw_text:
        return None

    slug = _extract_slug(url)
    return RawListing(
        listing_id=f"{SOURCE_NAME}_{slug}",
        source_name=SOURCE_NAME,
        source_type="website",
        source_url=url,
        source_post_id=slug,
        raw_text=raw_text,
        posted_date=posted_date,
        date_precision=date_precision,
        scraped_at=utc_now_iso(),
        title=title or None,
        price_hint=price_hint,
        location_hint=location_hint,
        listing_category_hint="for-rent",
    )


def collect_realethio_rentals(
    client: PoliteHttpClient,
    out_path: Path,
    limit: int = 450,
    start_page: int = 1,
    max_pages: int = 70,
) -> int:
    """Collect Addis Ababa residential rentals from realethio.com into JSONL."""
    seen_ids = load_seen_ids(out_path)
    new_written = 0

    logger.info(
        "Starting RealEthio collector: limit=%d start_page=%d existing=%d",
        limit,
        start_page,
        len(seen_ids),
    )

    for page in range(start_page, start_page + max_pages):
        if new_written >= limit:
            break
        list_url = LIST_URL_BASE if page == 1 else f"{LIST_URL_BASE}page/{page}/"
        list_html = client.get_text(list_url)
        if not list_html:
            logger.warning("RealEthio page %d failed; stopping.", page)
            break

        links = _parse_listing_links(list_html)
        if not links:
            logger.info("RealEthio page %d returned 0 property links; stopping.", page)
            break

        batch: list[RawListing] = []
        for url in links:
            if new_written + len(batch) >= limit:
                break
            lid = f"{SOURCE_NAME}_{_extract_slug(url)}"
            if lid in seen_ids:
                continue
            detail_html = client.get_text(url)
            if not detail_html:
                continue
            rec = _parse_detail_page(detail_html, url)
            if rec:
                batch.append(rec)
                seen_ids.add(rec.listing_id)

        if batch:
            new_written += append_jsonl(out_path, batch)

        logger.info(
            "RealEthio page %d: links=%d new=%d total_new=%d/%d",
            page,
            len(links),
            len(batch),
            new_written,
            limit,
        )

    return new_written


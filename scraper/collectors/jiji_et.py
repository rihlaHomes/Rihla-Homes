"""Collector for public Addis Ababa rental listings on Jiji Ethiopia (jiji.com.et).

Follows robots.txt rules (public listing & detail pages only; no login, no
disallowed paths like /admin/, /crm/, /test/, /auth/).
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scraper.collectors.base import PoliteHttpClient, append_jsonl, load_seen_ids, utc_now_iso
from scraper.schemas import RawListing

logger = logging.getLogger(__name__)

BASE_URL = "https://jiji.com.et"
CATEGORY_URL = "https://jiji.com.et/addis-ababa/houses-apartments-for-rent"
SOURCE_NAME = "jiji_et"

_REL_TIME_RE = re.compile(
    r"(\d+)\s*(min(?:ute)?s?|h(?:our|r)?s?|d(?:ay)?s?|w(?:eek)?s?|m(?:onth)?s?|y(?:ear)?s?)\s+ago",
    re.IGNORECASE,
)


def _parse_relative_date(text: str, now: datetime) -> tuple[Optional[str], str]:
    """Convert 'Addis Ababa, Bole, 48 min ago' or '3 days ago' into ISO-8601."""
    if not text:
        return None, "unknown"
    lower = text.lower()
    if "just now" in lower or "today" in lower:
        return now.replace(microsecond=0).isoformat().replace("+00:00", "Z"), "relative_estimated"
    if "yesterday" in lower:
        dt = now - timedelta(days=1)
        return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z"), "relative_estimated"
    m = _REL_TIME_RE.search(text)
    if not m:
        return None, "unknown"
    num = int(m.group(1))
    unit = m.group(2).lower()
    if unit.startswith("min"):
        dt = now - timedelta(minutes=num)
    elif unit.startswith("h"):
        dt = now - timedelta(hours=num)
    elif unit.startswith("d"):
        dt = now - timedelta(days=num)
    elif unit.startswith("w"):
        dt = now - timedelta(weeks=num)
    elif unit.startswith("m"):
        dt = now - timedelta(days=num * 30)
    elif unit.startswith("y"):
        dt = now - timedelta(days=num * 365)
    else:
        return None, "unknown"
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z"), "relative_estimated"


def _extract_post_id(url: str) -> str:
    """Extract Jiji advert slug ID from ...-<id>.html."""
    m = re.search(r"-([A-Za-z0-9]{10,})\.html$", url)
    if m:
        return m.group(1)
    return re.sub(r"[^A-Za-z0-9]+", "_", url)[-24:]


def _parse_listing_links(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    seen: list[str] = []
    seen_set: set[str] = set()
    for a in soup.select('a[href*="/houses-apartments-for-rent/"][href*=".html"]'):
        href = a.get("href", "").split("?", 1)[0].strip()
        if not href:
            continue
        full = urljoin(BASE_URL, href)
        if full not in seen_set:
            seen_set.add(full)
            seen.append(full)
    return seen


def _parse_detail_page(html: str, url: str) -> Optional[RawListing]:
    soup = BeautifulSoup(html, "html.parser")
    title_el = soup.select_one("h1")
    title = title_el.get_text(" ", strip=True) if title_el else ""

    price_el = soup.select_one('.qa-advert-price-view-value, [itemprop="price"], .b-advert-price__value')
    price_hint = price_el.get_text(" ", strip=True) if price_el else None

    desc_el = soup.select_one('.qa-description-text, [itemprop="description"], .b-advert__description-text')
    desc = desc_el.get_text("\n", strip=True) if desc_el else ""

    attrs = [e.get_text(" ", strip=True) for e in soup.select(".b-advert-attribute")]
    info_stats = [e.get_text(" ", strip=True) for e in soup.select(".b-advert-info-statistics")]

    now = datetime.now(timezone.utc)
    posted_date: Optional[str] = None
    date_precision = "unknown"
    location_hint = "Addis Ababa"
    for stat in info_stats:
        if "addis" in stat.lower() or "ago" in stat.lower() or "today" in stat.lower() or "yesterday" in stat.lower():
            location_hint = stat
            dt, prec = _parse_relative_date(stat, now)
            if dt:
                posted_date, date_precision = dt, prec
                break

    # Build a faithful raw_text preserving messy title, price, attributes, and description
    parts: list[str] = []
    if title:
        parts.append(title)
    if price_hint:
        parts.append(f"Price: {price_hint}")
    if desc:
        parts.append(desc)
    if attrs:
        parts.append("\n".join(attrs[:12]))
    raw_text = "\n".join(p for p in parts if p).strip()
    if not raw_text:
        return None

    post_id = _extract_post_id(url)
    return RawListing(
        listing_id=f"{SOURCE_NAME}_{post_id}",
        source_name=SOURCE_NAME,
        source_type="website",
        source_url=url,
        source_post_id=post_id,
        raw_text=raw_text,
        posted_date=posted_date,
        date_precision=date_precision,
        scraped_at=utc_now_iso(),
        title=title or None,
        price_hint=price_hint,
        location_hint=location_hint,
        listing_category_hint="houses-apartments-for-rent",
    )


def collect_jiji_rentals(
    client: PoliteHttpClient,
    out_path: Path,
    limit: int = 550,
    start_page: int = 1,
    max_pages: int = 45,
) -> int:
    """Collect Addis Ababa residential rentals from Jiji Ethiopia into JSONL."""
    seen_ids = load_seen_ids(out_path)
    new_written = 0

    logger.info(
        "Starting Jiji collector: limit=%d start_page=%d existing=%d",
        limit,
        start_page,
        len(seen_ids),
    )

    for page in range(start_page, start_page + max_pages):
        if new_written >= limit:
            break
        list_url = f"{CATEGORY_URL}?page={page}" if page > 1 else CATEGORY_URL
        list_html = client.get_text(list_url)
        if not list_html:
            logger.warning("Jiji page %d failed; stopping.", page)
            break

        links = _parse_listing_links(list_html)
        if not links:
            logger.info("Jiji page %d had 0 listing links; stopping.", page)
            break

        batch: list[RawListing] = []
        for url in links:
            if new_written + len(batch) >= limit:
                break
            lid = f"{SOURCE_NAME}_{_extract_post_id(url)}"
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
            "Jiji page %d: links=%d new=%d total_new=%d/%d",
            page,
            len(links),
            len(batch),
            new_written,
            limit,
        )

    return new_written


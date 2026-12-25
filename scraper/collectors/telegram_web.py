"""Collector for public Telegram channels via https://t.me/s/<channel>.

Accesses ONLY publicly viewable web preview pages (no login, no Telegram API
keys, no private groups). Supports optional search query (?q=...) and
backward pagination (?before=<post_id>) with JSONL checkpointing.
"""

from __future__ import annotations

import logging
import urllib.parse
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup

from scraper.collectors.base import PoliteHttpClient, append_jsonl, load_seen_ids, utc_now_iso
from scraper.schemas import RawListing

logger = logging.getLogger(__name__)


def _parse_telegram_page(
    html: str,
    channel: str,
    source_name: str,
) -> tuple[list[RawListing], Optional[int]]:
    """Parse one t.me/s/ HTML page into RawListing records and oldest post ID."""
    soup = BeautifulSoup(html, "html.parser")
    wraps = soup.select(".tgme_widget_message_wrap")
    listings: list[RawListing] = []
    page_ids: list[int] = []
    scraped_at = utc_now_iso()

    for wrap in wraps:
        msg_el = wrap.select_one(".tgme_widget_message")
        if not msg_el:
            continue
        data_post = msg_el.get("data-post", "")
        if "/" not in data_post:
            continue
        post_id_str = data_post.rsplit("/", 1)[-1]
        if not post_id_str.isdigit():
            continue
        post_id = int(post_id_str)
        page_ids.append(post_id)

        # Skip service notifications (pinned post, photo updated, etc.)
        if "service_message" in (msg_el.get("class") or []):
            continue

        text_el = wrap.select_one(".tgme_widget_message_text")
        if not text_el:
            continue
        raw_text = text_el.get_text("\n", strip=True)
        if not raw_text:
            continue

        time_el = wrap.select_one("time[datetime]")
        posted_date = time_el.get("datetime") if time_el else None
        date_precision = "exact" if posted_date else "unknown"

        listings.append(
            RawListing(
                listing_id=f"{source_name}_{post_id}",
                source_name=source_name,
                source_type="telegram",
                source_url=f"https://t.me/{channel}/{post_id}",
                source_post_id=str(post_id),
                raw_text=raw_text,
                posted_date=posted_date,
                date_precision=date_precision,
                scraped_at=scraped_at,
                location_hint="Addis Ababa",
            )
        )

    oldest_id = min(page_ids) if page_ids else None
    return listings, oldest_id


def collect_telegram_channel(
    client: PoliteHttpClient,
    channel: str,
    out_path: Path,
    limit: int = 300,
    max_pages: int = 80,
    query: Optional[str] = None,
    source_name: Optional[str] = None,
) -> int:
    """Collect public messages from a Telegram channel into a raw JSONL file.

    Returns the number of NEW records written to out_path.
    """
    src_name = source_name or f"tg_{channel.lower()}"
    seen_ids = load_seen_ids(out_path)
    new_written = 0
    before_id: Optional[int] = None
    seen_before_ids: set[int] = set()

    logger.info(
        "Starting Telegram collector: @%s (query=%s, limit=%d, existing=%d)",
        channel,
        query,
        limit,
        len(seen_ids),
    )

    for page_num in range(1, max_pages + 1):
        if new_written >= limit:
            break
        params: dict[str, str] = {}
        if query:
            params["q"] = query
        if before_id is not None:
            if before_id in seen_before_ids:
                logger.info("@%s pagination loop detected at before=%s; stopping.", channel, before_id)
                break
            seen_before_ids.add(before_id)
            params["before"] = str(before_id)

        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        url = f"https://t.me/s/{channel}{qs}"
        html = client.get_text(url)
        if not html:
            logger.warning("@%s page %d returned empty/error; stopping.", channel, page_num)
            break

        batch, oldest_id = _parse_telegram_page(html, channel, src_name)
        fresh = [r for r in batch if r.listing_id not in seen_ids]
        remaining = limit - new_written
        if len(fresh) > remaining:
            fresh = fresh[:remaining]

        if fresh:
            wrote = append_jsonl(out_path, fresh)
            new_written += wrote
            seen_ids.update(r.listing_id for r in fresh)

        logger.info(
            "@%s page %d (before=%s): parsed=%d new=%d total_new=%d/%d",
            channel,
            page_num,
            before_id,
            len(batch),
            len(fresh),
            new_written,
            limit,
        )

        if oldest_id is None or (before_id is not None and oldest_id >= before_id):
            logger.info("@%s reached earliest visible post; stopping.", channel)
            break
        before_id = oldest_id

    return new_written


"""Reusable HTTP collector utilities with polite throttling, retries, and JSONL checkpointing."""

from __future__ import annotations

import json
import logging
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

import httpx

from scraper.schemas import RawListing

logger = logging.getLogger(__name__)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class PoliteHttpClient:
    """Synchronous HTTP client enforcing polite delays and exponential backoff."""

    def __init__(
        self,
        user_agent: str,
        min_delay: float = 1.0,
        max_delay: float = 2.0,
        timeout: float = 20.0,
        max_retries: int = 4,
    ) -> None:
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.max_retries = max_retries
        self._last_request_ts = 0.0
        self._client = httpx.Client(
            headers={
                "User-Agent": user_agent,
                "Accept-Language": "en-US,en;q=0.9,am;q=0.8",
            },
            timeout=timeout,
            follow_redirects=True,
        )

    def _sleep_politely(self) -> None:
        if self._last_request_ts <= 0:
            return
        target = random.uniform(self.min_delay, self.max_delay)
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < target:
            time.sleep(target - elapsed)

    def get_text(self, url: str) -> Optional[str]:
        """Fetch URL text with polite delays and retry/backoff on transient errors."""
        for attempt in range(1, self.max_retries + 1):
            self._sleep_politely()
            try:
                resp = self._client.get(url)
                self._last_request_ts = time.monotonic()
                if resp.status_code == 200:
                    return resp.text
                if resp.status_code in (429, 500, 502, 503, 504):
                    retry_after = resp.headers.get("Retry-After")
                    if retry_after and retry_after.isdigit():
                        wait = min(int(retry_after), 60)
                    else:
                        wait = min(2 ** attempt + random.uniform(0.3, 1.2), 30)
                    logger.warning(
                        "HTTP %s for %s (attempt %d/%d); backing off %.1fs",
                        resp.status_code,
                        url,
                        attempt,
                        self.max_retries,
                        wait,
                    )
                    time.sleep(wait)
                    continue
                if resp.status_code in (403, 404, 410):
                    logger.warning("HTTP %s (non-retryable) for %s", resp.status_code, url)
                    return None
                logger.warning("Unexpected HTTP %s for %s", resp.status_code, url)
                return None
            except httpx.HTTPError as exc:
                self._last_request_ts = time.monotonic()
                wait = min(2 ** attempt + random.uniform(0.3, 1.0), 25)
                logger.warning(
                    "Request error for %s (attempt %d/%d): %s; retrying in %.1fs",
                    url,
                    attempt,
                    self.max_retries,
                    exc,
                    wait,
                )
                time.sleep(wait)
        logger.error("Exhausted retries for %s", url)
        return None

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteHttpClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def append_jsonl(path: Path, records: Iterable[RawListing]) -> int:
    """Append RawListing records as UTF-8 JSON Lines and return count written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("a", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec.to_dict(), ensure_ascii=False) + "\n")
            count += 1
    return count


def load_seen_ids(path: Path) -> set[str]:
    """Load listing_id values already saved in a raw JSONL checkpoint file."""
    if not path.exists():
        return set()
    seen: set[str] = set()
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if "listing_id" in obj:
                    seen.add(obj["listing_id"])
            except json.JSONDecodeError:
                continue
    return seen


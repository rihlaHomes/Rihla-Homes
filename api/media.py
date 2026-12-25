"""Best-effort real property photo resolver for public RentScope listings.

Only extracts publicly exposed preview images (og:image on Jiji/RealEthio and
.tgme_widget_message_photo_wrap on public Telegram post embeds).
Never uses stock photos or invents image URLs.
"""

from __future__ import annotations

import re
from typing import Optional

import httpx

_OG_IMAGE_RE = re.compile(
    r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_OG_IMAGE_ALT_RE = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
    re.IGNORECASE,
)
_TG_PHOTO_RE = re.compile(
    r"tgme_widget_message_photo_wrap[^>]+style=[\"'][^\"']*url\([\"']?([^\"')]+)",
    re.IGNORECASE,
)

_IMAGE_CACHE: dict[str, Optional[str]] = {}
_MAX_CACHE_SIZE = 500


def _is_valid_image_url(url: str | None) -> bool:
    if not url:
        return False
    lower = url.strip().lower()
    return lower.startswith("https://") or lower.startswith("http://")


def fetch_listing_image_url(
    listing_url: str | None,
    *,
    timeout: float = 5.0,
) -> Optional[str]:
    """Return the real public photo URL for a listing, or None if unavailable."""
    if not listing_url or not _is_valid_image_url(listing_url):
        return None

    clean_url = listing_url.strip()
    if clean_url in _IMAGE_CACHE:
        return _IMAGE_CACHE[clean_url]

    target_url = clean_url
    is_telegram = "t.me/" in clean_url.lower()
    if is_telegram and "embed=1" not in clean_url:
        target_url = f"{clean_url}?embed=1" if "?" not in clean_url else f"{clean_url}&embed=1"

    image_url: Optional[str] = None
    try:
        resp = httpx.get(
            target_url,
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; RentScopeBot/1.0)"},
        )
        if resp.status_code == 200:
            html_text = resp.text
            if is_telegram:
                match = _TG_PHOTO_RE.search(html_text)
                if match:
                    candidate = match.group(1).strip()
                    if _is_valid_image_url(candidate):
                        image_url = candidate
            else:
                match = _OG_IMAGE_RE.search(html_text) or _OG_IMAGE_ALT_RE.search(html_text)
                if match:
                    candidate = match.group(1).strip()
                    if _is_valid_image_url(candidate):
                        image_url = candidate
    except Exception:
        image_url = None

    if len(_IMAGE_CACHE) >= _MAX_CACHE_SIZE:
        _IMAGE_CACHE.clear()
    _IMAGE_CACHE[clean_url] = image_url
    return image_url

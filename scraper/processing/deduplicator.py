"""Multi-stage deduplication & repost detector for residential rental listings.

Stages:
1. Exact URL / source_post_id match.
2. Exact SHA-256 hash of normalized text AFTER PII scrubbing (catches identical
   listings reposted by different brokers with only the phone number swapped).
3. Bucketed fuzzy near-duplicate detection using rapidfuzz token_set_ratio +
   token Jaccard similarity (catches slightly edited/reordered reposts while
   guarding against merging distinct short generic ads).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from rapidfuzz import fuzz

from scraper.processing.cleaner import normalize_raw_preserving_text

# Remove placeholder tokens before hashing/comparing so broker swaps match identically
_PLACEHOLDER_RE = re.compile(r"\[[A-Z_]+_REMOVED\]", re.IGNORECASE)
# Strip common broker/channel sign-off lines that vary across reposts
_BOILERPLATE_RE = re.compile(
    r"(?:live\s+ethio|where\s+you.?ll\s+find\s+your\s+dream\s+place|"
    r"link\s+to\s+view\s+more.*|join\s+our\s+channel.*|contact\s+us.*|"
    r"for\s+more\s+info.*|for\s+viewing.*|call\s+now.*|dm\s+us.*|"
    r"commission\s+applicable.*|livingethio\.com|real\.et|betdelala\.com|"
    r"realethio\.com|homeaddis\.com|kiray\.et|jiji\.com\.et|"
    r"ለበለጠ\s+መረጃ.*|ቻናላችንን\s+ይቀላቀሉ.*)",
    re.IGNORECASE,
)
# Keep letters (including Ethiopic!), numbers, and spaces
_NON_WORD_RE = re.compile(r"[^\w\u1200-\u137f\s]+", re.UNICODE)
_MULTI_WS_RE = re.compile(r"\s+")

_STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "from", "are", "was", "has",
    "have", "you", "your", "our", "all", "very", "new", "more", "info", "call",
    "contact", "phone", "price", "rent", "for", "sale", "in", "at", "on", "of",
    "to", "is", "it", "a", "an", "or", "by", "be", "can", "per", "month", "monthly",
    "etb", "birr", "ብር", "በወር", "ኪራይ", "የሚከራይ", "ቤት", "አዲስ", "አበባ", "addis", "ababa",
    "ethiopia", "area", "type", "location", "description", "details", "size", "sqm",
    "bedroom", "bedrooms", "bathroom", "bathrooms", "br", "bdr", "modern", "luxury",
    "apartment", "house", "villa", "condominium", "condo", "furnished", "unfurnished",
    "available", "negotiable", "now", "today", "serious", "only", "link", "view",
}


@dataclass
class DedupCandidate:
    listing_id: str
    source_name: str
    source_url: str
    source_post_id: str
    posted_date: Optional[str]
    redacted_text: str
    price_etb: Optional[int]


@dataclass
class DedupDecision:
    keep: bool
    dedup_group_id: str
    dedup_method: str  # "unique" | "exact_url" | "exact_text_hash" | "fuzzy_repost"
    matched_listing_id: Optional[str] = None
    similarity_score: Optional[float] = None


@dataclass
class DedupResult:
    kept_ids: list[str]
    decisions: dict[str, DedupDecision]
    group_sizes: dict[str, int]
    stats: dict[str, int]


def canonical_url(url: str) -> str:
    """Normalize URL for exact duplicate detection (strip trailing slash, fragment, query noise)."""
    if not url:
        return ""
    u = url.strip().lower()
    u = u.split("#", 1)[0]
    u = re.sub(r"^https?://(?:www\.)?", "", u)
    # Strip common tracking params while keeping meaningful Telegram ?before= / listing IDs
    if "?" in u:
        base, qs = u.split("?", 1)
        kept = [p for p in qs.split("&") if not p.startswith(("utm_", "fbclid=", "gclid=", "ref="))]
        u = f"{base}?{'&'.join(kept)}" if kept else base
    return u.rstrip("/")


def fingerprint_text(redacted_text: str) -> str:
    """Normalize PII-scrubbed text for repost comparison (preserves Amharic)."""
    if not redacted_text:
        return ""
    s = normalize_raw_preserving_text(redacted_text)
    s = unicodedata.normalize("NFC", s).lower()
    s = _PLACEHOLDER_RE.sub(" ", s)
    s = _BOILERPLATE_RE.sub(" ", s)
    # Drop URLs and hashtags' '#' symbol
    s = re.sub(r"https?://\S+", " ", s)
    s = _NON_WORD_RE.sub(" ", s)
    s = _MULTI_WS_RE.sub(" ", s).strip()
    return s


def text_hash(fp: str) -> str:
    return hashlib.sha256(fp.encode("utf-8")).hexdigest()[:16]


def _content_tokens(fp: str) -> set[str]:
    return {tok for tok in fp.split() if len(tok) >= 2 and tok not in _STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _sort_key_for_representative(c: DedupCandidate) -> tuple[int, str, int]:
    """Prefer earliest posted_date; break ties by longest/richest description."""
    has_date = 0 if c.posted_date else 1
    date_str = c.posted_date or "9999-99-99"
    return (has_date, date_str, -len(c.redacted_text))


def _bucket_keys(c: DedupCandidate, tokens: set[str]) -> set[str]:
    """Build lightweight candidate buckets to avoid O(N^2) pairwise fuzzy comparisons."""
    keys: set[str] = set()
    # Bucket by rounded price (if normalized) + top 2 numeric/distinctive tokens
    nums = sorted(t for t in tokens if any(ch.isdigit() for ch in t) and len(t) >= 2)
    if c.price_etb is not None:
        # 5,000 ETB bucket
        p_bucket = int(round(c.price_etb / 5000.0)) * 5000
        keys.add(f"p:{p_bucket}")
        if nums:
            keys.add(f"p:{p_bucket}:n:{nums[0]}")
    # Rare/longest tokens (prefix fallback for Amharic & neighborhood names)
    longest = sorted(tokens, key=lambda t: (-len(t), t))[:4]
    for tok in longest[:3]:
        keys.add(f"t:{tok[:10]}")
    if not keys:
        keys.add("fallback")
    return keys


def deduplicate(
    candidates: list[DedupCandidate],
    fuzzy_threshold: float = 92.0,
    jaccard_threshold: float = 0.80,
    min_fuzzy_chars: int = 80,
) -> DedupResult:
    """Run 3-stage deduplication across all candidates."""
    ordered = sorted(candidates, key=_sort_key_for_representative)

    seen_urls: dict[str, str] = {}
    seen_hashes: dict[str, str] = {}
    buckets: dict[str, list[str]] = defaultdict(list)
    kept_info: dict[str, tuple[DedupCandidate, str, set[str]]] = {}
    group_of: dict[str, str] = {}
    group_members: dict[str, list[str]] = defaultdict(list)
    decisions: dict[str, DedupDecision] = {}

    stats = {
        "input_total": len(candidates),
        "kept_unique": 0,
        "dropped_exact_url": 0,
        "dropped_exact_text_hash": 0,
        "dropped_fuzzy_repost": 0,
    }

    for c in ordered:
        c_url = canonical_url(c.source_url)
        fp = fingerprint_text(c.redacted_text)
        fp_hash = text_hash(fp) if fp else ""
        tokens = _content_tokens(fp)

        # Stage 1: Exact canonical URL
        if c_url and c_url in seen_urls:
            rep_id = seen_urls[c_url]
            gid = group_of[rep_id]
            group_members[gid].append(c.listing_id)
            decisions[c.listing_id] = DedupDecision(
                keep=False,
                dedup_group_id=gid,
                dedup_method="exact_url",
                matched_listing_id=rep_id,
                similarity_score=100.0,
            )
            stats["dropped_exact_url"] += 1
            continue

        # Stage 2: Exact post-PII normalized text hash (catches broker phone-swap reposts)
        if fp_hash and len(fp) >= 30 and fp_hash in seen_hashes:
            rep_id = seen_hashes[fp_hash]
            gid = group_of[rep_id]
            group_members[gid].append(c.listing_id)
            decisions[c.listing_id] = DedupDecision(
                keep=False,
                dedup_group_id=gid,
                dedup_method="exact_text_hash",
                matched_listing_id=rep_id,
                similarity_score=100.0,
            )
            stats["dropped_exact_text_hash"] += 1
            continue

        # Stage 3: Bucketed near-duplicate / fuzzy repost match
        matched_rep: Optional[str] = None
        best_score = 0.0
        if len(fp) >= min_fuzzy_chars and len(tokens) >= 6:
            b_keys = _bucket_keys(c, tokens)
            cand_ids: set[str] = set()
            for bk in b_keys:
                cand_ids.update(buckets.get(bk, ()))

            for rep_id in cand_ids:
                rep_c, rep_fp, rep_tokens = kept_info[rep_id]
                if len(rep_fp) < min_fuzzy_chars:
                    continue
                # Guardrail: if both have explicit ETB prices and differ by >15%,
                # likely different units in the same building rather than a repost.
                if (
                    c.price_etb is not None
                    and rep_c.price_etb is not None
                    and rep_c.price_etb > 0
                ):
                    diff_ratio = abs(c.price_etb - rep_c.price_etb) / max(c.price_etb, rep_c.price_etb)
                    if diff_ratio > 0.15:
                        continue
                # Quick Jaccard gate before fuzzy ratio
                jac = _jaccard(tokens, rep_tokens)
                if jac < jaccard_threshold - 0.15:
                    continue
                # Compare normalized full fingerprint strings
                score = fuzz.token_set_ratio(fp, rep_fp)
                sort_score = fuzz.token_sort_ratio(fp, rep_fp)
                if (
                    (score >= fuzzy_threshold and jac >= jaccard_threshold)
                    or (sort_score >= 93.0 and jac >= 0.72)
                ):
                    if score > best_score:
                        best_score = score
                        matched_rep = rep_id

        if matched_rep is not None:
            gid = group_of[matched_rep]
            group_members[gid].append(c.listing_id)
            decisions[c.listing_id] = DedupDecision(
                keep=False,
                dedup_group_id=gid,
                dedup_method="fuzzy_repost",
                matched_listing_id=matched_rep,
                similarity_score=round(best_score, 2),
            )
            stats["dropped_fuzzy_repost"] += 1
            continue

        # Keep as a unique group representative
        gid = f"grp_{fp_hash[:10] if fp_hash else c.listing_id}"
        # Ensure uniqueness even if hash collided
        if gid in group_members:
            gid = f"{gid}_{len(group_members)}"
        group_of[c.listing_id] = gid
        group_members[gid].append(c.listing_id)
        if c_url:
            seen_urls[c_url] = c.listing_id
        if fp_hash and len(fp) >= 30:
            seen_hashes[fp_hash] = c.listing_id
        kept_info[c.listing_id] = (c, fp, tokens)
        if len(fp) >= min_fuzzy_chars and len(tokens) >= 6:
            for bk in _bucket_keys(c, tokens):
                buckets[bk].append(c.listing_id)

        decisions[c.listing_id] = DedupDecision(
            keep=True,
            dedup_group_id=gid,
            dedup_method="unique",
            matched_listing_id=None,
            similarity_score=None,
        )
        stats["kept_unique"] += 1

    kept_ids = [c.listing_id for c in ordered if decisions[c.listing_id].keep]
    group_sizes = {gid: len(members) for gid, members in group_members.items()}
    return DedupResult(kept_ids=kept_ids, decisions=decisions, group_sizes=group_sizes, stats=stats)

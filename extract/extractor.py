"""Main extraction pipeline for RentScope rental advertisements.

Pipeline steps:
1. Normalize whitespace and strip personal phone numbers / emails.
2. Check in-memory SHA-256 cache (when enabled) to avoid repeat LLM API calls.
3. Call configured LLM provider (Gemini / OpenAI / Groq / OpenRouter / custom)
   or offline heuristic baseline (`heuristic`).
4. Validate JSON with Pydantic (`ExtractedProperty`) and canonicalize values
   (EN/AM neighborhood names, furnishing, property type, currency/period checks).
5. Optionally fall back to heuristic extraction if configured and an LLM fails.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections import OrderedDict
from typing import Any, Callable, Coroutine, Optional

import httpx
from pydantic import ValidationError

from extract.config import ExtractionSettings, load_settings
from extract.heuristic import extract_with_heuristic
from extract.normalizer import detect_language, sanitize_extracted_property
from extract.privacy import normalize_whitespace, redact_personal_contacts
from extract.providers import call_gemini_json, call_openai_compatible_json
from extract.schema import (
    ExtractedProperty,
    ExtractionProviderError,
    ExtractionResult,
    RentPeriod,
)

LLMCaller = Callable[[str], Coroutine[Any, Any, dict[str, Any]]]

_VALID_RENT_PERIODS = {"monthly", "yearly", "semi_annual", "quarterly", "daily", "unknown"}


class ListingExtractor:
    """Reusable extractor with privacy redaction, caching, and strict validation."""

    def __init__(
        self,
        settings: Optional[ExtractionSettings] = None,
        *,
        llm_caller: Optional[LLMCaller] = None,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.settings = settings or load_settings()
        self._llm_caller = llm_caller
        self._client = client
        self._owns_client = client is None
        self._cache: OrderedDict[str, ExtractionResult] = OrderedDict()

    def _cache_key(self, sanitized_text: str) -> str:
        provider = self._effective_provider()
        model = self.settings.model or ""
        payload = f"{provider}:{model}:{sanitized_text}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def _effective_provider(self) -> str:
        if self._llm_caller is not None:
            return self.settings.resolved_provider() if self.settings.resolved_provider() != "heuristic" else "custom"
        return self.settings.resolved_provider()

    def _get_cached(self, key: str) -> Optional[ExtractionResult]:
        if not self.settings.enable_cache or self.settings.cache_max_size == 0:
            return None
        cached = self._cache.get(key)
        if cached is None:
            return None
        self._cache.move_to_end(key)
        return cached.model_copy(update={"cache_hit": True})

    def _set_cached(self, key: str, result: ExtractionResult) -> None:
        if not self.settings.enable_cache or self.settings.cache_max_size == 0:
            return
        self._cache[key] = result.model_copy(update={"cache_hit": False})
        self._cache.move_to_end(key)
        while len(self._cache) > self.settings.cache_max_size:
            self._cache.popitem(last=False)

    async def _call_llm(self, sanitized_text: str) -> dict[str, Any]:
        if self._llm_caller is not None:
            return await self._llm_caller(sanitized_text)

        provider = self.settings.resolved_provider()
        if self._client is not None:
            if provider == "gemini":
                return await call_gemini_json(self._client, self.settings, sanitized_text)
            return await call_openai_compatible_json(self._client, self.settings, sanitized_text)

        async with httpx.AsyncClient(timeout=httpx.Timeout(self.settings.timeout)) as client:
            if provider == "gemini":
                return await call_gemini_json(client, self.settings, sanitized_text)
            return await call_openai_compatible_json(client, self.settings, sanitized_text)

    def _build_result_from_llm_dict(
        self,
        raw: dict[str, Any],
        sanitized_text: str,
        *,
        redacted_contact_info: bool,
    ) -> ExtractionResult:
        try:
            prop = ExtractedProperty.model_validate(raw)
        except ValidationError as exc:
            raise ExtractionProviderError(
                f"LLM JSON failed schema validation: {exc.errors()[0].get('msg', 'invalid field')}"
            ) from exc

        raw_currency = raw.get("raw_currency")
        if not isinstance(raw_currency, str) or not raw_currency.strip():
            raw_currency = None
        else:
            raw_currency = raw_currency.strip().upper()

        raw_period = raw.get("rent_period")
        rent_period: RentPeriod = "unknown"
        if isinstance(raw_period, str) and raw_period.strip().lower() in _VALID_RENT_PERIODS:
            rent_period = raw_period.strip().lower()  # type: ignore[assignment]

        negotiable_val = raw.get("price_negotiable")
        price_negotiable = negotiable_val if isinstance(negotiable_val, bool) else None

        raw_warnings = raw.get("warnings")
        warnings: list[str] = []
        if isinstance(raw_warnings, list):
            warnings = [w.strip() for w in raw_warnings if isinstance(w, str) and w.strip()]

        cleaned_prop, final_warnings = sanitize_extracted_property(
            prop,
            raw_currency=raw_currency,
            rent_period=rent_period,
            warnings=warnings,
        )

        return ExtractionResult(
            property=cleaned_prop,
            language=detect_language(sanitized_text),
            provider=self._effective_provider(),
            model=self.settings.model or None,
            raw_currency=raw_currency,
            rent_period=rent_period,
            price_negotiable=price_negotiable,
            redacted_contact_info=redacted_contact_info,
            warnings=final_warnings,
            cache_hit=False,
        )

    async def extract_async(self, raw_text: str | None) -> ExtractionResult:
        """Extract structured property fields from one rental advertisement."""
        if not raw_text or not raw_text.strip():
            return ExtractionResult(
                property=ExtractedProperty(),
                language="unknown",
                provider=self._effective_provider(),
                model=self.settings.model or None,
                warnings=["Empty advertisement text provided."],
            )

        normalized = normalize_whitespace(raw_text)
        sanitized, redacted = redact_personal_contacts(normalized)

        cache_key = self._cache_key(sanitized)
        cached = self._get_cached(cache_key)
        if cached is not None:
            if redacted and not cached.redacted_contact_info:
                return cached.model_copy(update={"redacted_contact_info": True})
            return cached

        if self._llm_caller is None and self.settings.resolved_provider() == "heuristic":
            result = extract_with_heuristic(sanitized, redacted_contact_info=redacted)
            self._set_cached(cache_key, result)
            return result

        try:
            llm_dict = await self._call_llm(sanitized)
            result = self._build_result_from_llm_dict(
                llm_dict,
                sanitized,
                redacted_contact_info=redacted,
            )
        except ExtractionProviderError as exc:
            if not self.settings.fallback_on_error:
                raise
            result = extract_with_heuristic(
                sanitized,
                redacted_contact_info=redacted,
                extra_warnings=[f"LLM fallback triggered ({exc})"],
            )

        self._set_cached(cache_key, result)
        return result

    def extract(self, raw_text: str | None) -> ExtractionResult:
        """Synchronous wrapper around `extract_async` for scripts and sync callers."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.extract_async(raw_text))
        raise RuntimeError(
            "extract() cannot be called inside a running event loop. "
            "Use `await extract_listing_async(text)` instead."
        )

    async def extract_batch_async(
        self,
        texts: list[str],
        *,
        concurrency: int = 5,
    ) -> list[ExtractionResult]:
        """Extract multiple listings concurrently with bounded parallelism."""
        semaphore = asyncio.Semaphore(max(1, concurrency))

        async def _run(item: str) -> ExtractionResult:
            async with semaphore:
                return await self.extract_async(item)

        return await asyncio.gather(*(_run(text) for text in texts))

    def extract_batch(self, texts: list[str], *, concurrency: int = 5) -> list[ExtractionResult]:
        """Synchronous wrapper around `extract_batch_async`."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.extract_batch_async(texts, concurrency=concurrency))
        raise RuntimeError(
            "extract_batch() cannot be called inside a running event loop. "
            "Use `await extract_batch_async(texts)` instead."
        )


def extract_listing(
    text: str | None,
    *,
    settings: Optional[ExtractionSettings] = None,
) -> ExtractionResult:
    """Convenience sync function for extracting a single rental ad."""
    return ListingExtractor(settings=settings).extract(text)


async def extract_listing_async(
    text: str | None,
    *,
    settings: Optional[ExtractionSettings] = None,
) -> ExtractionResult:
    """Convenience async function for FastAPI backend routes."""
    return await ListingExtractor(settings=settings).extract_async(text)


def extract_batch(
    texts: list[str],
    *,
    settings: Optional[ExtractionSettings] = None,
    concurrency: int = 5,
) -> list[ExtractionResult]:
    """Convenience sync function for Member A's batch scraping pipeline."""
    return ListingExtractor(settings=settings).extract_batch(texts, concurrency=concurrency)


async def extract_batch_async(
    texts: list[str],
    *,
    settings: Optional[ExtractionSettings] = None,
    concurrency: int = 5,
) -> list[ExtractionResult]:
    """Convenience async function for batch extraction."""
    return await ListingExtractor(settings=settings).extract_batch_async(
        texts, concurrency=concurrency
    )


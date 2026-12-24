"""Lightweight HTTPX clients for Gemini and OpenAI-compatible LLM APIs."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from extract.config import ExtractionSettings
from extract.prompt import SYSTEM_PROMPT, build_user_prompt
from extract.schema import ExtractionProviderError

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_llm_json(raw_text: str) -> dict[str, Any]:
    """Parse JSON returned by an LLM, tolerating optional markdown code fences."""
    if not raw_text or not raw_text.strip():
        raise ExtractionProviderError("LLM returned an empty response.")

    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = _CODE_FENCE_RE.sub("", cleaned).strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        # Fallback: extract first {...} JSON object block if extra prose slipped in.
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ExtractionProviderError("LLM response did not contain valid JSON.")
        try:
            data = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ExtractionProviderError(f"Failed to parse LLM JSON: {exc.msg}") from exc

    if not isinstance(data, dict):
        raise ExtractionProviderError("LLM JSON response must be an object.")
    return data


async def call_gemini_json(
    client: httpx.AsyncClient,
    settings: ExtractionSettings,
    sanitized_text: str,
) -> dict[str, Any]:
    """Call Google Gemini generateContent endpoint requesting strict JSON output."""
    if not settings.api_key:
        raise ExtractionProviderError("GEMINI_API_KEY is missing.")

    url = f"{settings.base_url}/models/{settings.model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": build_user_prompt(sanitized_text)}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }

    try:
        response = await client.post(
            url,
            params={"key": settings.api_key},
            json=payload,
        )
    except httpx.TimeoutException as exc:
        raise ExtractionProviderError(f"Gemini request timed out after {settings.timeout}s.") from exc
    except httpx.RequestError as exc:
        raise ExtractionProviderError(f"Gemini network error: {exc.__class__.__name__}.") from exc

    if response.status_code >= 400:
        raise ExtractionProviderError(f"Gemini API returned HTTP {response.status_code}.")

    try:
        body = response.json()
        text = body["candidates"][0]["content"]["parts"][0]["text"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ExtractionProviderError("Unexpected Gemini API response structure.") from exc

    return parse_llm_json(text)


async def call_openai_compatible_json(
    client: httpx.AsyncClient,
    settings: ExtractionSettings,
    sanitized_text: str,
) -> dict[str, Any]:
    """Call OpenAI, Groq, OpenRouter, or custom OpenAI-compatible chat completions API."""
    if not settings.api_key:
        raise ExtractionProviderError(f"API key missing for provider '{settings.provider}'.")
    if not settings.base_url:
        raise ExtractionProviderError(f"Base URL missing for provider '{settings.provider}'.")
    if not settings.model:
        raise ExtractionProviderError(f"Model name missing for provider '{settings.provider}'.")

    url = f"{settings.base_url}/chat/completions"
    headers = {"Authorization": f"Bearer {settings.api_key}"}
    payload = {
        "model": settings.model,
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_prompt(sanitized_text)},
        ],
    }

    try:
        response = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise ExtractionProviderError(
            f"{settings.provider} request timed out after {settings.timeout}s."
        ) from exc
    except httpx.RequestError as exc:
        raise ExtractionProviderError(
            f"{settings.provider} network error: {exc.__class__.__name__}."
        ) from exc

    if response.status_code >= 400:
        raise ExtractionProviderError(
            f"{settings.provider} API returned HTTP {response.status_code}."
        )

    try:
        body = response.json()
        text = body["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ExtractionProviderError(
            f"Unexpected {settings.provider} API response structure."
        ) from exc

    return parse_llm_json(text)


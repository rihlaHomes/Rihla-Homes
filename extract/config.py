"""Environment-based configuration for the RentScope AI Extraction module."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal, Optional

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional fallback before install
    load_dotenv = None

ProviderName = Literal["auto", "gemini", "openai", "groq", "openrouter", "custom", "heuristic"]

_SUPPORTED_PROVIDERS = {"auto", "gemini", "openai", "groq", "openrouter", "custom", "heuristic"}
_TRUTHY = {"true", "1", "yes", "y", "on"}
_FALSY = {"false", "0", "no", "n", "off"}

DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"
DEFAULT_OPENROUTER_MODEL = "google/gemini-2.0-flash-001"
DEFAULT_TIMEOUT = 10.0
DEFAULT_CACHE_MAX_SIZE = 512


class ExtractionConfigError(ValueError):
    """Raised when extraction configuration is invalid."""


def _parse_bool(raw: Optional[str], *, default: bool, name: str) -> bool:
    if raw is None or not raw.strip():
        return default
    lowered = raw.strip().lower()
    if lowered in _TRUTHY:
        return True
    if lowered in _FALSY:
        return False
    raise ExtractionConfigError(f"Invalid boolean for {name}: {raw!r}. Expected true/false.")


def _parse_positive_float(raw: Optional[str], *, default: float, name: str) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ExtractionConfigError(f"Invalid float for {name}: {raw!r}.") from exc
    if value <= 0:
        raise ExtractionConfigError(f"{name} must be > 0, got {value}.")
    return value


def _parse_non_negative_int(raw: Optional[str], *, default: int, name: str) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ExtractionConfigError(f"Invalid integer for {name}: {raw!r}.") from exc
    if value < 0:
        raise ExtractionConfigError(f"{name} must be >= 0, got {value}.")
    return value


@dataclass(frozen=True)
class ExtractionSettings:
    """Validated runtime settings for listing extraction."""

    provider: ProviderName = "auto"
    api_key: str = ""
    model: str = ""
    base_url: str = ""
    timeout: float = DEFAULT_TIMEOUT
    enable_cache: bool = True
    cache_max_size: int = DEFAULT_CACHE_MAX_SIZE
    fallback_on_error: bool = False

    def resolved_provider(self) -> Literal["gemini", "openai", "groq", "openrouter", "custom", "heuristic"]:
        """Return the concrete provider name that will be used."""
        if self.provider == "auto":
            return "heuristic"
        return self.provider


def load_settings(*, load_env_file: bool = True) -> ExtractionSettings:
    """Load extraction settings from environment variables and optional .env file."""
    if load_env_file and load_dotenv is not None:
        load_dotenv(override=False)

    raw_provider = os.getenv("LLM_PROVIDER", "auto").strip().lower()
    if raw_provider not in _SUPPORTED_PROVIDERS:
        raise ExtractionConfigError(
            f"Unsupported LLM_PROVIDER={raw_provider!r}. "
            f"Expected one of: {', '.join(sorted(_SUPPORTED_PROVIDERS))}."
        )

    timeout = _parse_positive_float(
        os.getenv("EXTRACTION_TIMEOUT"),
        default=DEFAULT_TIMEOUT,
        name="EXTRACTION_TIMEOUT",
    )
    enable_cache = _parse_bool(
        os.getenv("EXTRACTION_ENABLE_CACHE"),
        default=True,
        name="EXTRACTION_ENABLE_CACHE",
    )
    cache_max_size = _parse_non_negative_int(
        os.getenv("EXTRACTION_CACHE_MAX_SIZE"),
        default=DEFAULT_CACHE_MAX_SIZE,
        name="EXTRACTION_CACHE_MAX_SIZE",
    )
    fallback_on_error = _parse_bool(
        os.getenv("EXTRACTION_FALLBACK_ON_ERROR"),
        default=False,
        name="EXTRACTION_FALLBACK_ON_ERROR",
    )

    gemini_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    custom_key = os.getenv("LLM_API_KEY", "").strip()
    custom_base_url = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    custom_model = os.getenv("LLM_MODEL", "").strip()

    provider: ProviderName = raw_provider  # type: ignore[assignment]
    if provider == "auto":
        if gemini_key:
            provider = "gemini"
        elif openai_key:
            provider = "openai"
        elif groq_key:
            provider = "groq"
        elif openrouter_key:
            provider = "openrouter"
        elif custom_key and custom_base_url:
            provider = "custom"
        else:
            provider = "heuristic"

    if provider == "gemini":
        api_key = gemini_key
        model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        base_url = "https://generativelanguage.googleapis.com/v1beta"
    elif provider == "openai":
        api_key = openai_key
        model = os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip() or DEFAULT_OPENAI_MODEL
        base_url = "https://api.openai.com/v1"
    elif provider == "groq":
        api_key = groq_key
        model = os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip() or DEFAULT_GROQ_MODEL
        base_url = "https://api.groq.com/openai/v1"
    elif provider == "openrouter":
        api_key = openrouter_key
        model = (
            os.getenv("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL).strip()
            or DEFAULT_OPENROUTER_MODEL
        )
        base_url = "https://openrouter.ai/api/v1"
    elif provider == "custom":
        api_key = custom_key
        model = custom_model
        base_url = custom_base_url
    else:
        api_key = ""
        model = "heuristic-v1"
        base_url = ""

    return ExtractionSettings(
        provider=provider,
        api_key=api_key,
        model=model,
        base_url=base_url,
        timeout=timeout,
        enable_cache=enable_cache,
        cache_max_size=cache_max_size,
        fallback_on_error=fallback_on_error,
    )


"""Environment-based configuration for the RentScope Telegram bot."""

from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional fallback before install
    load_dotenv = None


_TRUTHY = {"true", "1", "yes", "y", "on"}
_FALSY = {"false", "0", "no", "n", "off"}

DEFAULT_BACKEND_BASE_URL = "http://localhost:8000"
DEFAULT_ANALYZE_ENDPOINT = "/api/v1/analyze"
DEFAULT_USE_MOCK_API = True
DEFAULT_REQUEST_TIMEOUT = 15.0

_PLACEHOLDER_TOKENS = {
    "",
    "your_telegram_bot_token_here",
    "your-telegram-bot-token-here",
    "changeme",
    "replace_me",
}


class ConfigurationError(ValueError):
    """Raised when required environment configuration is missing or invalid."""


def _parse_bool(raw: str | None, *, default: bool, name: str) -> bool:
    if raw is None or raw.strip() == "":
        return default
    normalized = raw.strip().lower()
    if normalized in _TRUTHY:
        return True
    if normalized in _FALSY:
        return False
    raise ConfigurationError(
        f"Invalid boolean value for {name}: {raw!r}. Expected true/false."
    )


def _parse_positive_float(raw: str | None, *, default: float, name: str) -> float:
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ConfigurationError(
            f"Invalid number for {name}: {raw!r}. Expected a positive number of seconds."
        ) from exc
    if value <= 0:
        raise ConfigurationError(f"{name} must be greater than 0, got {value}.")
    return value


@dataclass(frozen=True)
class Settings:
    """Validated runtime settings for the Telegram bot."""

    telegram_bot_token: str
    backend_base_url: str = DEFAULT_BACKEND_BASE_URL
    use_mock_api: bool = DEFAULT_USE_MOCK_API
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT
    analyze_endpoint: str = DEFAULT_ANALYZE_ENDPOINT
    webapp_url: str = ""

    def validate_for_polling(self) -> None:
        """Ensure the Telegram bot token is present and not a placeholder."""
        token = (self.telegram_bot_token or "").strip()
        if token.lower() in _PLACEHOLDER_TOKENS:
            raise ConfigurationError(
                "TELEGRAM_BOT_TOKEN is missing or still set to a placeholder value. "
                "Create a .env file from .env.example and add your BotFather token."
            )

    @classmethod
    def from_env(cls, *, load_env_file: bool = True) -> Settings:
        """Load and validate configuration from environment variables."""
        if load_env_file and load_dotenv is not None:
            load_dotenv(override=False)

        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        backend_url = os.getenv("BACKEND_BASE_URL", DEFAULT_BACKEND_BASE_URL).strip()
        if not backend_url:
            backend_url = DEFAULT_BACKEND_BASE_URL
        backend_url = backend_url.rstrip("/")

        use_mock_api = _parse_bool(
            os.getenv("USE_MOCK_API"),
            default=DEFAULT_USE_MOCK_API,
            name="USE_MOCK_API",
        )
        request_timeout = _parse_positive_float(
            os.getenv("REQUEST_TIMEOUT"),
            default=DEFAULT_REQUEST_TIMEOUT,
            name="REQUEST_TIMEOUT",
        )
        analyze_endpoint = os.getenv(
            "ANALYZE_ENDPOINT", DEFAULT_ANALYZE_ENDPOINT
        ).strip()
        if not analyze_endpoint:
            analyze_endpoint = DEFAULT_ANALYZE_ENDPOINT
        if not analyze_endpoint.startswith("/"):
            analyze_endpoint = f"/{analyze_endpoint}"

        if not use_mock_api and not (
            backend_url.startswith("http://") or backend_url.startswith("https://")
        ):
            raise ConfigurationError(
                "BACKEND_BASE_URL must start with http:// or https:// when "
                "USE_MOCK_API=false."
            )

        webapp_url = os.getenv("WEBAPP_URL", "").strip()
        if webapp_url and not webapp_url.startswith("https://"):
            raise ConfigurationError(
                "WEBAPP_URL must start with https:// (required by Telegram Mini Apps)."
            )

        return cls(
            telegram_bot_token=token,
            backend_base_url=backend_url,
            use_mock_api=use_mock_api,
            request_timeout=request_timeout,
            analyze_endpoint=analyze_endpoint,
            webapp_url=webapp_url,
        )

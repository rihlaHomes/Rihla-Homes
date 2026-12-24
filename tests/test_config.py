"""Tests for environment configuration loading and validation."""

import pytest

from app.config import ConfigurationError, Settings


def test_defaults_when_env_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "TELEGRAM_BOT_TOKEN",
        "BACKEND_BASE_URL",
        "USE_MOCK_API",
        "REQUEST_TIMEOUT",
        "ANALYZE_ENDPOINT",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = Settings.from_env(load_env_file=False)
    assert settings.use_mock_api is True
    assert settings.backend_base_url == "http://localhost:8000"
    assert settings.request_timeout == 15.0
    assert settings.analyze_endpoint == "/api/v1/analyze"


def test_real_mode_parses_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:real-looking-test-token")
    monkeypatch.setenv("USE_MOCK_API", "false")
    monkeypatch.setenv("BACKEND_BASE_URL", "https://api.rentscope.example/")
    monkeypatch.setenv("REQUEST_TIMEOUT", "22.5")
    monkeypatch.setenv("ANALYZE_ENDPOINT", "v2/analyze")

    settings = Settings.from_env(load_env_file=False)
    assert settings.use_mock_api is False
    assert settings.backend_base_url == "https://api.rentscope.example"
    assert settings.request_timeout == 22.5
    assert settings.analyze_endpoint == "/v2/analyze"


def test_invalid_boolean_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USE_MOCK_API", "maybe")
    with pytest.raises(ConfigurationError, match="USE_MOCK_API"):
        Settings.from_env(load_env_file=False)


def test_invalid_timeout_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REQUEST_TIMEOUT", "-5")
    with pytest.raises(ConfigurationError, match="REQUEST_TIMEOUT"):
        Settings.from_env(load_env_file=False)


def test_real_mode_requires_http_scheme(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USE_MOCK_API", "false")
    monkeypatch.setenv("BACKEND_BASE_URL", "localhost:8000")
    with pytest.raises(ConfigurationError, match="BACKEND_BASE_URL"):
        Settings.from_env(load_env_file=False)


@pytest.mark.parametrize("token", ["", "   ", "your_telegram_bot_token_here", "CHANGEME"])
def test_validate_for_polling_rejects_placeholder_token(token: str) -> None:
    settings = Settings(telegram_bot_token=token)
    with pytest.raises(ConfigurationError, match="TELEGRAM_BOT_TOKEN"):
        settings.validate_for_polling()


def test_webapp_url_requires_https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEBAPP_URL", "http://insecure.example")
    with pytest.raises(ConfigurationError, match="WEBAPP_URL"):
        Settings.from_env(load_env_file=False)

    monkeypatch.setenv("WEBAPP_URL", "https://rentscope.example")
    settings = Settings.from_env(load_env_file=False)
    assert settings.webapp_url == "https://rentscope.example"

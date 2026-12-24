"""Smoke test for bot Application construction."""

from telegram.ext import CommandHandler, MessageHandler

from app.bot import build_application
from app.config import Settings
from app.services import MockRentAnalysisService


def test_build_application_registers_expected_handlers() -> None:
    settings = Settings(
        telegram_bot_token="123456789:test-token-not-real",
        use_mock_api=True,
    )
    app = build_application(settings, analysis_service=MockRentAnalysisService())

    assert app.bot_data["settings"] is settings
    assert isinstance(app.bot_data["analysis_service"], MockRentAnalysisService)

    handlers = app.handlers[0]
    command_names = {
        cmd
        for handler in handlers
        if isinstance(handler, CommandHandler)
        for cmd in handler.commands
    }
    assert {"start", "help", "about"}.issubset(command_names)
    assert any(isinstance(handler, MessageHandler) for handler in handlers)
    assert len(app.error_handlers) >= 1

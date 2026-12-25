"""RentScope Telegram bot entrypoint and application builder.

Run from the project root with:
    python -m app.bot
"""

from __future__ import annotations

import logging
import sys
from typing import Optional

from telegram import BotCommand
from telegram.error import InvalidToken, TelegramError
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from app.config import ConfigurationError, Settings
from app.handlers import (
    about_command,
    error_handler,
    handle_advertisement,
    handle_callback_query,
    handle_non_text,
    handle_unknown_command,
    help_command,
    start_command,
)
from app.services import RentAnalysisService, create_analysis_service

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """Configure readable logs while preventing httpx from logging bot token URLs."""
    logging.basicConfig(
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        level=logging.INFO,
    )
    # Telegram Bot API URLs include the secret token in the path.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def build_application(
    settings: Settings,
    *,
    analysis_service: Optional[RentAnalysisService] = None,
) -> Application:
    """Build and configure the python-telegram-bot Application."""
    settings.validate_for_polling()
    service = analysis_service or create_analysis_service(settings)

    async def _on_startup(application: Application) -> None:
        try:
            await application.bot.set_my_commands(
                [
                    BotCommand("start", "Open RentScope menu & welcome"),
                    BotCommand("help", "How to search homes & check prices"),
                    BotCommand("about", "About RentScope"),
                ]
            )
        except TelegramError as exc:
            logger.warning("Could not register Telegram menu commands: %s", exc)

    async def _on_shutdown(application: Application) -> None:
        active_service: Optional[RentAnalysisService] = application.bot_data.get(
            "analysis_service"
        )
        if active_service is not None:
            await active_service.close()

    application = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .post_init(_on_startup)
        .post_shutdown(_on_shutdown)
        .build()
    )

    application.bot_data["settings"] = settings
    application.bot_data["analysis_service"] = service

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("about", about_command))
    application.add_handler(CallbackQueryHandler(handle_callback_query))
    application.add_handler(MessageHandler(filters.COMMAND, handle_unknown_command))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_advertisement)
    )
    application.add_handler(
        MessageHandler(~filters.TEXT & ~filters.COMMAND, handle_non_text)
    )
    application.add_error_handler(error_handler)

    return application


def main() -> int:
    """Start RentScope Telegram bot polling."""
    configure_logging()

    try:
        settings = Settings.from_env()
        application = build_application(settings)
    except ConfigurationError as exc:
        logger.error("Configuration error: %s", exc)
        print(f"\nConfiguration error: {exc}\n", file=sys.stderr)
        return 1

    if settings.use_mock_api:
        logger.warning(
            "RentScope bot starting in MOCK MODE (USE_MOCK_API=true). "
            "Responses are illustrative fixtures, not real market data."
        )
        print(
            "RentScope bot starting in MOCK MODE (illustrative test data only). "
            "Press Ctrl+C to stop."
        )
    else:
        logger.info(
            "RentScope bot starting in REAL API MODE (backend=%s%s, timeout=%ss).",
            settings.backend_base_url,
            settings.analyze_endpoint,
            settings.request_timeout,
        )
        print(
            f"RentScope bot starting in REAL API MODE "
            f"({settings.backend_base_url}{settings.analyze_endpoint}). "
            "Press Ctrl+C to stop."
        )

    try:
        application.run_polling(drop_pending_updates=True)
    except InvalidToken:
        logger.error("Telegram rejected TELEGRAM_BOT_TOKEN (Unauthorized).")
        print(
            "\nTelegram rejected TELEGRAM_BOT_TOKEN (Unauthorized).\n"
            "Please check your .env file for typos/extra characters, or get a "
            "fresh token from @BotFather (/token or /revoke).\n",
            file=sys.stderr,
        )
        return 1
    except TelegramError as exc:
        logger.error("Telegram API error during startup/polling: %s", exc)
        print(f"\nTelegram API error: {exc}\n", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        logger.info("RentScope bot stopped by user.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

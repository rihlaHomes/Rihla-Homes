"""Telegram command and message handlers for RentScope."""

from __future__ import annotations

import logging
from typing import Optional

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
    WebAppInfo,
)
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from app.config import Settings
from app.exceptions import (
    BackendTimeoutError,
    BackendUnavailableError,
    InvalidAdvertisementError,
    InvalidBackendResponseError,
)
from app.messages import (
    BACKEND_TIMEOUT_ERROR,
    BACKEND_UNAVAILABLE_ERROR,
    EMPTY_MESSAGE_ERROR,
    INVALID_RESPONSE_ERROR,
    NON_TEXT_MESSAGE_ERROR,
    PROCESSING_MESSAGE,
    UNEXPECTED_ERROR,
    build_about_message,
    build_analysis_message,
    build_help_message,
    build_invalid_ad_message,
    build_unknown_command_message,
    build_welcome_message,
)
from app.services import RentAnalysisService
from app.validation import validate_advertisement

logger = logging.getLogger(__name__)


def _is_mock_mode(context: ContextTypes.DEFAULT_TYPE) -> bool:
    settings: Optional[Settings] = context.bot_data.get("settings")
    if settings is not None:
        return settings.use_mock_api
    return False


async def _safe_reply_html(
    message: Message,
    text: str,
    *,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> Optional[Message]:
    try:
        return await message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
            reply_markup=reply_markup,
        )
    except TelegramError as exc:
        logger.error("Failed to send Telegram reply: %s", exc)
        return None


async def _deliver_result(
    original_message: Message,
    processing_message: Optional[Message],
    text: str,
) -> None:
    """Replace the processing message when possible, falling back to a new reply."""
    if processing_message is not None:
        try:
            await processing_message.edit_text(
                text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            return
        except TelegramError as exc:
            logger.warning("Could not edit processing message, sending new reply: %s", exc)

    await _safe_reply_html(original_message, text)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start by welcoming the user and explaining RentScope."""
    message = update.effective_message
    if message is None:
        return
    settings: Optional[Settings] = context.bot_data.get("settings")
    reply_markup: Optional[InlineKeyboardMarkup] = None
    if settings is not None and settings.webapp_url:
        reply_markup = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        text="Open RentScope App",
                        web_app=WebAppInfo(url=settings.webapp_url),
                    )
                ]
            ]
        )
    await _safe_reply_html(
        message,
        build_welcome_message(is_mock=_is_mock_mode(context)),
        reply_markup=reply_markup,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /help by explaining how to submit a rental advertisement."""
    message = update.effective_message
    if message is None:
        return
    await _safe_reply_html(
        message,
        build_help_message(is_mock=_is_mock_mode(context)),
    )


async def about_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /about by explaining RentScope's purpose."""
    message = update.effective_message
    if message is None:
        return
    await _safe_reply_html(message, build_about_message())


async def handle_unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle unrecognized slash commands gracefully."""
    message = update.effective_message
    if message is None:
        return
    await _safe_reply_html(message, build_unknown_command_message())


async def handle_non_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Politely ask users who send photos/stickers/files to send text instead."""
    message = update.effective_message
    if message is None:
        return
    await _safe_reply_html(message, NON_TEXT_MESSAGE_ERROR)


async def handle_advertisement(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Validate a rental advertisement, call the analysis service, and reply."""
    message = update.effective_message
    if message is None:
        return

    raw_text = message.text
    if raw_text is None or not raw_text.strip():
        await _safe_reply_html(message, EMPTY_MESSAGE_ERROR)
        return

    try:
        validated = validate_advertisement(raw_text)
    except InvalidAdvertisementError as exc:
        await _safe_reply_html(message, build_invalid_ad_message(str(exc)))
        return

    service: Optional[RentAnalysisService] = context.bot_data.get("analysis_service")
    if service is None:
        logger.error("analysis_service is missing from bot_data")
        await _safe_reply_html(message, UNEXPECTED_ERROR)
        return

    processing_message = await _safe_reply_html(message, PROCESSING_MESSAGE)

    try:
        result = await service.analyze_advertisement(validated.text)
    except InvalidAdvertisementError as exc:
        await _deliver_result(
            message, processing_message, build_invalid_ad_message(str(exc))
        )
        return
    except BackendTimeoutError as exc:
        logger.warning("Backend timeout while analyzing advertisement: %s", exc)
        await _deliver_result(message, processing_message, BACKEND_TIMEOUT_ERROR)
        return
    except BackendUnavailableError as exc:
        logger.warning("Backend unavailable while analyzing advertisement: %s", exc)
        await _deliver_result(message, processing_message, BACKEND_UNAVAILABLE_ERROR)
        return
    except InvalidBackendResponseError as exc:
        logger.error("Invalid backend response: %s", exc)
        await _deliver_result(message, processing_message, INVALID_RESPONSE_ERROR)
        return
    except Exception:
        logger.exception("Unexpected error during advertisement analysis")
        await _deliver_result(message, processing_message, UNEXPECTED_ERROR)
        return

    formatted = build_analysis_message(
        result,
        redacted_contact_info=validated.redacted_contact_info,
    )
    await _deliver_result(message, processing_message, formatted)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Global Telegram error handler so uncaught errors never crash polling."""
    logger.error("Unhandled Telegram update error: %s", context.error, exc_info=context.error)
    if isinstance(update, Update) and update.effective_message is not None:
        try:
            await update.effective_message.reply_text(
                UNEXPECTED_ERROR,
                parse_mode=ParseMode.HTML,
            )
        except TelegramError as exc:
            logger.error("Failed to send error notification to user: %s", exc)

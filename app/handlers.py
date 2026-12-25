"""Telegram command, callback, and message handlers for RentScope."""

from __future__ import annotations

import logging
import re
from typing import Any, Optional

from telegram import InlineKeyboardMarkup, Message, Update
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
from app.keyboards import (
    build_bedrooms_keyboard,
    build_search_pagination_keyboard,
    build_budget_keyboard,
    build_main_menu_keyboard,
    build_navigation_keyboard,
    build_neighborhood_keyboard,
    build_search_examples_keyboard,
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
    build_analyze_prompt_message,
    build_cancelled_message,
    build_find_bedrooms_prompt,
    build_find_budget_prompt,
    build_find_neighborhood_prompt,
    build_help_message,
    build_how_it_works_message,
    build_invalid_ad_message,
    build_no_matches_message,
    build_property_card_message,
    build_search_header_message,
    build_search_prompt_message,
    build_unknown_command_message,
    build_welcome_message,
)
from app.services import RentAnalysisService
from app.validation import validate_advertisement

logger = logging.getLogger(__name__)

_SEARCH_INTENT_RE = re.compile(
    r"(?:^|\b)(?:show\s+me|find\s+(?:me\s+)?|search|list\s+all|looking\s+for|"
    r"any\s+(?:apartments?|houses?|studios?|condos?|condominiums?|villas?|homes?|rooms?)|"
    r"under\s+[\d,]+|below\s+[\d,]+|less\s+than\s+[\d,]+|"
    r"ፈልግ|አሳየኝ|በታች)(?:\b|$)",
    re.IGNORECASE,
)

_QUICK_SEARCH_PRESETS: dict[str, dict[str, Any]] = {
    "bole_50k": {"neighborhood": "Bole", "max_rent": 50000},
    "bole_25k": {"neighborhood": "Bole", "max_rent": 25000, "property_type": "Apartment"},
    "kazanchis_2br": {"neighborhood": "Kazanchis", "bedrooms": 2},
    "cmc_apt": {"neighborhood": "CMC", "property_type": "Apartment"},
}


def _get_settings(context: ContextTypes.DEFAULT_TYPE) -> Optional[Settings]:
    return context.bot_data.get("settings")


def _is_mock_mode(context: ContextTypes.DEFAULT_TYPE) -> bool:
    settings = _get_settings(context)
    return settings.use_mock_api if settings is not None else False


def _get_webapp_url(context: ContextTypes.DEFAULT_TYPE) -> str:
    settings = _get_settings(context)
    return settings.webapp_url if settings is not None else ""


def _user_state(context: ContextTypes.DEFAULT_TYPE) -> dict[str, Any]:
    state = getattr(context, "user_data", None)
    if isinstance(state, dict):
        return state
    return {}


def is_search_intent(text: str) -> bool:
    """Detect natural-language home-search queries vs rental ads to analyze."""
    return bool(_SEARCH_INTENT_RE.search(text.strip()))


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


async def _safe_edit_or_reply(
    query_message: Optional[Message],
    text: str,
    *,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> None:
    if query_message is None:
        return
    try:
        await query_message.edit_text(
            text,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
            reply_markup=reply_markup,
        )
    except TelegramError as exc:
        logger.warning("Could not edit message on callback, sending new reply: %s", exc)
        await _safe_reply_html(query_message, text, reply_markup=reply_markup)


async def _deliver_result(
    original_message: Message,
    processing_message: Optional[Message],
    text: str,
    *,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
) -> None:
    """Replace the processing message when possible, falling back to a new reply."""
    if processing_message is not None:
        try:
            await processing_message.edit_text(
                text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
                reply_markup=reply_markup,
            )
            return
        except TelegramError as exc:
            logger.warning("Could not edit processing message, sending new reply: %s", exc)

    await _safe_reply_html(original_message, text, reply_markup=reply_markup)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start by welcoming the user with interactive RentScope buttons."""
    message = update.effective_message
    if message is None:
        return
    state = _user_state(context)
    state.pop("mode", None)
    state.pop("wizard", None)

    reply_markup = build_main_menu_keyboard(webapp_url=_get_webapp_url(context))
    await _safe_reply_html(
        message,
        build_welcome_message(is_mock=_is_mock_mode(context)),
        reply_markup=reply_markup,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /help by explaining how to search homes or analyze rental ads."""
    message = update.effective_message
    if message is None:
        return
    await _safe_reply_html(
        message,
        build_help_message(is_mock=_is_mock_mode(context)),
        reply_markup=build_navigation_keyboard(include_restart=False),
    )


async def about_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /about by explaining RentScope's purpose."""
    message = update.effective_message
    if message is None:
        return
    await _safe_reply_html(
        message,
        build_about_message(),
        reply_markup=build_navigation_keyboard(include_restart=False),
    )


async def handle_unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle unrecognized slash commands gracefully."""
    message = update.effective_message
    if message is None:
        return
    await _safe_reply_html(
        message,
        build_unknown_command_message(),
        reply_markup=build_navigation_keyboard(include_restart=False),
    )


async def handle_non_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Politely ask users who send photos/stickers/files to send text instead."""
    message = update.effective_message
    if message is None:
        return
    await _safe_reply_html(
        message,
        NON_TEXT_MESSAGE_ERROR,
        reply_markup=build_navigation_keyboard(include_restart=False),
    )


SEARCH_PAGE_SIZE = 5


async def _send_property_card(
    target_message: Message,
    service: RentAnalysisService,
    item: Any,
    *,
    index: int,
    total: int,
) -> None:
    """Send a property card with its real public photo when available."""
    card_html = build_property_card_message(item, index=index, total=total)
    image_url = item.image_url or await service.get_listing_photo(item.id)
    if image_url and hasattr(target_message, "reply_photo"):
        try:
            await target_message.reply_photo(
                photo=image_url,
                caption=card_html,
                parse_mode=ParseMode.HTML,
            )
            return
        except TelegramError as exc:
            logger.warning("Photo send failed for listing %s, falling back to text: %s", item.id, exc)
    await _safe_reply_html(target_message, card_html)


async def _run_search_summary(
    target_message: Message,
    context: ContextTypes.DEFAULT_TYPE,
    filters_dict: dict[str, Any],
    *,
    offset: int = 0,
    edit_in_place: bool = False,
) -> None:
    """Execute live search against the full dataset and send paginated property cards."""
    service: Optional[RentAnalysisService] = context.bot_data.get("analysis_service")
    if service is None:
        await _safe_reply_html(target_message, UNEXPECTED_ERROR)
        return

    loading_text = "🔍 <b>Searching all available RentScope listings...</b>"
    status_msg: Optional[Message] = None
    if edit_in_place:
        await _safe_edit_or_reply(target_message, loading_text)
        status_msg = target_message
    else:
        status_msg = await _safe_reply_html(target_message, loading_text)

    try:
        br_val = filters_dict.get("bedrooms")
        min_br = 3 if br_val == 3 and filters_dict.get("from_wizard") else filters_dict.get("min_bedrooms")
        exact_br = None if (br_val == 3 and filters_dict.get("from_wizard")) else br_val
        results = await service.search_listings(
            neighborhood=filters_dict.get("neighborhood"),
            property_type=filters_dict.get("property_type"),
            bedrooms=exact_br,
            min_bedrooms=min_br,
            max_rent=filters_dict.get("max_rent"),
            min_rent=filters_dict.get("min_rent"),
            query=filters_dict.get("raw_query"),
            offset=offset,
            limit=SEARCH_PAGE_SIZE,
        )
    except BackendTimeoutError:
        await _deliver_result(target_message, status_msg, BACKEND_TIMEOUT_ERROR, reply_markup=build_navigation_keyboard())
        return
    except BackendUnavailableError:
        await _deliver_result(target_message, status_msg, BACKEND_UNAVAILABLE_ERROR, reply_markup=build_navigation_keyboard())
        return
    except InvalidBackendResponseError:
        await _deliver_result(target_message, status_msg, INVALID_RESPONSE_ERROR, reply_markup=build_navigation_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error during listing search")
        await _deliver_result(target_message, status_msg, UNEXPECTED_ERROR, reply_markup=build_navigation_keyboard())
        return

    state = _user_state(context)
    if results.total == 0 or not results.results:
        state.pop("last_search", None)
        no_match_text = build_no_matches_message(results.applied_filters or filters_dict)
        await _deliver_result(
            target_message,
            status_msg,
            no_match_text,
            reply_markup=build_search_pagination_keyboard(
                total=0,
                shown_count=0,
                has_more=False,
                webapp_url=_get_webapp_url(context),
            ),
        )
        return

    header_text = build_search_header_message(results)
    await _deliver_result(target_message, status_msg, header_text)

    for idx, item in enumerate(results.results, start=results.offset + 1):
        await _send_property_card(
            target_message,
            service,
            item,
            index=idx,
            total=results.total,
        )

    shown_count = results.offset + len(results.results)
    if results.has_more:
        state["last_search"] = {
            "filters": dict(filters_dict),
            "next_offset": shown_count,
        }
        footer_text = f"📄 <i>Showing {shown_count:,} of {results.total:,} matching properties.</i>"
    else:
        state.pop("last_search", None)
        footer_text = f"✅ <b>All {results.total:,} matching properties have been displayed.</b>"

    await _safe_reply_html(
        target_message,
        footer_text,
        reply_markup=build_search_pagination_keyboard(
            total=results.total,
            shown_count=shown_count,
            has_more=results.has_more,
            webapp_url=_get_webapp_url(context),
        ),
    )


async def handle_callback_query(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle inline keyboard navigation for welcome menu & guided home finder."""
    query = update.callback_query
    if query is None:
        return
    await query.answer()

    data = query.data or ""
    state = _user_state(context)
    msg = query.message

    if data == "menu:home" or data == "nav:restart":
        state.pop("mode", None)
        state.pop("wizard", None)
        await _safe_edit_or_reply(
            msg,
            build_welcome_message(is_mock=_is_mock_mode(context)),
            reply_markup=build_main_menu_keyboard(webapp_url=_get_webapp_url(context)),
        )
        return

    if data == "nav:cancel":
        state.pop("mode", None)
        state.pop("wizard", None)
        await _safe_edit_or_reply(
            msg,
            build_cancelled_message(),
            reply_markup=build_navigation_keyboard(include_restart=False),
        )
        return

    if data == "menu:how":
        await _safe_edit_or_reply(
            msg,
            build_how_it_works_message(),
            reply_markup=build_navigation_keyboard(include_restart=False),
        )
        return

    if data == "menu:analyze":
        state["mode"] = "analyze"
        state.pop("wizard", None)
        await _safe_edit_or_reply(
            msg,
            build_analyze_prompt_message(),
            reply_markup=build_navigation_keyboard(include_restart=False),
        )
        return

    if data == "menu:search":
        state["mode"] = "search"
        state.pop("wizard", None)
        await _safe_edit_or_reply(
            msg,
            build_search_prompt_message(),
            reply_markup=build_search_examples_keyboard(),
        )
        return

    if data == "menu:find" or data == "find:step:neighborhood":
        state["mode"] = "wizard"
        wizard = state.setdefault("wizard", {})
        if data == "menu:find":
            wizard.clear()
        await _safe_edit_or_reply(
            msg,
            build_find_neighborhood_prompt(),
            reply_markup=build_neighborhood_keyboard(),
        )
        return

    if data.startswith("find:nb:"):
        nb = data.split("find:nb:", 1)[1]
        wizard = state.setdefault("wizard", {})
        wizard["neighborhood"] = None if nb == "ANY" else nb
        await _safe_edit_or_reply(
            msg,
            build_find_budget_prompt(wizard["neighborhood"]),
            reply_markup=build_budget_keyboard(),
        )
        return

    if data == "find:step:budget":
        wizard = state.setdefault("wizard", {})
        await _safe_edit_or_reply(
            msg,
            build_find_budget_prompt(wizard.get("neighborhood")),
            reply_markup=build_budget_keyboard(),
        )
        return

    if data.startswith("find:budget:"):
        raw_budget = data.split("find:budget:", 1)[1]
        wizard = state.setdefault("wizard", {})
        wizard["max_rent"] = None if raw_budget == "ANY" else int(raw_budget)
        await _safe_edit_or_reply(
            msg,
            build_find_bedrooms_prompt(wizard.get("neighborhood"), wizard["max_rent"]),
            reply_markup=build_bedrooms_keyboard(),
        )
        return

    if data.startswith("find:br:"):
        raw_br = data.split("find:br:", 1)[1]
        wizard = state.setdefault("wizard", {})
        wizard["bedrooms"] = None if raw_br == "ANY" else int(raw_br)
        state.pop("mode", None)
        if msg is not None:
            wizard_copy = {**wizard, "from_wizard": True}
            await _run_search_summary(msg, context, wizard_copy, offset=0, edit_in_place=True)
        return

    if data == "page:next":
        last = state.get("last_search")
        if msg is not None and isinstance(last, dict):
            await _run_search_summary(
                msg,
                context,
                last.get("filters", {}),
                offset=int(last.get("next_offset", 0)),
                edit_in_place=False,
            )
        elif msg is not None:
            await _safe_reply_html(
                msg,
                build_search_prompt_message(),
                reply_markup=build_search_examples_keyboard(),
            )
        return

    if data.startswith("qsearch:"):
        preset_key = data.split("qsearch:", 1)[1]
        preset = _QUICK_SEARCH_PRESETS.get(preset_key, {})
        if msg is not None:
            await _run_search_summary(msg, context, preset, offset=0, edit_in_place=True)
        return


async def handle_advertisement(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Route natural-language search queries or analyze a rental advertisement."""
    message = update.effective_message
    if message is None:
        return

    raw_text = message.text
    if raw_text is None or not raw_text.strip():
        await _safe_reply_html(message, EMPTY_MESSAGE_ERROR)
        return

    state = _user_state(context)
    mode = state.get("mode")

    if mode == "search" or (mode != "analyze" and is_search_intent(raw_text)):
        await _run_search_summary(
            message, context, {"raw_query": raw_text.strip()}, offset=0, edit_in_place=False
        )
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
    await _deliver_result(
        message,
        processing_message,
        formatted,
        reply_markup=build_navigation_keyboard(include_restart=False),
    )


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

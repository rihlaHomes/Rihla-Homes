"""Tests for Telegram command and advertisement handlers."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

from telegram.error import TelegramError

from app.config import Settings
from app.exceptions import (
    BackendTimeoutError,
    BackendUnavailableError,
    InvalidBackendResponseError,
)
from app.handlers import (
    about_command,
    handle_advertisement,
    handle_non_text,
    handle_unknown_command,
    help_command,
    start_command,
)
from app.services import MockRentAnalysisService, RentAnalysisService


def _make_update(text: str | None = None) -> tuple[SimpleNamespace, AsyncMock, AsyncMock]:
    processing_msg = SimpleNamespace(edit_text=AsyncMock())
    reply_mock = AsyncMock(return_value=processing_msg)
    message = SimpleNamespace(text=text, reply_text=reply_mock)
    update = SimpleNamespace(effective_message=message)
    return update, reply_mock, processing_msg.edit_text


def _make_context(
    service: RentAnalysisService | None = None,
    *,
    use_mock_api: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        bot_data={
            "settings": Settings(telegram_bot_token="tok", use_mock_api=use_mock_api),
            "analysis_service": service if service is not None else MockRentAnalysisService(),
        }
    )


async def test_start_command() -> None:
    update, reply, _ = _make_update("/start")
    await start_command(update, _make_context(use_mock_api=True))
    reply.assert_awaited_once()
    sent_text = reply.call_args.args[0]
    assert "Welcome to RentScope" in sent_text
    assert "MOCK DATA" in sent_text


async def test_help_command() -> None:
    update, reply, _ = _make_update("/help")
    await help_command(update, _make_context(use_mock_api=False))
    reply.assert_awaited_once()
    sent_text = reply.call_args.args[0]
    assert "How to use RentScope" in sent_text
    assert "MOCK DATA" not in sent_text


async def test_about_command() -> None:
    update, reply, _ = _make_update("/about")
    await about_command(update, _make_context())
    reply.assert_awaited_once()
    assert "About RentScope" in reply.call_args.args[0]


async def test_handle_empty_message_skips_service() -> None:
    service = AsyncMock(spec=RentAnalysisService)
    update, reply, _ = _make_update("   ")
    await handle_advertisement(update, _make_context(service))
    service.analyze_advertisement.assert_not_called()
    assert "Empty message" in reply.call_args.args[0]


async def test_handle_short_invalid_ad_skips_service() -> None:
    service = AsyncMock(spec=RentAnalysisService)
    update, reply, _ = _make_update("hi")
    await handle_advertisement(update, _make_context(service))
    service.analyze_advertisement.assert_not_called()
    assert "Could not analyze this message" in reply.call_args.args[0]


async def test_handle_valid_advertisement_shows_processing_then_result() -> None:
    update, reply, edit = _make_update(
        "2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB. "
        "Two bathrooms, furnished."
    )
    await handle_advertisement(update, _make_context())

    reply.assert_awaited_once()
    assert "Analyzing your rental advertisement" in reply.call_args.args[0]

    edit.assert_awaited_once()
    final_text = edit.call_args.args[0]
    assert "MOCK DATA — ILLUSTRATIVE ONLY" in final_text
    assert "Fair Price" in final_text
    assert "Bole" in final_text


async def test_handle_advertisement_redacts_phone_before_calling_service() -> None:
    service = MockRentAnalysisService()
    original_analyze = service.analyze_advertisement
    seen_texts: list[str] = []

    async def spy(text: str):
        seen_texts.append(text)
        return await original_analyze(text)

    service.analyze_advertisement = spy  # type: ignore[method-assign]

    update, _, edit = _make_update(
        "2-bedroom apartment in Bole, 25,000 ETB. Call 0911223344."
    )
    await handle_advertisement(update, _make_context(service))

    assert seen_texts and "0911223344" not in seen_texts[0]
    assert "phone numbers or email addresses were removed" in edit.call_args.args[0]


async def test_handle_backend_timeout() -> None:
    service = AsyncMock(spec=RentAnalysisService)
    service.analyze_advertisement.side_effect = BackendTimeoutError("timeout")
    update, _, edit = _make_update("2-bedroom apartment in Bole, 25,000 ETB.")
    await handle_advertisement(update, _make_context(service))
    assert "timed out" in edit.call_args.args[0].lower()


async def test_handle_backend_unavailable() -> None:
    service = AsyncMock(spec=RentAnalysisService)
    service.analyze_advertisement.side_effect = BackendUnavailableError("down")
    update, _, edit = _make_update("2-bedroom apartment in Bole, 25,000 ETB.")
    await handle_advertisement(update, _make_context(service))
    assert "unavailable" in edit.call_args.args[0].lower()


async def test_handle_invalid_backend_response() -> None:
    service = AsyncMock(spec=RentAnalysisService)
    service.analyze_advertisement.side_effect = InvalidBackendResponseError("bad")
    update, _, edit = _make_update("2-bedroom apartment in Bole, 25,000 ETB.")
    await handle_advertisement(update, _make_context(service))
    assert "unexpected format" in edit.call_args.args[0].lower()


async def test_edit_failure_falls_back_to_new_reply() -> None:
    processing_msg = SimpleNamespace(
        edit_text=AsyncMock(side_effect=TelegramError("Message to edit not found"))
    )
    reply_mock = AsyncMock(return_value=processing_msg)
    update = SimpleNamespace(
        effective_message=SimpleNamespace(
            text="2-bedroom apartment in Bole, 25,000 ETB.",
            reply_text=reply_mock,
        )
    )
    await handle_advertisement(update, _make_context())

    assert reply_mock.await_count == 2
    assert "Fair Price" in reply_mock.call_args_list[1].args[0]


async def test_unknown_command_and_non_text() -> None:
    update_cmd, reply_cmd, _ = _make_update("/doesnotexist")
    await handle_unknown_command(update_cmd, _make_context())
    assert "/help" in reply_cmd.call_args.args[0]

    update_media, reply_media, _ = _make_update(None)
    await handle_non_text(update_media, _make_context())
    assert "send text" in reply_media.call_args.args[0].lower()


async def test_start_includes_interactive_menu_buttons() -> None:
    update, reply, _ = _make_update("/start")
    await start_command(update, _make_context(use_mock_api=False))
    markup = reply.call_args.kwargs.get("reply_markup")
    assert markup is not None
    labels = [btn.text for row in markup.inline_keyboard for btn in row]
    assert "🏠 Find a Home" in labels
    assert "🔍 Search Rentals" in labels
    assert "💰 Analyze Rental Price" in labels
    assert "ℹ️ How It Works" in labels


async def test_callback_wizard_navigation_flow() -> None:
    from app.handlers import handle_callback_query

    msg = SimpleNamespace(edit_text=AsyncMock(), reply_text=AsyncMock())
    ctx = _make_context(use_mock_api=False)
    ctx.user_data = {}

    async def fire(data: str) -> None:
        query = SimpleNamespace(data=data, answer=AsyncMock(), message=msg)
        await handle_callback_query(SimpleNamespace(callback_query=query), ctx)

    await fire("menu:find")
    assert "Step 1 of 3" in msg.edit_text.call_args.args[0]

    await fire("find:nb:Bole")
    assert "Step 2 of 3" in msg.edit_text.call_args.args[0]

    await fire("find:budget:25000")
    assert "Step 3 of 3" in msg.edit_text.call_args.args[0]

    await fire("find:br:2")
    summary = msg.edit_text.call_args.args[0]
    assert "Bole" in summary
    assert "25,000 ETB" in summary

    await fire("nav:cancel")
    assert "Action cancelled" in msg.edit_text.call_args.args[0]


def test_is_search_intent_detects_en_and_amharic_queries() -> None:
    from app.handlers import is_search_intent

    assert is_search_intent("Show me all apartments in Bole under 25,000 ETB") is True
    assert is_search_intent("Find 2BR homes in Kazanchis") is True
    assert is_search_intent("ቦሌ ቤት ፈልግ") is True
    assert (
        is_search_intent(
            "2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB."
        )
        is False
    )

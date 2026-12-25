"""Tests for Phase 2 search, pagination, clickable links, and photo cards."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx

from api.main import app as api_app
from app.config import Settings
from app.handlers import handle_callback_query
from app.messages import (
    build_analysis_message,
    build_no_matches_message,
    build_property_card_message,
    build_search_header_message,
)
from app.models import AnalysisResult, PropertyListing, SearchResults, Verdict
from app.services import RealRentAnalysisService, RentAnalysisService


async def test_api_search_returns_total_and_paginates_real_db() -> None:
    async with httpx.AsyncClient(
        base_url="http://test", transport=httpx.ASGITransport(app=api_app)
    ) as client:
        svc = RealRentAnalysisService("http://test", client=client)
        page1 = await svc.search_listings(
            query="Show me all apartments in Bole under 100,000 ETB",
            offset=0,
            limit=5,
        )
        assert page1.total > 5
        assert page1.has_more is True
        assert len(page1.results) == 5

        page2 = await svc.search_listings(
            query="Show me all apartments in Bole under 100,000 ETB",
            offset=5,
            limit=5,
        )
        assert page2.total == page1.total
        assert len(page2.results) == 5
        assert {r.id for r in page1.results}.isdisjoint({r.id for r in page2.results})


def test_property_card_uses_clickable_link_below_info() -> None:
    item = PropertyListing(
        id=1,
        property_type="apartment",
        neighborhood="Bole",
        bedrooms=2,
        bathrooms=2,
        furnishing_status="furnished",
        asking_rent_etb=25000,
        source="jiji_et",
        url="https://jiji.com.et/bole/sample-123.html",
        listing_date="2026-12-20T00:00:00Z",
    )
    card = build_property_card_message(item, index=1, total=12)
    assert "1/12" in card
    assert "Apartment in Bole" in card
    assert "25,000 ETB / month" in card
    assert '<a href="https://jiji.com.et/bole/sample-123.html">🔗 View Original Listing</a>' in card
    assert card.endswith('</a>')


def test_analysis_sources_render_clickable_links() -> None:
    res = AnalysisResult(
        verdict=Verdict.GOOD_DEAL,
        sources=["jiji_et — 160,000 ETB (https://jiji.com.et/item/123)"],
    )
    html_msg = build_analysis_message(res)
    assert '<a href="https://jiji.com.et/item/123">🔗 View Original Listing</a>' in html_msg


def test_no_matches_message_distinct_from_insufficient_data() -> None:
    msg = build_no_matches_message({"neighborhood": "Bole", "max_rent": 1000})
    assert "No matching properties found" in msg
    assert "Insufficient Data" not in msg


async def test_pagination_callback_loads_remaining_and_sends_photo_or_fallback() -> None:
    service = AsyncMock(spec=RentAnalysisService)
    service.get_listing_photo.side_effect = ["https://cdn.example/photo1.jpg", None]
    service.search_listings.return_value = SearchResults(
        total=7,
        offset=5,
        limit=5,
        has_more=False,
        applied_filters={"neighborhood": "Bole"},
        results=[
            PropertyListing(
                id=101,
                property_type="apartment",
                neighborhood="Bole",
                bedrooms=2,
                asking_rent_etb=40000,
                source="jiji_et",
                url="https://jiji.com.et/101",
            ),
            PropertyListing(
                id=102,
                property_type="studio",
                neighborhood="Bole",
                bedrooms=0,
                asking_rent_etb=30000,
                source="tg_livingethio",
                url="https://t.me/livingethio/102",
            ),
        ],
    )

    msg = SimpleNamespace(
        edit_text=AsyncMock(),
        reply_text=AsyncMock(),
        reply_photo=AsyncMock(),
    )
    ctx = SimpleNamespace(
        bot_data={
            "settings": Settings(telegram_bot_token="tok", use_mock_api=False),
            "analysis_service": service,
        },
        user_data={
            "last_search": {"filters": {"neighborhood": "Bole"}, "next_offset": 5}
        },
    )
    query = SimpleNamespace(data="page:next", answer=AsyncMock(), message=msg)
    await handle_callback_query(SimpleNamespace(callback_query=query), ctx)

    msg.reply_photo.assert_awaited_once()
    assert msg.reply_photo.call_args.kwargs["photo"] == "https://cdn.example/photo1.jpg"
    sent_texts = [call.args[0] for call in msg.reply_text.call_args_list]
    assert any("Studio in Bole" in t for t in sent_texts)
    assert any("All 7 matching properties have been displayed" in t for t in sent_texts)
    assert "last_search" not in ctx.user_data

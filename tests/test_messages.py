"""Tests for Telegram HTML message formatting."""

from app.messages import (
    TELEGRAM_MAX_MESSAGE_LENGTH,
    build_analysis_message,
    build_help_message,
    build_welcome_message,
)
from app.models import AnalysisResult, ComparableStats, PropertyDetails, Verdict


def test_full_analysis_message_includes_all_available_fields() -> None:
    result = AnalysisResult(
        verdict=Verdict.GOOD_DEAL,
        property=PropertyDetails(
            property_type="Apartment",
            neighborhood="Bole",
            city="Addis Ababa",
            bedrooms=2,
            bathrooms=2,
            furnishing_status="Furnished",
            asking_rent_etb=25000,
        ),
        market_stats=ComparableStats(
            median_rent_etb=30000,
            percentile_25_etb=26000,
            percentile_75_etb=34000,
            comparable_count=19,
            currency="ETB",
        ),
        explanation="Below the 25th percentile.",
        confidence="High",
        is_mock=False,
    )

    text = build_analysis_message(result)
    assert "Good Deal" in text
    assert "MOCK DATA" not in text
    assert "Apartment" in text
    assert "Bole, Addis Ababa" in text
    assert "25,000 ETB / month" in text
    assert "30,000 ETB" in text
    assert "26,000 ETB" in text
    assert "34,000 ETB" in text
    assert "19</b> listings" in text
    assert "High" in text


def test_mock_banner_shown_only_for_mock_results() -> None:
    mock_result = AnalysisResult(verdict=Verdict.FAIR_PRICE, is_mock=True)
    text = build_analysis_message(mock_result)
    assert "MOCK DATA — ILLUSTRATIVE ONLY" in text
    assert "Not real rental-market analysis" in text


def test_missing_fields_are_never_invented() -> None:
    result = AnalysisResult(
        verdict=Verdict.FAIR_PRICE,
        property=PropertyDetails(bedrooms=2, asking_rent_etb=22000),
        market_stats=ComparableStats(median_rent_etb=23000),
        is_mock=False,
    )
    text = build_analysis_message(result)
    assert "Bedrooms: <b>2</b>" in text
    assert "22,000 ETB / month" in text
    assert "23,000 ETB" in text
    assert "Bathrooms:" not in text
    assert "Furnishing:" not in text
    assert "25th percentile:" not in text
    assert "75th percentile:" not in text
    assert "Comparable listings:" not in text
    assert "Confidence:" not in text


def test_insufficient_data_message_is_clear_and_honest() -> None:
    result = AnalysisResult(
        verdict=Verdict.INSUFFICIENT_DATA,
        market_stats=ComparableStats(comparable_count=2),
        explanation="Only 2 matching listings found.",
    )
    text = build_analysis_message(result)
    assert "Insufficient Data" in text
    assert "reliable price comparison cannot yet be made" in text
    assert "2</b> listings" in text
    assert "Comparable median:" not in text


def test_html_special_characters_are_escaped() -> None:
    result = AnalysisResult(
        verdict=Verdict.OVERPRICED,
        property=PropertyDetails(neighborhood="Bole <Michael> & Old Airport"),
        explanation="Price > 75th percentile <alert>",
    )
    text = build_analysis_message(result)
    assert "Bole &lt;Michael&gt; &amp; Old Airport" in text
    assert "Price &gt; 75th percentile &lt;alert&gt;" in text


def test_privacy_note_appended_when_redacted() -> None:
    result = AnalysisResult(verdict=Verdict.FAIR_PRICE)
    text = build_analysis_message(result, redacted_contact_info=True)
    assert "phone numbers or email addresses were removed" in text


def test_truncation_guard_respects_telegram_limit() -> None:
    result = AnalysisResult(
        verdict=Verdict.FAIR_PRICE,
        explanation="A" * 5000,
    )
    text = build_analysis_message(result)
    assert len(text) <= TELEGRAM_MAX_MESSAGE_LENGTH
    assert "truncated" in text


def test_welcome_and_help_reflect_mock_mode() -> None:
    assert "MOCK DATA" in build_welcome_message(is_mock=True)
    assert "MOCK DATA" not in build_welcome_message(is_mock=False)
    assert "MOCK DATA" in build_help_message(is_mock=True)
    assert "MOCK DATA" not in build_help_message(is_mock=False)

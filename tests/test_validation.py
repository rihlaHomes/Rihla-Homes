"""Tests for advertisement validation and privacy redaction."""

import pytest

from app.exceptions import InvalidAdvertisementError
from app.validation import MAX_AD_LENGTH, validate_advertisement


def test_valid_english_advertisement() -> None:
    text = "2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB."
    result = validate_advertisement(text)
    assert result.text == text
    assert result.redacted_contact_info is False


def test_valid_amharic_advertisement() -> None:
    text = "ቦሌ አካባቢ 2 መኝታ ቤት አፓርትመንት ኪራይ 25,000 ብር"
    result = validate_advertisement(text)
    assert result.text == text
    assert result.redacted_contact_info is False


@pytest.mark.parametrize("bad_input", [None, "", "   ", "\n\t  "])
def test_empty_advertisement_rejected(bad_input: str | None) -> None:
    with pytest.raises(InvalidAdvertisementError, match="empty"):
        validate_advertisement(bad_input)


@pytest.mark.parametrize("short_input", ["hi", "hello", "12345", "bole?"])
def test_too_short_advertisement_rejected(short_input: str) -> None:
    with pytest.raises(InvalidAdvertisementError, match="short"):
        validate_advertisement(short_input)


def test_too_long_advertisement_rejected() -> None:
    with pytest.raises(InvalidAdvertisementError, match="too long"):
        validate_advertisement("apartment " * (MAX_AD_LENGTH // 5))


def test_redacts_ethiopian_phone_and_email_without_touching_rent() -> None:
    text = (
        "2-bedroom flat in Bole, 25,000 ETB monthly. "
        "Call 0911-234-567 or +251 912 345 678 or mail broker@example.com."
    )
    result = validate_advertisement(text)
    assert result.redacted_contact_info is True
    assert "25,000 ETB" in result.text
    assert "0911-234-567" not in result.text
    assert "+251 912 345 678" not in result.text
    assert "broker@example.com" not in result.text
    assert "[phone removed]" in result.text
    assert "[email removed]" in result.text

"""Unit and async tests for the RentScope AI Extraction module."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from extract.config import ExtractionConfigError, ExtractionSettings, load_settings
from extract.evaluate import evaluate_dataset, load_dataset
from extract.extractor import ListingExtractor, extract_batch, extract_listing
from extract.normalizer import (
    detect_language,
    normalize_furnishing,
    normalize_neighborhood,
    normalize_property_type,
    sanitize_extracted_property,
)
from extract.privacy import redact_personal_contacts
from extract.providers import parse_llm_json
from extract.schema import ExtractedProperty, ExtractionProviderError


# --- Privacy & Language ---


def test_redact_ethiopian_phones_and_emails_without_touching_rent() -> None:
    raw = "2BR in Bole 25,000 ETB. Call +251 911 223 344 or 0912345678, email test@example.com"
    cleaned, redacted = redact_personal_contacts(raw)
    assert redacted is True
    assert "25,000 ETB" in cleaned
    assert "+251" not in cleaned
    assert "0912345678" not in cleaned
    assert "test@example.com" not in cleaned
    assert "[phone removed]" in cleaned
    assert "[email removed]" in cleaned


def test_detect_language_handles_en_am_mixed_and_placeholders() -> None:
    assert detect_language("2BR apartment in Bole, 25,000 ETB") == "en"
    assert detect_language("ቦሌ አካባቢ ባለ 2 መኝታ ኮንዶሚኒየም [phone removed]") == "am"
    assert detect_language("Bole 2BR apartment ይከራያል ዋጋ 25 ሺ ብር") == "mixed"
    assert detect_language("Kazanchis furnished studio ይከራያል 1,000 USD per month.") == "mixed"
    assert detect_language("Goro 3BR house, 38 ሺ birr per month.") == "mixed"
    assert detect_language("ቦሌ 2BR ኮንዶ 25,000 ብር") == "mixed"
    assert detect_language("12345 !!") == "unknown"


# --- Normalization & Schema ---


def test_normalizer_maps_amharic_and_english_aliases() -> None:
    assert normalize_neighborhood("ቦሌ") == "Bole"
    assert normalize_neighborhood("ቦሌ መድኃኔዓለም") == "Bole Medhanialem"
    assert normalize_neighborhood("kasanchis") == "Kazanchis"
    assert normalize_neighborhood("haya hulet") == "22 Mazoria"
    assert normalize_property_type("ኮንዶ") == "Condominium"
    assert normalize_property_type("apt") == "Apartment"
    assert normalize_furnishing("በእቃ የተሟላ") == "Furnished"
    assert normalize_furnishing("semi furnished") == "Semi-Furnished"
    assert normalize_furnishing("ባዶ") == "Unfurnished"


def test_extracted_property_matches_backend_seven_keys_exact() -> None:
    prop = ExtractedProperty(
        property_type="Apartment",
        neighborhood="Bole",
        city="Addis Ababa",
        bedrooms=2,
        bathrooms=2,
        furnishing_status="Furnished",
        asking_rent_etb="25,000",  # type: ignore[arg-type]
    )
    data = prop.to_property_details_dict()
    assert list(data.keys()) == [
        "property_type",
        "neighborhood",
        "city",
        "bedrooms",
        "bathrooms",
        "furnishing_status",
        "asking_rent_etb",
    ]
    assert data["asking_rent_etb"] == 25000.0


def test_schema_rejects_bool_and_negotiable_and_out_of_range_counts() -> None:
    prop = ExtractedProperty(
        bedrooms=True,  # type: ignore[arg-type]
        bathrooms=99,
        asking_rent_etb="negotiable",  # type: ignore[arg-type]
        neighborhood="n/a",
    )
    assert prop.bedrooms is None
    assert prop.bathrooms is None
    assert prop.asking_rent_etb is None
    assert prop.neighborhood is None


def test_sanitize_drops_usd_yearly_and_phone_sized_rent() -> None:
    usd_prop, usd_warnings = sanitize_extracted_property(
        ExtractedProperty(asking_rent_etb=1200, neighborhood="Bole"),
        raw_currency="USD",
        rent_period="monthly",
    )
    assert usd_prop.asking_rent_etb is None
    assert any("USD" in w for w in usd_warnings)

    yr_prop, yr_warnings = sanitize_extracted_property(
        ExtractedProperty(asking_rent_etb=240000, neighborhood="Jemo"),
        raw_currency="ETB",
        rent_period="yearly",
    )
    assert yr_prop.asking_rent_etb is None
    assert any("yearly" in w for w in yr_warnings)

    huge_prop, huge_warnings = sanitize_extracted_property(
        ExtractedProperty(asking_rent_etb=911223344, neighborhood="Bole"),
        raw_currency="ETB",
        rent_period="monthly",
    )
    assert huge_prop.asking_rent_etb is None
    assert any("implausibly high" in w for w in huge_warnings)


# --- Heuristic Extraction ---


def test_heuristic_handles_amharic_shorthand_and_missing_fields() -> None:
    result = extract_listing(
        "ቦሌ አካባቢ ባለ 2 መኝታ ኮንዶሚኒየም ይከራያል:: ዋጋ 25 ሺ ብር ድርድር አለው:: 0911223344",
        settings=ExtractionSettings(provider="heuristic", enable_cache=False),
    )
    p = result.property
    assert result.provider == "heuristic"
    assert result.redacted_contact_info is True
    assert result.price_negotiable is True
    assert p.property_type == "Condominium"
    assert p.neighborhood == "Bole"
    assert p.city == "Addis Ababa"
    assert p.bedrooms == 2
    assert p.bathrooms is None
    assert p.furnishing_status is None
    assert p.asking_rent_etb == 25000.0


def test_heuristic_negotiable_only_does_not_invent_price() -> None:
    result = extract_listing(
        "ሰሚት 1 መኝታ ቤት ባዶ ይከራያል ዋጋ በስምምነት",
        settings=ExtractionSettings(provider="heuristic", enable_cache=False),
    )
    assert result.property.asking_rent_etb is None
    assert result.property.furnishing_status == "Unfurnished"
    assert result.price_negotiable is True
    assert any("negotiable" in w.lower() for w in result.warnings)


def test_heuristic_empty_text_returns_all_nulls() -> None:
    result = extract_listing("   ", settings=ExtractionSettings(provider="heuristic"))
    assert all(v is None for v in result.to_property_details_dict().values())
    assert result.warnings


def test_heuristic_ethiopic_punctuation_and_bathroom_bet_guardrail() -> None:
    # "ባዶ::" should still match Unfurnished even with Ethiopic punctuation attached.
    condo = extract_listing(
        "ጀሞ ባለ 2 መኝታ ኮንዶ ባዶ:: 13 ሺ ብር::",
        settings=ExtractionSettings(provider="heuristic", enable_cache=False),
    )
    assert condo.property.property_type == "Condominium"
    assert condo.property.furnishing_status == "Unfurnished"

    # "መታጠቢያ ቤት" (bathroom) must NOT cause a studio to be labeled "House".
    studio = extract_listing(
        "መገናኛ ስቱዲዮ 1 መታጠቢያ ቤት:: ዋጋ 14,500 ብር በወር::",
        settings=ExtractionSettings(provider="heuristic", enable_cache=False),
    )
    assert studio.property.property_type == "Studio"
    assert studio.property.bathrooms == 1
    assert studio.property.bedrooms is None


def test_extract_batch_processes_multiple_ads() -> None:
    results = extract_batch(
        [
            "2BR apartment in Bole, 25,000 ETB monthly.",
            "1BR condo in Yeka, unfurnished, 11k birr/month.",
        ],
        settings=ExtractionSettings(provider="heuristic", enable_cache=False),
    )
    assert len(results) == 2
    assert results[0].property.neighborhood == "Bole"
    assert results[1].property.asking_rent_etb == 11000.0


# --- LLM JSON Parsing, Caching, Fallback & HTTP Transport ---


def test_parse_llm_json_handles_fences_and_extra_text() -> None:
    fenced = '```json\n{"property_type":"Apartment","bedrooms":2}\n```'
    assert parse_llm_json(fenced)["bedrooms"] == 2

    noisy = 'Sure! Here is the JSON: {"neighborhood":"Bole","asking_rent_etb":25000} Thanks.'
    assert parse_llm_json(noisy)["asking_rent_etb"] == 25000

    with pytest.raises(ExtractionProviderError):
        parse_llm_json("not json at all")


async def test_extractor_caches_identical_sanitized_ads_and_calls_llm_once() -> None:
    calls = 0

    async def fake_llm(_text: str) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {
            "property_type": "apartment",
            "neighborhood": "ቦሌ",
            "city": None,
            "bedrooms": 2,
            "bathrooms": None,
            "furnishing_status": "fully furnished",
            "asking_rent_etb": 25000,
            "raw_currency": "ETB",
            "rent_period": "monthly",
            "price_negotiable": False,
            "warnings": [],
        }

    extractor = ListingExtractor(
        settings=ExtractionSettings(provider="custom", model="fake-1", enable_cache=True),
        llm_caller=fake_llm,
    )
    first = await extractor.extract_async("2BR in Bole 25,000 ETB. Call 0911111111")
    second = await extractor.extract_async("2BR in Bole 25,000 ETB. Call 0922222222")

    assert calls == 1
    assert first.cache_hit is False
    assert second.cache_hit is True
    assert first.property.neighborhood == "Bole"
    assert first.property.city == "Addis Ababa"
    assert first.property.property_type == "Apartment"
    assert first.property.furnishing_status == "Furnished"
    assert first.property.bathrooms is None


async def test_extractor_fallback_on_llm_error() -> None:
    async def failing_llm(_text: str) -> dict[str, Any]:
        raise ExtractionProviderError("rate limited")

    extractor_strict = ListingExtractor(
        settings=ExtractionSettings(provider="custom", fallback_on_error=False),
        llm_caller=failing_llm,
    )
    with pytest.raises(ExtractionProviderError):
        await extractor_strict.extract_async("2BR condo in Bole 25k ETB")

    extractor_fallback = ListingExtractor(
        settings=ExtractionSettings(provider="custom", fallback_on_error=True),
        llm_caller=failing_llm,
    )
    result = await extractor_fallback.extract_async("2BR condo in Bole 25k ETB")
    assert result.provider == "heuristic"
    assert result.property.asking_rent_etb == 25000.0
    assert any("fallback" in w.lower() for w in result.warnings)


async def test_gemini_transport_success_and_http_error() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert "generateContent" in str(request.url)
        body = json.loads(request.content.decode("utf-8"))
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "property_type": "Apartment",
                                            "neighborhood": "Kazanchis",
                                            "city": "Addis Ababa",
                                            "bedrooms": 2,
                                            "bathrooms": 1,
                                            "furnishing_status": "Furnished",
                                            "asking_rent_etb": 40000,
                                            "raw_currency": "ETB",
                                            "rent_period": "monthly",
                                            "price_negotiable": False,
                                            "warnings": [],
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    settings = ExtractionSettings(
        provider="gemini",
        api_key="test-key",
        model="gemini-2.0-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as client:
        extractor = ListingExtractor(settings=settings, client=client)
        result = await extractor.extract_async("2BR furnished apartment in Kazanchis 40,000 ETB")
    assert result.provider == "gemini"
    assert result.property.neighborhood == "Kazanchis"
    assert result.property.asking_rent_etb == 40000.0

    def err_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "server boom"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(err_handler)) as client:
        extractor = ListingExtractor(settings=settings, client=client)
        with pytest.raises(ExtractionProviderError, match="HTTP 500"):
            await extractor.extract_async("2BR in Kazanchis 40,000 ETB")


async def test_openai_compatible_transport_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        assert request.headers["Authorization"] == "Bearer test-openai-key"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "property_type": "Condominium",
                                    "neighborhood": "Ayat",
                                    "city": "Addis Ababa",
                                    "bedrooms": 3,
                                    "bathrooms": 2,
                                    "furnishing_status": "Unfurnished",
                                    "asking_rent_etb": 22000,
                                    "raw_currency": "ETB",
                                    "rent_period": "monthly",
                                    "price_negotiable": False,
                                    "warnings": [],
                                }
                            )
                        }
                    }
                ]
            },
        )

    settings = ExtractionSettings(
        provider="openai",
        api_key="test-openai-key",
        model="gpt-4o-mini",
        base_url="https://api.openai.com/v1",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        extractor = ListingExtractor(settings=settings, client=client)
        result = await extractor.extract_async("3BR condo in Ayat 22,000 ETB")
    assert result.provider == "openai"
    assert result.property.property_type == "Condominium"
    assert result.property.asking_rent_etb == 22000.0


# --- Config & Evaluation ---


def test_load_settings_validates_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "not-a-provider")
    with pytest.raises(ExtractionConfigError):
        load_settings(load_env_file=False)


async def test_evaluate_dataset_counts_hallucination_miss_and_wrong_value() -> None:
    rows = [
        {
            "id": "t1",
            "language": "en",
            "text": "2BR Bole 25000 ETB",
            "expected": {
                "property_type": "Apartment",
                "neighborhood": "Bole",
                "city": "Addis Ababa",
                "bedrooms": 2,
                "bathrooms": None,  # hallucination test
                "furnishing_status": "Furnished",  # missing test
                "asking_rent_etb": 25000,  # wrong value test
            },
        }
    ]

    async def fake_llm(_text: str) -> dict[str, Any]:
        return {
            "property_type": "Apartment",
            "neighborhood": "Bole",
            "city": "Addis Ababa",
            "bedrooms": 2,
            "bathrooms": 1,
            "furnishing_status": None,
            "asking_rent_etb": 30000,
        }

    extractor = ListingExtractor(
        settings=ExtractionSettings(provider="custom", enable_cache=False),
        llm_caller=fake_llm,
    )
    report = await evaluate_dataset(rows, extractor)
    assert report["totals"]["correct"] == 4
    assert report["totals"]["hallucinated"] == 1
    assert report["totals"]["missed"] == 1
    assert report["totals"]["wrong_value"] == 1
    assert report["perfect_record_count"] == 0


def test_seed_dataset_has_50_valid_rows() -> None:
    path = Path(__file__).resolve().parent.parent / "eval_data" / "seed_ads_50.jsonl"
    rows = load_dataset(path)
    assert len(rows) == 50
    languages = {r["language"] for r in rows}
    assert languages == {"en", "am", "mixed"}


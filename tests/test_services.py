"""Tests for mock and real HTTPX analysis services."""

import json

import httpx
import pytest

from app.config import Settings
from app.exceptions import (
    BackendTimeoutError,
    BackendUnavailableError,
    InvalidAdvertisementError,
    InvalidBackendResponseError,
)
from app.models import Verdict
from app.services import (
    MockRentAnalysisService,
    RealRentAnalysisService,
    create_analysis_service,
)


async def test_mock_service_returns_all_verdicts_and_marks_is_mock() -> None:
    service = MockRentAnalysisService()

    good = await service.analyze_advertisement("1-bedroom studio in Yeka, 18,000 ETB")
    assert good.verdict == Verdict.GOOD_DEAL
    assert good.is_mock is True

    fair = await service.analyze_advertisement(
        "2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB."
    )
    assert fair.verdict == Verdict.FAIR_PRICE
    assert fair.is_mock is True

    overpriced = await service.analyze_advertisement(
        "2-bedroom apartment in Kazanchis. Monthly rent 60,000 ETB."
    )
    assert overpriced.verdict == Verdict.OVERPRICED
    assert overpriced.is_mock is True

    insufficient = await service.analyze_advertisement(
        "3-bedroom villa in Akaki, negotiable rent."
    )
    assert insufficient.verdict == Verdict.INSUFFICIENT_DATA
    assert insufficient.is_mock is True
    assert insufficient.market_stats.median_rent_etb is None


async def test_mock_service_partial_fields_leaves_missing_as_none() -> None:
    service = MockRentAnalysisService()
    partial = await service.analyze_advertisement("2BR apartment in Sarbet, partial info")
    assert partial.is_mock is True
    assert partial.property.bathrooms is None
    assert partial.property.furnishing_status is None
    assert partial.market_stats.percentile_25_etb is None
    assert partial.market_stats.percentile_75_etb is None
    assert partial.confidence is None


async def test_mock_service_rejects_empty_text() -> None:
    service = MockRentAnalysisService()
    with pytest.raises(InvalidAdvertisementError):
        await service.analyze_advertisement("   ")


async def test_real_service_parses_valid_response_and_sends_contract_payload() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "verdict": "fair_price",
                "property": {
                    "property_type": "Apartment",
                    "neighborhood": "Bole",
                    "bedrooms": 2,
                    "bathrooms": 2,
                    "furnishing_status": "Furnished",
                    "asking_rent_etb": 30000,
                },
                "market_stats": {
                    "median_rent_etb": 29000,
                    "percentile_25_etb": 25000,
                    "percentile_75_etb": 33000,
                    "comparable_count": 21,
                    "currency": "ETB",
                },
                "explanation": "Asking rent is close to the median.",
                "confidence": "High",
                "is_mock": False,
            },
        )

    async with httpx.AsyncClient(
        base_url="http://backend.test", transport=httpx.MockTransport(handler)
    ) as client:
        service = RealRentAnalysisService("http://backend.test", client=client)
        result = await service.analyze_advertisement("2BR apartment in Bole, 30k ETB")

    assert captured["method"] == "POST"
    assert captured["path"] == "/api/v1/analyze"
    assert captured["body"] == {
        "raw_text": "2BR apartment in Bole, 30k ETB",
    }
    assert result.verdict == Verdict.FAIR_PRICE
    assert result.market_stats.median_rent_etb == 29000
    assert result.is_mock is False


async def test_real_service_parses_integrated_team_backend_schema() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "verdict": "Good Deal",
                "extracted": {
                    "property_type": "apartment",
                    "neighborhood": "Bole",
                    "city": "Addis Ababa",
                    "bedrooms": 2,
                    "bathrooms": 2,
                    "furnishing_status": "furnished",
                    "asking_rent_etb": 25000,
                },
                "stats": {
                    "sample_count": 24,
                    "median_etb": 32000,
                    "p25_etb": 27000,
                    "p75_etb": 38000,
                    "min_etb": 20000,
                    "max_etb": 50000,
                    "confidence": "high",
                },
                "explanation": "25,000 ETB is below the 25th percentile.",
                "diff_percent": -21.9,
                "sources": [
                    {
                        "source": "jiji_et",
                        "url": "https://jiji.com.et/item/123",
                        "date": "2026-12-20",
                        "rent_etb": 30000,
                        "neighborhood": "Bole",
                        "bedrooms": 2,
                    }
                ],
            },
        )

    async with httpx.AsyncClient(
        base_url="http://backend.test", transport=httpx.MockTransport(handler)
    ) as client:
        service = RealRentAnalysisService("http://backend.test", client=client)
        result = await service.analyze_advertisement("2BR apartment in Bole, 25k ETB")

    assert result.verdict == Verdict.GOOD_DEAL
    assert result.property.neighborhood == "Bole"
    assert result.property.asking_rent_etb == 25000
    assert result.market_stats.comparable_count == 24
    assert result.market_stats.median_rent_etb == 32000
    assert result.market_stats.percentile_25_etb == 27000
    assert result.market_stats.percentile_75_etb == 38000
    assert result.confidence == "High"
    assert result.sources == ["jiji_et — 30,000 ETB (https://jiji.com.et/item/123)"]
    assert result.is_mock is False


async def test_real_service_handles_timeout() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    async with httpx.AsyncClient(
        base_url="http://backend.test", transport=httpx.MockTransport(handler)
    ) as client:
        service = RealRentAnalysisService("http://backend.test", client=client)
        with pytest.raises(BackendTimeoutError):
            await service.analyze_advertisement("2BR apartment in Bole, 25k ETB")


async def test_real_service_handles_connection_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    async with httpx.AsyncClient(
        base_url="http://backend.test", transport=httpx.MockTransport(handler)
    ) as client:
        service = RealRentAnalysisService("http://backend.test", client=client)
        with pytest.raises(BackendUnavailableError):
            await service.analyze_advertisement("2BR apartment in Bole, 25k ETB")


async def test_real_service_handles_500_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    async with httpx.AsyncClient(
        base_url="http://backend.test", transport=httpx.MockTransport(handler)
    ) as client:
        service = RealRentAnalysisService("http://backend.test", client=client)
        with pytest.raises(BackendUnavailableError, match="503"):
            await service.analyze_advertisement("2BR apartment in Bole, 25k ETB")


async def test_real_service_handles_422_detail() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": "Rent amount missing."})

    async with httpx.AsyncClient(
        base_url="http://backend.test", transport=httpx.MockTransport(handler)
    ) as client:
        service = RealRentAnalysisService("http://backend.test", client=client)
        with pytest.raises(InvalidAdvertisementError, match="Rent amount missing."):
            await service.analyze_advertisement("apartment in Bole somewhere")


async def test_real_service_handles_non_json_response() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>oops</html>")

    async with httpx.AsyncClient(
        base_url="http://backend.test", transport=httpx.MockTransport(handler)
    ) as client:
        service = RealRentAnalysisService("http://backend.test", client=client)
        with pytest.raises(InvalidBackendResponseError, match="non-JSON"):
            await service.analyze_advertisement("2BR apartment in Bole, 25k ETB")


async def test_real_service_handles_unknown_verdict_and_bad_schema() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"verdict": "maybe_great"})

    async with httpx.AsyncClient(
        base_url="http://backend.test", transport=httpx.MockTransport(handler)
    ) as client:
        service = RealRentAnalysisService("http://backend.test", client=client)
        with pytest.raises(InvalidBackendResponseError, match="schema"):
            await service.analyze_advertisement("2BR apartment in Bole, 25k ETB")


async def test_real_service_handles_unexpected_404() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "Not found"})

    async with httpx.AsyncClient(
        base_url="http://backend.test", transport=httpx.MockTransport(handler)
    ) as client:
        service = RealRentAnalysisService("http://backend.test", client=client)
        with pytest.raises(InvalidBackendResponseError, match="404"):
            await service.analyze_advertisement("2BR apartment in Bole, 25k ETB")


async def test_factory_switches_between_mock_and_real() -> None:
    mock_svc = create_analysis_service(
        Settings(telegram_bot_token="tok", use_mock_api=True)
    )
    assert isinstance(mock_svc, MockRentAnalysisService)

    real_svc = create_analysis_service(
        Settings(
            telegram_bot_token="tok",
            use_mock_api=False,
            backend_base_url="http://localhost:8000",
        )
    )
    try:
        assert isinstance(real_svc, RealRentAnalysisService)
    finally:
        await real_svc.close()

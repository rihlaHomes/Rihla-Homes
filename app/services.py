"""Analysis service layer supporting mock mode and the real RentScope backend.

The Telegram bot does NOT perform AI extraction or price analysis.
- `MockRentAnalysisService` returns clearly marked static illustrative fixtures
  so the bot UI and flows can be tested before the backend is ready.
- `RealRentAnalysisService` calls the RentScope backend API via HTTPX.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

import httpx
from pydantic import ValidationError

from app.config import Settings
from app.exceptions import (
    BackendTimeoutError,
    BackendUnavailableError,
    InvalidAdvertisementError,
    InvalidBackendResponseError,
)
from app.models import (
    AnalysisResult,
    AnalyzeRequest,
    ComparableStats,
    PropertyDetails,
    Verdict,
)

_MOCK_NOTE = (
    "Simulated fixture for bot testing only — NOT real Addis Ababa rental-market data."
)


class RentAnalysisService(ABC):
    """Shared interface between mock mode and the real RentScope backend."""

    @abstractmethod
    async def analyze_advertisement(self, text: str) -> AnalysisResult:
        """Analyze a rental advertisement and return a structured result."""

    async def close(self) -> None:
        """Release underlying resources (no-op by default)."""


class MockRentAnalysisService(RentAnalysisService):
    """Returns static, clearly labeled illustrative responses for local testing.

    Scenario keywords (for testing every verdict path):
    - "good deal", "18000", "18,000", "yeka" -> Good Deal fixture
    - "overpriced", "55000", "55,000", "60000", "60,000", "80000", "80,000", "kazanchis" -> Overpriced fixture
    - "partial", "sarbet" -> Fair Price fixture with intentionally missing fields
    - "fair price", "bole", "25000", "25,000" -> Fair Price fixture
    - Anything else (including "insufficient", "akaki", "kality") -> Insufficient Data fixture
    """

    async def analyze_advertisement(self, text: str) -> AnalysisResult:
        if not text or not text.strip():
            raise InvalidAdvertisementError(
                "Your message is empty. Please send a rental advertisement."
            )

        lowered = text.lower()

        if any(token in lowered for token in ("insufficient", "akaki", "kality", "no data")):
            return self._insufficient_data_fixture()

        if any(token in lowered for token in ("partial", "sarbet")):
            return self._partial_fields_fixture()

        if any(token in lowered for token in ("good deal", "18,000", "18000", "yeka")):
            return self._good_deal_fixture()

        if any(
            token in lowered
            for token in (
                "overpriced",
                "55,000",
                "55000",
                "60,000",
                "60000",
                "80,000",
                "80000",
                "kazanchis",
            )
        ):
            return self._overpriced_fixture()

        if any(token in lowered for token in ("fair price", "bole", "25,000", "25000")):
            return self._fair_price_fixture()

        return self._insufficient_data_fixture()

    @staticmethod
    def _good_deal_fixture() -> AnalysisResult:
        return AnalysisResult(
            verdict=Verdict.GOOD_DEAL,
            property=PropertyDetails(
                property_type="Apartment",
                neighborhood="Yeka",
                city="Addis Ababa",
                bedrooms=1,
                bathrooms=1,
                furnishing_status="Semi-Furnished",
                asking_rent_etb=18000,
            ),
            market_stats=ComparableStats(
                median_rent_etb=24000,
                percentile_25_etb=21000,
                percentile_75_etb=27000,
                comparable_count=18,
                currency="ETB",
                sample_period="Illustrative mock window",
            ),
            explanation=(
                "MOCK EXAMPLE: The illustrative asking rent sits below the "
                "illustrative 25th percentile for comparable listings."
            ),
            confidence="Medium (mock fixture)",
            reliability_note=_MOCK_NOTE,
            is_mock=True,
        )

    @staticmethod
    def _fair_price_fixture() -> AnalysisResult:
        return AnalysisResult(
            verdict=Verdict.FAIR_PRICE,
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
                median_rent_etb=26000,
                percentile_25_etb=22000,
                percentile_75_etb=30000,
                comparable_count=24,
                currency="ETB",
                sample_period="Illustrative mock window",
            ),
            explanation=(
                "MOCK EXAMPLE: The illustrative asking rent falls inside the "
                "illustrative 25th–75th percentile range for similar listings."
            ),
            confidence="High (mock fixture)",
            reliability_note=_MOCK_NOTE,
            is_mock=True,
        )

    @staticmethod
    def _overpriced_fixture() -> AnalysisResult:
        return AnalysisResult(
            verdict=Verdict.OVERPRICED,
            property=PropertyDetails(
                property_type="Apartment",
                neighborhood="Kazanchis",
                city="Addis Ababa",
                bedrooms=2,
                bathrooms=2,
                furnishing_status="Furnished",
                asking_rent_etb=60000,
            ),
            market_stats=ComparableStats(
                median_rent_etb=40000,
                percentile_25_etb=34000,
                percentile_75_etb=46000,
                comparable_count=15,
                currency="ETB",
                sample_period="Illustrative mock window",
            ),
            explanation=(
                "MOCK EXAMPLE: The illustrative asking rent is well above the "
                "illustrative 75th percentile for comparable listings."
            ),
            confidence="Medium (mock fixture)",
            reliability_note=_MOCK_NOTE,
            is_mock=True,
        )

    @staticmethod
    def _partial_fields_fixture() -> AnalysisResult:
        return AnalysisResult(
            verdict=Verdict.FAIR_PRICE,
            property=PropertyDetails(
                property_type="Apartment",
                neighborhood="Sarbet",
                city="Addis Ababa",
                bedrooms=2,
                bathrooms=None,
                furnishing_status=None,
                asking_rent_etb=32000,
            ),
            market_stats=ComparableStats(
                median_rent_etb=31000,
                percentile_25_etb=None,
                percentile_75_etb=None,
                comparable_count=8,
                currency="ETB",
            ),
            explanation=(
                "MOCK EXAMPLE: Demonstrating omitted missing fields — bathrooms, "
                "furnishing status, and percentile bounds are intentionally absent."
            ),
            confidence=None,
            reliability_note=_MOCK_NOTE,
            warnings=["Mock warning: fewer than 10 illustrative listings in sample."],
            is_mock=True,
        )

    @staticmethod
    def _insufficient_data_fixture() -> AnalysisResult:
        return AnalysisResult(
            verdict=Verdict.INSUFFICIENT_DATA,
            property=PropertyDetails(
                property_type=None,
                neighborhood=None,
                city="Addis Ababa",
                bedrooms=None,
                bathrooms=None,
                furnishing_status=None,
                asking_rent_etb=None,
            ),
            market_stats=ComparableStats(
                median_rent_etb=None,
                percentile_25_etb=None,
                percentile_75_etb=None,
                comparable_count=2,
                currency="ETB",
            ),
            explanation=(
                "MOCK EXAMPLE: Not enough matching comparable listings are available "
                "to make a reliable rent comparison."
            ),
            confidence="Low (mock fixture)",
            reliability_note=_MOCK_NOTE,
            is_mock=True,
        )


class RealRentAnalysisService(RentAnalysisService):
    """HTTPX client calling the real RentScope backend API."""

    def __init__(
        self,
        base_url: str,
        *,
        endpoint: str = "/api/v1/analyze",
        timeout: float = 15.0,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._endpoint = endpoint if endpoint.startswith("/") else f"/{endpoint}"
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout),
            headers={"Accept": "application/json"},
        )

    async def analyze_advertisement(self, text: str) -> AnalysisResult:
        if not text or not text.strip():
            raise InvalidAdvertisementError(
                "Your message is empty. Please send a rental advertisement."
            )

        payload = AnalyzeRequest(text=text, channel="telegram").model_dump()

        try:
            response = await self._client.post(self._endpoint, json=payload)
        except httpx.TimeoutException as exc:
            raise BackendTimeoutError(
                "The analysis service took too long to respond."
            ) from exc
        except httpx.RequestError as exc:
            raise BackendUnavailableError(
                "Could not connect to the RentScope analysis service."
            ) from exc

        if response.status_code >= 500:
            raise BackendUnavailableError(
                f"The analysis service returned server error HTTP {response.status_code}."
            )

        if response.status_code in {400, 422}:
            detail = _extract_error_detail(response)
            raise InvalidAdvertisementError(
                detail or "The backend could not process this advertisement text."
            )

        if response.status_code < 200 or response.status_code >= 300:
            raise InvalidBackendResponseError(
                f"Unexpected HTTP status {response.status_code} from backend."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidBackendResponseError(
                "The backend returned a non-JSON response."
            ) from exc

        if not isinstance(data, dict):
            raise InvalidBackendResponseError(
                "The backend response JSON must be an object."
            )

        try:
            return AnalysisResult.model_validate(data)
        except ValidationError as exc:
            raise InvalidBackendResponseError(
                f"The backend response did not match the expected schema: {exc.errors()[0].get('msg', 'invalid field')}"
            ) from exc

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def _extract_error_detail(response: httpx.Response) -> Optional[str]:
    try:
        body = response.json()
    except ValueError:
        return None
    if isinstance(body, dict):
        detail = body.get("detail") or body.get("error") or body.get("message")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()
    return None


def create_analysis_service(settings: Settings) -> RentAnalysisService:
    """Create either the mock or real backend analysis service from settings."""
    if settings.use_mock_api:
        return MockRentAnalysisService()
    return RealRentAnalysisService(
        base_url=settings.backend_base_url,
        endpoint=settings.analyze_endpoint,
        timeout=settings.request_timeout,
    )

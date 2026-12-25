"""Domain exceptions for the RentScope Telegram bot."""


class RentScopeError(Exception):
    """Base error for RentScope bot operations."""


class InvalidAdvertisementError(RentScopeError):
    """Raised when submitted advertisement text is empty or unusable."""


class BackendUnavailableError(RentScopeError):
    """Raised when the analysis backend cannot be reached or returns 5xx."""


class BackendTimeoutError(RentScopeError):
    """Raised when an analysis request exceeds the configured timeout."""


class InvalidBackendResponseError(RentScopeError):
    """Raised when the backend returns malformed or unexpected data."""

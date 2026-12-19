"""Errors raised by the PlotWeaver client.

Every error from the API is a subclass of :class:`APIError` and carries the HTTP
status, the API's ``detail.code`` (when it sends one), a readable message and the
``X-Request-ID`` to quote when contacting support.
"""

from __future__ import annotations

from typing import Any, Optional

__all__ = [
    "PlotWeaverError",
    "APIConnectionError",
    "APITimeoutError",
    "APIError",
    "BadRequestError",
    "AuthenticationError",
    "PaymentRequiredError",
    "PermissionDeniedError",
    "NotFoundError",
    "RequestTooLargeError",
    "UnprocessableEntityError",
    "RateLimitError",
    "InternalServerError",
    "RealtimeError",
]


class PlotWeaverError(Exception):
    """Base class for every error this library raises."""


class APIConnectionError(PlotWeaverError):
    """The request never got an answer (network error, DNS, connection reset)."""


class APITimeoutError(APIConnectionError):
    """The request took longer than the client timeout."""


class APIError(PlotWeaverError):
    """The API answered with an error status."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        code: Optional[str] = None,
        request_id: Optional[str] = None,
        retry_after: Optional[float] = None,
        body: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.request_id = request_id
        self.retry_after = retry_after
        self.body = body

    def __str__(self) -> str:
        parts = [f"{self.status_code}"]
        if self.code:
            parts.append(self.code)
        text = f"[{' '.join(parts)}] {self.message}"
        if self.request_id:
            text += f" (request id {self.request_id})"
        return text


class BadRequestError(APIError):
    """400: the request was invalid (unsupported language, unknown voice, text too long)."""


class AuthenticationError(APIError):
    """401: the API key is missing, invalid, revoked or expired."""


class PaymentRequiredError(APIError):
    """402: ``billing_setup_required`` or ``payment_overdue``. Choose a plan or update the card under Billing."""


class PermissionDeniedError(APIError):
    """403: ``service_not_enabled``, ``access_expired``, ``account_suspended`` or ``password_change_required``."""


class NotFoundError(APIError):
    """404: the voice, job or resource does not exist."""


class RequestTooLargeError(APIError):
    """413: the upload is too large."""


class UnprocessableEntityError(APIError):
    """422: the body failed validation, or a document could not be read."""


class RateLimitError(APIError):
    """429: ``rate_limit_exceeded``, ``usage_limit_reached`` or the engine is at capacity.

    ``retry_after`` holds the seconds the API asked you to wait, when it sent one.
    """


class InternalServerError(APIError):
    """5xx: the model engine failed or is busy. Safe to retry with backoff."""


class RealtimeError(PlotWeaverError):
    """The real-time transcription stream stopped with an ``error`` event.

    ``status`` follows the HTTP codes: 408 (nothing sent for 30 s), 413 (30 minutes reached),
    502 / 504 (speech to text dropped: reconnect and resend the audio after the last final),
    401 / 402 / 403 / 429 (refused). ``retry_after`` is set on 429.
    """

    def __init__(self, message: str, *, status: Optional[int] = None, retry_after: Optional[float] = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.retry_after = retry_after

    @property
    def reconnectable(self) -> bool:
        """True when opening a new stream and carrying on is the right response."""
        return self.status in (408, 413, 429, 502, 504)

    def __str__(self) -> str:
        return f"[{self.status}] {self.message}" if self.status else self.message


_BY_STATUS = {
    400: BadRequestError,
    401: AuthenticationError,
    402: PaymentRequiredError,
    403: PermissionDeniedError,
    404: NotFoundError,
    413: RequestTooLargeError,
    422: UnprocessableEntityError,
    429: RateLimitError,
}


def error_for(status_code: int, body: Any, headers: Any) -> APIError:
    """Build the right error from a response's status, JSON body and headers."""
    detail = body.get("detail") if isinstance(body, dict) else body
    code: Optional[str] = None
    message: str
    if isinstance(detail, dict):
        code = detail.get("code")
        message = str(detail.get("message") or detail.get("detail") or code or "Request failed")
    elif isinstance(detail, list):  # FastAPI validation errors
        bits = []
        for item in detail:
            if isinstance(item, dict):
                loc = ".".join(str(p) for p in item.get("loc", []) if p != "body")
                bits.append(f"{loc}: {item.get('msg')}" if loc else str(item.get("msg")))
        message = "; ".join(bits) or "Validation failed"
    elif detail:
        message = str(detail)
    else:
        message = f"HTTP {status_code}"
    retry_after = None
    raw = headers.get("retry-after") if headers is not None else None
    if raw:
        try:
            retry_after = float(raw)
        except ValueError:
            retry_after = None
    request_id = headers.get("x-request-id") if headers is not None else None
    cls = _BY_STATUS.get(status_code) or (InternalServerError if status_code >= 500 else APIError)
    return cls(message, status_code=status_code, code=code, request_id=request_id, retry_after=retry_after, body=body)

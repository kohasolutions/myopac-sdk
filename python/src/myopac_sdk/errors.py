"""Everything this package raises on purpose is a KohaError."""

from __future__ import annotations


class KohaError(Exception):
    """The base of every error of this package."""


class ConfigurationError(KohaError):
    """The client was set up wrongly: no key, or an address that is not https."""


class ConnectionFailedError(KohaError):
    """No answer came: the network failed."""


class RequestTimeoutError(ConnectionFailedError):
    """No answer came in time."""


class MultipleResultsError(KohaError):
    """`find` met more than one record. Narrow the filters, or use `list`."""


class WebhookVerificationError(KohaError):
    """A webhook that must not be trusted. Answer it with 400."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"Webhook refused: {reason}.")
        #: `missing`, `malformed`, `stale` or `mismatch`.
        self.reason = reason


class ApiError(KohaError):
    """The server answered, and the answer was no."""

    def __init__(
        self,
        message: str,
        *,
        status: int,
        code: str,
        request_id: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        request = f", request {request_id}" if request_id else ""
        super().__init__(f"{message} ({status} {code}{request})")
        self.status = status
        #: The server's own word for it, such as `invalid_parameter`.
        self.code = code
        #: Quote this when you ask the library's support about the call.
        self.request_id = request_id
        #: Seconds the server asked you to wait, on RateLimitError.
        self.retry_after = retry_after


class BadRequestError(ApiError):
    """400: a filter, an order or a value the server does not take."""


class AuthenticationError(ApiError):
    """401: the key is wrong, expired or revoked."""


class PermissionDeniedError(ApiError):
    """403: the key was not given this permission."""


class NotFoundError(ApiError):
    """404: no such record in this library."""


class RateLimitError(ApiError):
    """429, after the retries: wait `retry_after` seconds."""


class ServerError(ApiError):
    """5xx, after the retries."""


class SignInRefusedError(ApiError):
    """The password check: this account may not sign in now.

    `code` says why: `account_locked`, `password_expired` or `sign_in_refused`.
    """


_BY_STATUS: dict[int, type[ApiError]] = {
    400: BadRequestError,
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    429: RateLimitError,
}
_SIGN_IN_REFUSALS = frozenset({"account_locked", "password_expired", "sign_in_refused"})


def api_error(
    message: str,
    *,
    status: int,
    code: str,
    request_id: str | None,
    retry_after: float | None = None,
) -> ApiError:
    kind = _BY_STATUS.get(status, ServerError if status >= 500 else ApiError)
    if code in _SIGN_IN_REFUSALS:
        kind = SignInRefusedError
    return kind(message, status=status, code=code, request_id=request_id, retry_after=retry_after)

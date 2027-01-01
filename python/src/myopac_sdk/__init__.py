"""The official Python SDK for the Koha Cloud REST API."""

from . import models
from ._client import AsyncClient, Client
from ._config import RequestEvent
from ._pager import AsyncPager, Page, Pager
from ._version import VERSION as __version__
from .errors import (
    ApiError,
    AuthenticationError,
    BadRequestError,
    ConfigurationError,
    ConnectionFailedError,
    KohaError,
    MultipleResultsError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    RequestTimeoutError,
    ServerError,
    SignInRefusedError,
    WebhookVerificationError,
)
from .webhooks import WebhookEvent, sign_webhook, verify_webhook

__all__ = [
    "ApiError",
    "AsyncClient",
    "AsyncPager",
    "AuthenticationError",
    "BadRequestError",
    "Client",
    "ConfigurationError",
    "ConnectionFailedError",
    "KohaError",
    "MultipleResultsError",
    "NotFoundError",
    "Page",
    "Pager",
    "PermissionDeniedError",
    "RateLimitError",
    "RequestEvent",
    "RequestTimeoutError",
    "ServerError",
    "SignInRefusedError",
    "WebhookEvent",
    "WebhookVerificationError",
    "__version__",
    "models",
    "sign_webhook",
    "verify_webhook",
]

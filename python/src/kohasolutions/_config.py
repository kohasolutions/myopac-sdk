"""What the plain and the async client share: settings, and reading a question and an answer."""

from __future__ import annotations

import os
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from ._version import VERSION
from .errors import (
    ApiError,
    ConfigurationError,
    ConnectionFailedError,
    KohaError,
    RequestTimeoutError,
    api_error,
)

RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
TOKEN_EARLY = 60.0
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass(frozen=True)
class RequestEvent:
    """One attempt, for your log. It never holds a secret, a filter or a record."""

    method: str
    #: The path only. Filters can hold card numbers, so they are left out.
    path: str
    attempt: int
    status: int | None
    duration: float
    request_id: str | None


@dataclass(frozen=True)
class Settings:
    base_url: str
    client_id: str
    client_secret: str = field(repr=False)
    timeout: float
    max_retries: int
    max_retry_wait: float
    on_request: Callable[[RequestEvent], None] | None


@dataclass(frozen=True)
class Token:
    value: str = field(repr=False)
    renew_at: float

    def is_fresh(self) -> bool:
        return time.monotonic() < self.renew_at


def read_settings(
    base_url: str | None,
    client_id: str | None,
    client_secret: str | None,
    timeout: float,
    max_retries: int,
    max_retry_wait: float,
    on_request: Callable[[RequestEvent], None] | None,
) -> Settings:
    url = base_url or os.environ.get("KOHASOLUTIONS_BASE_URL")
    key = client_id or os.environ.get("KOHASOLUTIONS_CLIENT_ID")
    secret = client_secret or os.environ.get("KOHASOLUTIONS_CLIENT_SECRET")
    if not url:
        raise ConfigurationError("Give base_url, or set KOHASOLUTIONS_BASE_URL.")
    if not key or not secret:
        raise ConfigurationError(
            "Give client_id and client_secret, or set KOHASOLUTIONS_CLIENT_ID and "
            "KOHASOLUTIONS_CLIENT_SECRET."
        )
    return Settings(
        base_url=read_base_url(url),
        client_id=key,
        client_secret=secret,
        timeout=timeout,
        max_retries=max_retries,
        max_retry_wait=max_retry_wait,
        on_request=on_request,
    )


def read_base_url(raw: str) -> str:
    parts = urlsplit(raw)
    host = parts.hostname
    if parts.scheme not in ("http", "https") or not host:
        raise ConfigurationError("base_url is not an address. Example: https://library.example.org")
    if parts.scheme == "http" and host not in _LOCAL_HOSTS and not host.endswith(".localhost"):
        raise ConfigurationError(
            "base_url must start with https:// so that the key and the records are not sent "
            "in the open."
        )
    if parts.username or parts.password:
        raise ConfigurationError("base_url must not hold a user name or a password.")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/').removesuffix('/api/v1')}"


def base_headers() -> dict[str, str]:
    return {"accept": "application/json", "user-agent": f"kohasolutions-python/{VERSION}"}


def query_params(filters: Mapping[str, object]) -> dict[str, str]:
    """Filters that were given, as text. None means "not given"."""
    out: dict[str, str] = {}
    for name, value in filters.items():
        if value is None:
            continue
        if isinstance(value, bool):
            out[name] = "true" if value else "false"
        elif isinstance(value, datetime):
            if value.tzinfo is None:
                raise KohaError(
                    f"{name} has no time zone. Use datetime.now(timezone.utc), or .astimezone()."
                )
            out[name] = value.isoformat()
        else:
            out[name] = str(value)
    return out


def read_answer(res: httpx.Response) -> Any:
    request_id = res.headers.get("x-request-id")
    try:
        body: Any = res.json()
    except ValueError:
        body = None
    if res.is_success and body is not None:
        return body
    if res.status_code < 400:
        raise api_error(
            "The answer did not come from the API. Is base_url the address of the library's "
            "system?",
            status=res.status_code,
            code="unexpected_answer",
            request_id=request_id,
        )
    message, code = _reason(body)
    raise api_error(
        message,
        status=res.status_code,
        code=code,
        request_id=request_id,
        retry_after=_seconds(res.headers.get("retry-after")),
    )


# Ordinary Koha answers its password check in words only (Koha/REST/V1/Auth/Password.pm).
_KOHA_CODES = {"Validation failed": "validation_failed", "Password expired": "password_expired"}


def _reason(body: object) -> tuple[str, str]:
    """The server's message and its code."""
    if isinstance(body, dict):
        message = str(body.get("error") or "The server gave no reason")
        return message, str(body.get("error_code") or _KOHA_CODES.get(message, "unknown"))
    if isinstance(body, list):
        # Ordinary Koha: [{"message": "Malformed query string", "path": "/query/updated_since"}]
        parts = [f"{e.get('message')}: {e.get('path')}" for e in body if isinstance(e, dict)]
        if parts:
            return "; ".join(parts), "invalid_parameter"
    return "The server gave no reason", "unknown"


def _seconds(value: str | None) -> float | None:
    try:
        return max(0.0, float(value)) if value is not None else None
    except ValueError:
        return None


def no_answer(err: httpx.TransportError, settings: Settings) -> ConnectionFailedError:
    if isinstance(err, httpx.TimeoutException):
        return RequestTimeoutError(
            f"No answer within {settings.timeout} seconds from {settings.base_url}."
        )
    return ConnectionFailedError(f"Could not reach {settings.base_url}.")


def retry_wait(err: KohaError, attempt: int, retries: int, settings: Settings) -> float | None:
    """Seconds to wait before the next try; None when there is none."""
    asked: float | None = None
    if isinstance(err, ApiError):
        if err.status not in RETRY_STATUS:
            return None
        asked = err.retry_after
    elif not isinstance(err, ConnectionFailedError):
        return None
    if attempt >= retries or (asked is not None and asked > settings.max_retry_wait):
        return None
    if asked is not None:
        return asked
    return min(8.0, 0.5 * 2.0**attempt) * random.uniform(0.75, 1.0)


def token_form(settings: Settings) -> dict[str, str]:
    return {
        "grant_type": "client_credentials",
        "client_id": settings.client_id,
        "client_secret": settings.client_secret,
    }


def read_token(body: Any) -> Token:
    value = body.get("access_token") if isinstance(body, dict) else None
    if not isinstance(value, str):
        raise KohaError(
            "The server gave no access token. Is base_url the address of the library's system?"
        )
    life = float(body.get("expires_in") or 0)
    return Token(value=value, renew_at=time.monotonic() + max(life - TOKEN_EARLY, life / 2))


def report(
    settings: Settings,
    method: str,
    path: str,
    attempt: int,
    started: float,
    res: httpx.Response | None,
) -> None:
    if settings.on_request is None:
        return
    settings.on_request(
        RequestEvent(
            method=method,
            path=f"/api/v1/{path}",
            attempt=attempt,
            status=res.status_code if res is not None else None,
            duration=time.monotonic() - started,
            request_id=res.headers.get("x-request-id") if res is not None else None,
        )
    )

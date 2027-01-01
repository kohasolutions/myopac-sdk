"""Checking a webhook sent by the library's system."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ._model import Model
from .errors import KohaError, WebhookVerificationError


@dataclass(frozen=True, kw_only=True)
class WebhookEvent(Model):
    """One event. `data` holds ids, not records: read the record with the client."""

    #: The same for every delivery of one event. Keep the ids you handled, and skip a repeat.
    id: str
    #: `loan.checked_out`, `loan.checked_in`, `hold.waiting`, `patron.created`,
    #: `patron.updated` or `webhook.test`; a later server may add more.
    type: str
    api_version: str
    created_at: datetime
    library_id: int
    data: Mapping[str, Any]


def verify_webhook(
    body: bytes | str, signature: str | None, secret: str, *, tolerance: float = 300
) -> WebhookEvent:
    """Check that a webhook is genuine, and read it. Raises WebhookVerificationError.

    body: the request body exactly as it arrived, before any JSON parser.
    signature: the `X-MyOPAC-Signature` header.
    tolerance: seconds by which the two clocks may differ.
    """
    if not signature:
        raise WebhookVerificationError("missing")
    timestamp: int | None = None
    given: list[str] = []
    for part in signature.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t" and value.isascii() and value.isdigit() and len(value) <= 12:
            timestamp = int(value)
        elif key == "v1":
            given.append(value)
    if timestamp is None or not given:
        raise WebhookVerificationError("malformed")
    if abs(time.time() - timestamp) > tolerance:
        raise WebhookVerificationError("stale")
    raw = body.encode() if isinstance(body, str) else body
    expected = _sign(raw, secret, timestamp).encode()
    # While a secret is being replaced, both the old and the new one sign.
    if not any(hmac.compare_digest(value.encode(), expected) for value in given):
        raise WebhookVerificationError("mismatch")
    try:
        return WebhookEvent.from_api(json.loads(raw))
    except (ValueError, KohaError) as err:
        raise WebhookVerificationError("malformed") from err


def sign_webhook(body: bytes | str, secret: str, timestamp: int | None = None) -> str:
    """A signature header for your own tests."""
    at = int(time.time()) if timestamp is None else timestamp
    raw = body.encode() if isinstance(body, str) else body
    return f"t={at},v1={_sign(raw, secret, at)}"


def _sign(body: bytes, secret: str, timestamp: int) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()

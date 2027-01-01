from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Mapping
from typing import Any

import httpx

from ._config import (
    Settings,
    Token,
    base_headers,
    no_answer,
    read_answer,
    read_token,
    report,
    retry_wait,
    token_form,
)
from .errors import AuthenticationError, KohaError

Answer = tuple[Any, httpx.Headers]


class SyncTransport:
    def __init__(self, settings: Settings, http_client: httpx.Client | None) -> None:
        self._settings = settings
        self._http = http_client or httpx.Client()
        self._owns_http = http_client is None
        self._token: Token | None = None
        self._lock = threading.Lock()

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def get(self, path: str, params: Mapping[str, str] | None = None) -> Answer:
        """A read: tried again after a lost connection, 429 or 5xx."""
        return self._authorised("GET", path, self._settings.max_retries, params=params)

    def post(self, path: str, json: object) -> Answer:
        """Sent once. Trying a password again by itself could lock the patron out."""
        return self._authorised("POST", path, 0, json=json)

    def _authorised(self, method: str, path: str, retries: int, **parts: Any) -> Answer:
        token = self._access_token()
        try:
            return self._send(method, path, retries, token=token.value, **parts)
        except AuthenticationError:
            # The token was ended early. One new token, one more try. A 401 did nothing there.
            with self._lock:
                if self._token is token:
                    self._token = None
        return self._send(method, path, retries, token=self._access_token().value, **parts)

    def _access_token(self) -> Token:
        with self._lock:
            if self._token is None or not self._token.is_fresh():
                body, _ = self._send(
                    "POST",
                    "oauth/token",
                    self._settings.max_retries,
                    data=token_form(self._settings),
                )
                self._token = read_token(body)
            return self._token

    def _send(
        self, method: str, path: str, retries: int, *, token: str | None = None, **parts: Any
    ) -> Answer:
        attempt = 0
        while True:
            try:
                return self._once(method, path, attempt, token, parts)
            except KohaError as err:
                wait = retry_wait(err, attempt, retries, self._settings)
                if wait is None:
                    raise
            time.sleep(wait)
            attempt += 1

    def _once(
        self, method: str, path: str, attempt: int, token: str | None, parts: dict[str, Any]
    ) -> Answer:
        headers = base_headers()
        if token is not None:
            headers["authorization"] = f"Bearer {token}"
        started = time.monotonic()
        res: httpx.Response | None = None
        try:
            # A redirect is not followed: it would carry the token to an address nobody chose.
            res = self._http.request(
                method,
                f"{self._settings.base_url}/api/v1/{path}",
                headers=headers,
                timeout=self._settings.timeout,
                follow_redirects=False,
                **parts,
            )
            return read_answer(res), res.headers
        except httpx.TransportError as err:
            raise no_answer(err, self._settings) from err
        finally:
            report(self._settings, method, path, attempt, started, res)


class AsyncTransport:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None) -> None:
        self._settings = settings
        self._http = http_client or httpx.AsyncClient()
        self._owns_http = http_client is None
        self._token: Token | None = None
        self._lock = asyncio.Lock()

    async def close(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def get(self, path: str, params: Mapping[str, str] | None = None) -> Answer:
        return await self._authorised("GET", path, self._settings.max_retries, params=params)

    async def post(self, path: str, json: object) -> Answer:
        return await self._authorised("POST", path, 0, json=json)

    async def _authorised(self, method: str, path: str, retries: int, **parts: Any) -> Answer:
        token = await self._access_token()
        try:
            return await self._send(method, path, retries, token=token.value, **parts)
        except AuthenticationError:
            async with self._lock:
                if self._token is token:
                    self._token = None
        token = await self._access_token()
        return await self._send(method, path, retries, token=token.value, **parts)

    async def _access_token(self) -> Token:
        async with self._lock:
            if self._token is None or not self._token.is_fresh():
                body, _ = await self._send(
                    "POST",
                    "oauth/token",
                    self._settings.max_retries,
                    data=token_form(self._settings),
                )
                self._token = read_token(body)
            return self._token

    async def _send(
        self, method: str, path: str, retries: int, *, token: str | None = None, **parts: Any
    ) -> Answer:
        attempt = 0
        while True:
            try:
                return await self._once(method, path, attempt, token, parts)
            except KohaError as err:
                wait = retry_wait(err, attempt, retries, self._settings)
                if wait is None:
                    raise
            await asyncio.sleep(wait)
            attempt += 1

    async def _once(
        self, method: str, path: str, attempt: int, token: str | None, parts: dict[str, Any]
    ) -> Answer:
        headers = base_headers()
        if token is not None:
            headers["authorization"] = f"Bearer {token}"
        started = time.monotonic()
        res: httpx.Response | None = None
        try:
            res = await self._http.request(
                method,
                f"{self._settings.base_url}/api/v1/{path}",
                headers=headers,
                timeout=self._settings.timeout,
                follow_redirects=False,
                **parts,
            )
            return read_answer(res), res.headers
        except httpx.TransportError as err:
            raise no_answer(err, self._settings) from err
        finally:
            report(self._settings, method, path, attempt, started, res)

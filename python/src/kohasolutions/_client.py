"""The two clients: `Client`, and `AsyncClient` for asyncio programs."""

from __future__ import annotations

from collections.abc import Callable
from types import TracebackType

import httpx

from . import _resources as r
from ._config import RequestEvent, read_settings
from ._transport import AsyncTransport, SyncTransport


class Client:
    """One library's records. Make one client and keep it: it holds the token and renews it.

    base_url: the address of the library's system, such as "https://library.example.org".
    timeout: seconds to wait for one answer.
    max_retries: extra tries of a read after a lost connection, 429 or 5xx.
    max_retry_wait: the longest wait the server may ask for before the call fails instead.
    http_client: your own httpx client, for a proxy or a test. You close it yourself.
    on_request: called after each attempt, for your log.

    The first three can come from KOHASOLUTIONS_BASE_URL, KOHASOLUTIONS_CLIENT_ID and
    KOHASOLUTIONS_CLIENT_SECRET.
    """

    def __init__(
        self,
        base_url: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        *,
        timeout: float = 30.0,
        max_retries: int = 2,
        max_retry_wait: float = 60.0,
        http_client: httpx.Client | None = None,
        on_request: Callable[[RequestEvent], None] | None = None,
    ) -> None:
        settings = read_settings(
            base_url, client_id, client_secret, timeout, max_retries, max_retry_wait, on_request
        )
        self._base_url = settings.base_url
        transport = SyncTransport(settings, http_client)
        self._transport = transport
        self.patrons = r.PatronResource(transport)
        self.biblios = r.BiblioResource(transport)
        self.items = r.ItemResource(transport)
        self.checkouts = r.CheckoutResource(transport)
        self.holds = r.HoldResource(transport)
        #: The branches. Koha calls a branch a library.
        self.libraries = r.LibraryResource(transport)
        self.item_types = r.ItemTypeResource(transport)
        self.patron_categories = r.PatronCategoryResource(transport)
        self.authorised_values = r.AuthorisedValueResource(transport)
        self.circulation_rules = r.CirculationRuleResource(transport)

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> Client:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"Client({self._base_url!r})"


class AsyncClient:
    """One library's records. Make one client and keep it: it holds the token and renews it.

    base_url: the address of the library's system, such as "https://library.example.org".
    timeout: seconds to wait for one answer.
    max_retries: extra tries of a read after a lost connection, 429 or 5xx.
    max_retry_wait: the longest wait the server may ask for before the call fails instead.
    http_client: your own httpx client, for a proxy or a test. You close it yourself.
    on_request: called after each attempt, for your log.

    The first three can come from KOHASOLUTIONS_BASE_URL, KOHASOLUTIONS_CLIENT_ID and
    KOHASOLUTIONS_CLIENT_SECRET.
    """

    def __init__(
        self,
        base_url: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        *,
        timeout: float = 30.0,
        max_retries: int = 2,
        max_retry_wait: float = 60.0,
        http_client: httpx.AsyncClient | None = None,
        on_request: Callable[[RequestEvent], None] | None = None,
    ) -> None:
        settings = read_settings(
            base_url, client_id, client_secret, timeout, max_retries, max_retry_wait, on_request
        )
        self._base_url = settings.base_url
        transport = AsyncTransport(settings, http_client)
        self._transport = transport
        self.patrons = r.AsyncPatronResource(transport)
        self.biblios = r.AsyncBiblioResource(transport)
        self.items = r.AsyncItemResource(transport)
        self.checkouts = r.AsyncCheckoutResource(transport)
        self.holds = r.AsyncHoldResource(transport)
        #: The branches. Koha calls a branch a library.
        self.libraries = r.AsyncLibraryResource(transport)
        self.item_types = r.AsyncItemTypeResource(transport)
        self.patron_categories = r.AsyncPatronCategoryResource(transport)
        self.authorised_values = r.AsyncAuthorisedValueResource(transport)
        self.circulation_rules = r.AsyncCirculationRuleResource(transport)

    async def close(self) -> None:
        await self._transport.close()

    async def __aenter__(self) -> AsyncClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    def __repr__(self) -> str:
        return f"AsyncClient({self._base_url!r})"

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

import httpx

from ._model import Model
from ._transport import AsyncTransport, SyncTransport
from .errors import KohaError

T = TypeVar("T", bound=Model)


@dataclass(frozen=True)
class Page(Generic[T]):
    items: list[T]
    #: Counted from 1.
    number: int
    #: Records in all pages. None where the server does not say (the biblios of ordinary Koha).
    total: int | None


def _params(params: Mapping[str, str], number: int, per_page: int) -> dict[str, str]:
    return {**params, "_page": str(number), "_per_page": str(per_page)}


def _read_page(body: Any, headers: httpx.Headers, model: type[T], number: int) -> Page[T]:
    total = headers.get("x-total-count")
    if not isinstance(body, list) or not (total is None or total.isdigit()):
        raise KohaError("The server did not answer with a list.")
    items = [model.from_api(row) for row in body]
    return Page(items, number, None if total is None else int(total))


def _is_last(page: Page[T], per_page: int) -> bool:
    if not page.items:
        return True
    if page.total is None:
        return len(page.items) != per_page
    return page.number * per_page >= page.total


def _known(total: int | None) -> int:
    if total is None:
        raise KohaError("This server does not say how many records match. Go through the list.")
    return total


class Pager(Generic[T]):
    """A list that fetches its pages as you go: `for patron in client.patrons.list():`"""

    def __init__(
        self,
        transport: SyncTransport,
        path: str,
        model: type[T],
        params: Mapping[str, str],
        per_page: int,
    ) -> None:
        self._transport = transport
        self._path = path
        self._model = model
        self._params = params
        self._per_page = per_page

    def page(self, number: int = 1) -> Page[T]:
        """One page, counted from 1."""
        return self._fetch(number, self._per_page)

    def count(self) -> int:
        """How many records match, without fetching them."""
        return _known(self._fetch(1, 1).total)

    def pages(self) -> Iterator[Page[T]]:
        number = 1
        while True:
            page = self.page(number)
            if page.items:
                yield page
            if _is_last(page, self._per_page):
                return
            number += 1

    def __iter__(self) -> Iterator[T]:
        for page in self.pages():
            yield from page.items

    def _fetch(self, number: int, per_page: int) -> Page[T]:
        body, headers = self._transport.get(self._path, _params(self._params, number, per_page))
        return _read_page(body, headers, self._model, number)


class AsyncPager(Generic[T]):
    """A list that fetches its pages as you go: `async for patron in client.patrons.list():`"""

    def __init__(
        self,
        transport: AsyncTransport,
        path: str,
        model: type[T],
        params: Mapping[str, str],
        per_page: int,
    ) -> None:
        self._transport = transport
        self._path = path
        self._model = model
        self._params = params
        self._per_page = per_page

    async def page(self, number: int = 1) -> Page[T]:
        """One page, counted from 1."""
        return await self._fetch(number, self._per_page)

    async def count(self) -> int:
        """How many records match, without fetching them."""
        return _known((await self._fetch(1, 1)).total)

    async def pages(self) -> AsyncIterator[Page[T]]:
        number = 1
        while True:
            page = await self.page(number)
            if page.items:
                yield page
            if _is_last(page, self._per_page):
                return
            number += 1

    async def __aiter__(self) -> AsyncIterator[T]:
        async for page in self.pages():
            for item in page.items:
                yield item

    async def _fetch(self, number: int, per_page: int) -> Page[T]:
        params = _params(self._params, number, per_page)
        body, headers = await self._transport.get(self._path, params)
        return _read_page(body, headers, self._model, number)

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, TypeVar
from urllib.parse import quote

from . import models
from ._config import query_params
from ._model import Model
from ._pager import AsyncPager, Page, Pager
from ._transport import AsyncTransport, SyncTransport
from .errors import BadRequestError, KohaError, MultipleResultsError

Match = Literal["exact", "contains", "starts_with", "ends_with"]
T = TypeVar("T", bound=Model)

_PASSWORD_PATH = "auth/password/validation"


def _list_params(
    filters: Mapping[str, object], match: str | None, order_by: str | None = None
) -> dict[str, str]:
    # Always said: ordinary Koha would otherwise read "12" as "contains 12",
    # and find the wrong patron.
    return query_params({**filters, "_match": match or "exact", "_order_by": order_by})


def _need_filter(filters: Mapping[str, object]) -> None:
    if all(value is None for value in filters.values()):
        raise KohaError("find needs at least one filter that is not None.")


def _only(page: Page[T]) -> T | None:
    if len(page.items) > 1:
        raise MultipleResultsError(
            f"{page.total or 'Several'} records match. Narrow the filters, or use list()."
        )
    return page.items[0] if page.items else None


def _id_path(path: str, record_id: int | str) -> str:
    text = str(record_id)
    if text in ("", ".", ".."):
        raise KohaError("The id is empty.")
    return f"{path}/{quote(text, safe='')}"


class SyncResource:
    def __init__(self, transport: SyncTransport) -> None:
        self._transport = transport

    def _pager(
        self,
        path: str,
        model: type[T],
        filters: Mapping[str, object],
        *,
        match: str | None,
        order_by: str | None,
        per_page: int,
    ) -> Pager[T]:
        params = _list_params(filters, match, order_by)
        return Pager(self._transport, path, model, params, per_page)

    def _single(
        self, path: str, model: type[T], filters: Mapping[str, object], *, match: str | None
    ) -> T | None:
        _need_filter(filters)
        return _only(Pager(self._transport, path, model, _list_params(filters, match), 2).page())

    def _one(self, path: str, record_id: int | str, model: type[T]) -> T:
        return self._read(_id_path(path, record_id), model)

    def _read(self, path: str, model: type[T]) -> T:
        body, _ = self._transport.get(path)
        return model.from_api(body)

    def _check_password(self, identifier: str, password: str) -> models.PasswordValidation | None:
        if not identifier.strip() or not password:
            return None
        try:
            body, _ = self._transport.post(
                _PASSWORD_PATH, {"identifier": identifier, "password": password}
            )
        except BadRequestError as err:
            if err.code == "validation_failed":
                return None
            raise
        return models.PasswordValidation.from_api(body)


class AsyncResource:
    def __init__(self, transport: AsyncTransport) -> None:
        self._transport = transport

    def _pager(
        self,
        path: str,
        model: type[T],
        filters: Mapping[str, object],
        *,
        match: str | None,
        order_by: str | None,
        per_page: int,
    ) -> AsyncPager[T]:
        params = _list_params(filters, match, order_by)
        return AsyncPager(self._transport, path, model, params, per_page)

    async def _single(
        self, path: str, model: type[T], filters: Mapping[str, object], *, match: str | None
    ) -> T | None:
        _need_filter(filters)
        pager = AsyncPager(self._transport, path, model, _list_params(filters, match), 2)
        return _only(await pager.page())

    async def _one(self, path: str, record_id: int | str, model: type[T]) -> T:
        return await self._read(_id_path(path, record_id), model)

    async def _read(self, path: str, model: type[T]) -> T:
        body, _ = await self._transport.get(path)
        return model.from_api(body)

    async def _check_password(
        self, identifier: str, password: str
    ) -> models.PasswordValidation | None:
        if not identifier.strip() or not password:
            return None
        try:
            body, _ = await self._transport.post(
                _PASSWORD_PATH, {"identifier": identifier, "password": password}
            )
        except BadRequestError as err:
            if err.code == "validation_failed":
                return None
            raise
        return models.PasswordValidation.from_api(body)

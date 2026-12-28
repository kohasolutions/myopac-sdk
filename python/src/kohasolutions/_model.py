from __future__ import annotations

import types
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from datetime import date, datetime
from typing import Any, TypeVar, Union, get_args, get_origin, get_type_hints

from .errors import KohaError

M = TypeVar("M", bound="Model")


@dataclass(frozen=True, kw_only=True)
class Model:
    """One record. `raw` is the answer as it arrived, with any field newer than this package."""

    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls: type[M], data: object) -> M:
        if not isinstance(data, Mapping):
            raise KohaError(f"The server did not answer with a {cls.__name__} record.")
        values: dict[str, Any] = {}
        for name, hint, required in _shape(cls):
            if name in data:
                values[name] = _read(hint, data[name], f"{cls.__name__}.{name}")
            elif required:
                raise KohaError(f"The server's {cls.__name__} record has no {name}.")
        return cls(raw=data, **values)


_SHAPES: dict[type[Model], tuple[tuple[str, Any, bool], ...]] = {}


def _shape(cls: type[Model]) -> tuple[tuple[str, Any, bool], ...]:
    """Name, type and "must be there" of each field, worked out once per class."""
    if cls not in _SHAPES:
        _SHAPES[cls] = _read_shape(cls)
    return _SHAPES[cls]


def _read_shape(cls: type[Model]) -> tuple[tuple[str, Any, bool], ...]:
    hints = get_type_hints(cls)
    # A generated optional field defaults to None; a required one has no default.
    return tuple(
        (f.name, hints[f.name], f.default is not None) for f in fields(cls) if f.name != "raw"
    )


def _read(hint: Any, value: Any, where: str) -> Any:
    if value is None:
        return None
    if get_origin(hint) in (Union, types.UnionType):
        hint = next(a for a in get_args(hint) if a is not type(None))
    if get_origin(hint) is list:
        (item,) = get_args(hint)
        if not isinstance(value, list):
            raise KohaError(f"{where} is not a list.")
        return [_read(item, v, where) for v in value]
    try:
        if hint is datetime:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        if hint is date:
            return date.fromisoformat(value)
        if hint is float:
            return float(value)
    except (AttributeError, TypeError, ValueError) as err:
        raise KohaError(f"{where} could not be read.") from err
    if isinstance(hint, type) and issubclass(hint, Model):
        return hint.from_api(value)
    return value

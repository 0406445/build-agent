"""引擎注册表。"""

from __future__ import annotations

from collections.abc import Callable

from app.engines.base import Engine

_REGISTRY: dict[str, type[Engine]] = {}


def register_engine(name: str) -> Callable[[type[Engine]], type[Engine]]:
    def decorator(cls: type[Engine]) -> type[Engine]:
        cls.name = name
        _REGISTRY[name] = cls
        return cls

    return decorator


def get_engine(name: str, **kwargs: object) -> Engine:
    try:
        return _REGISTRY[name](**kwargs)
    except KeyError as exc:
        raise KeyError(f"unknown engine: {name}") from exc


def list_engines() -> list[type[Engine]]:
    return list(_REGISTRY.values())

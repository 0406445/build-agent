"""Engine 包。导入具体适配器以完成注册。"""

from __future__ import annotations

from app.engines.base import Capability, Engine, EngineConfig, Health, Hit, IndexStats
from app.engines.registry import get_engine, list_engines, register_engine

from app.engines import adapters  # noqa: E402,F401  注册内置引擎

__all__ = [
    "Capability",
    "Engine",
    "EngineConfig",
    "Health",
    "Hit",
    "IndexStats",
    "get_engine",
    "list_engines",
    "register_engine",
]

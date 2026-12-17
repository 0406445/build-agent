"""引擎实现包；新增适配器后在此导入以注册。"""

from __future__ import annotations

from app.engines.adapters import (  # noqa: F401
    es_bm25,
    graphrag,
    pageindex,
    pg_bm25,
    pg_vector,
    sag2,
)

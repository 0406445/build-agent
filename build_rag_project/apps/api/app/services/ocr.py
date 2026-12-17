"""可选 OCR（rapidocr-onnxruntime）。

模型 / 依赖缺失时静默降级：`is_available()` 返回 False，调用方保留原文本并标记
`ocr_used=false`。所有 import 都延迟到首次使用，避免拖慢 API 启动。
"""

from __future__ import annotations

import importlib.util
import io
import threading
from typing import Any

_ENGINE: Any = None
_ENGINE_LOCK = threading.Lock()
_ENGINE_FAILED = False


def is_available() -> bool:
    """依赖是否安装（不加载模型）。"""
    try:
        return importlib.util.find_spec("rapidocr_onnxruntime") is not None
    except Exception:
        return False


def _get_engine() -> Any:
    global _ENGINE, _ENGINE_FAILED
    if _ENGINE is not None or _ENGINE_FAILED:
        return _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is not None or _ENGINE_FAILED:
            return _ENGINE
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

            _ENGINE = RapidOCR()
        except Exception:
            _ENGINE_FAILED = True
            _ENGINE = None
    return _ENGINE


def ocr_image(image: bytes) -> str:
    """对图片字节（PNG/JPEG）做 OCR，返回按行拼接的文本；失败返回空串。"""
    if not image:
        return ""
    engine = _get_engine()
    if engine is None:
        return ""

    result: Any = None
    try:
        result = engine(image)
    except Exception:
        # 部分版本只接受 ndarray / 路径，退回 PIL → ndarray
        try:
            import numpy as np
            from PIL import Image

            with Image.open(io.BytesIO(image)) as img:
                array = np.array(img.convert("RGB"))
            result = engine(array)
        except Exception:
            return ""

    lines = _result_lines(result)
    return "\n".join(line for line in lines if line.strip())


def _result_lines(result: Any) -> list[str]:
    """兼容 rapidocr 的不同返回形态：`(items, elapse)` / `RapidOCROutput` / items。"""
    if result is None:
        return []
    if isinstance(result, tuple) and len(result) == 2:
        # (result, elapse)；elapse 是数字或数字列表时才拆包
        elapse = result[1]
        if isinstance(elapse, (int, float)) or (
            isinstance(elapse, list) and all(isinstance(v, (int, float)) for v in elapse)
        ):
            result = result[0]
    if hasattr(result, "txts"):  # 新版 RapidOCROutput
        return [str(item) for item in (result.txts or [])]

    lines: list[str] = []
    try:
        items = list(result)
    except TypeError:
        return []
    for item in items:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            text = item[1]
        else:
            text = item
        if text:
            lines.append(str(text))
    return lines

"""Cursor 分页：cursor 为 base64(created_at|id)，按 (created_at, id) 倒序。"""

from __future__ import annotations

import base64
import binascii
import uuid
from datetime import datetime
from typing import TypeVar

from sqlalchemy import Select, and_, or_

from app.core.errors import AppError

T = TypeVar("T")


def encode_cursor(created_at: datetime, row_id: uuid.UUID) -> str:
    raw = f"{created_at.isoformat()}|{row_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        ts, row_id = raw.split("|", 1)
        return datetime.fromisoformat(ts), uuid.UUID(row_id)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise AppError("VALIDATION_ERROR", "invalid cursor", status_code=400) from exc


def apply_cursor(stmt: Select, model: type, cursor: str | None, ts_column=None) -> Select:
    if not cursor:
        return stmt
    created_at, row_id = decode_cursor(cursor)
    column = ts_column if ts_column is not None else model.created_at
    return stmt.where(
        or_(
            column < created_at,
            and_(column == created_at, model.id < row_id),
        )
    )


def page_cursor(rows: list, limit: int, ts_attr: str = "created_at") -> str | None:
    if len(rows) <= limit:
        return None
    last = rows[limit - 1]
    return encode_cursor(getattr(last, ts_attr), last.id)

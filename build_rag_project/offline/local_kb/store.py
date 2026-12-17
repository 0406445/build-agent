"""本地知识库存储：`.ragstudio/` + SQLite（FTS5）。

设计目标：
- 零服务、单目录可移植；
- 原文放 `sources/`，索引放 `index.sqlite3`；
- 不依赖 FastAPI / Postgres。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_NAME = ".ragstudio"
KB_FILE = "kb.json"
DB_FILE = "index.sqlite3"
SOURCES_DIR = "sources"

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source (
  id TEXT PRIMARY KEY,
  path TEXT NOT NULL UNIQUE,
  filename TEXT NOT NULL,
  mime TEXT NOT NULL DEFAULT '',
  size INTEGER NOT NULL DEFAULT 0,
  sha256 TEXT NOT NULL,
  added_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS document (
  id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL REFERENCES source(id) ON DELETE CASCADE,
  path TEXT NOT NULL,
  filename TEXT NOT NULL,
  language TEXT NOT NULL DEFAULT '',
  raw_text TEXT NOT NULL DEFAULT '',
  cleaned_text TEXT NOT NULL DEFAULT '',
  meta TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  UNIQUE(source_id)
);

CREATE TABLE IF NOT EXISTS chunk (
  id TEXT PRIMARY KEY,
  document_id TEXT NOT NULL REFERENCES document(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL,
  heading TEXT,
  content TEXT NOT NULL,
  tokens INTEGER NOT NULL DEFAULT 0,
  search_tokens TEXT NOT NULL DEFAULT '',
  embedding BLOB,
  meta TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS ix_chunk_document ON chunk(document_id, ordinal);

CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(
  chunk_id UNINDEXED,
  search_text,
  heading,
  tokenize='unicode61'
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def find_root(start: Path | None = None) -> Path:
    """从当前目录向上找 `.ragstudio`；找不到时返回当前目录下的默认位置。"""
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / ROOT_NAME / KB_FILE).is_file():
            return candidate / ROOT_NAME
    return current / ROOT_NAME


def connect(root: Path) -> sqlite3.Connection:
    root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(root / DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn


def read_kb(root: Path) -> dict[str, Any]:
    path = root / KB_FILE
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def write_kb(root: Path, data: dict[str, Any]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / KB_FILE).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def init_root(root: Path, name: str, description: str = "") -> Path:
    if (root / KB_FILE).is_file():
        return root
    root.mkdir(parents=True, exist_ok=True)
    (root / SOURCES_DIR).mkdir(parents=True, exist_ok=True)
    write_kb(
        root,
        {
            "name": name,
            "description": description,
            "created_at": now(),
            "schema_version": "1",
            "embedding": {"provider": "", "model": "", "dim": 0},
            "published": {},
        },
    )
    conn = connect(root)
    set_meta(conn, "created_at", now())
    conn.commit()
    conn.close()
    return root


def get_meta(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return str(row["value"]) if row else default


def set_meta(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )

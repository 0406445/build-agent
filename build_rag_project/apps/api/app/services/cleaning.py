"""数据清洗（规则版）。"""

from __future__ import annotations

import difflib
import re

CONTROL_RE = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u200b-\u200f\u2060\ufeff]")
SPACES_RE = re.compile(r"[ \t\u00a0]+")


def clean_text(raw: str) -> tuple[str, dict]:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = CONTROL_RE.sub("", text)
    lines: list[str] = []
    blank = 0
    for line in text.split("\n"):
        line = SPACES_RE.sub(" ", line).rstrip()
        if not line:
            blank += 1
            if blank <= 1:
                lines.append("")
            continue
        blank = 0
        lines.append(line)

    cleaned = "\n".join(lines).strip()
    raw_lines = raw.count("\n") + 1
    cleaned_lines = cleaned.count("\n") + 1
    stats = {
        "raw_chars": len(raw),
        "cleaned_chars": len(cleaned),
        "removed_lines": max(0, raw_lines - cleaned_lines),
    }
    return cleaned, stats


def diff_preview(raw: str, cleaned: str, limit: int = 400) -> str:
    diff = difflib.unified_diff(
        raw.splitlines(),
        cleaned.splitlines(),
        fromfile="raw",
        tofile="cleaned",
        lineterm="",
        n=1,
    )
    return "\n".join(list(diff)[:limit])

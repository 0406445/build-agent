"""Minimal Agent Builder Control Plane HTTP client (stdlib only)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from typing import Any

DEFAULT_SERVER = "http://localhost:7101/api"


class APIError(RuntimeError):
    def __init__(self, status: int, message: str, details: Any = None) -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.message = message
        self.details = details


def normalize_server(server: str) -> str:
    value = (server or DEFAULT_SERVER).strip().rstrip("/")
    if not value:
        value = DEFAULT_SERVER
    if not value.endswith("/api"):
        value += "/api"
    return value


def _extract_error(payload: bytes, status: int) -> APIError:
    try:
        body = json.loads(payload)
        error = body.get("error") or {}
        message = error.get("message") or payload[:300].decode(errors="replace")
        return APIError(status, str(message), error.get("details"))
    except Exception:
        return APIError(status, payload[:300].decode(errors="replace"))


def _request(
    method: str,
    url: str,
    *,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 120.0,
) -> Any:
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
            return json.loads(payload) if payload else None
    except urllib.error.HTTPError as exc:
        raise _extract_error(exc.read(), exc.code) from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接服务器 {url}: {exc.reason}") from None


def get_agent(server: str, agent_id: str, *, token: str = "") -> dict[str, Any]:
    headers = {"Accept": "application/json"}
    if token:
        headers["X-API-Key"] = token
    url = f"{normalize_server(server)}/agents/{agent_id}"
    return _request("GET", url, headers=headers)


def upload_archive(
    server: str,
    agent_id: str,
    archive: bytes,
    *,
    token: str = "",
    filename: str = "agent.zip",
    timeout: float = 300.0,
) -> dict[str, Any]:
    boundary = f"----agentctl{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: application/zip\r\n\r\n"
    ).encode() + archive + f"\r\n--{boundary}--\r\n".encode()

    headers = {
        "Accept": "application/json",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    }
    if token:
        headers["X-API-Key"] = token

    url = f"{normalize_server(server)}/agents/{agent_id}/code/archive"
    return _request("POST", url, data=body, headers=headers, timeout=timeout)

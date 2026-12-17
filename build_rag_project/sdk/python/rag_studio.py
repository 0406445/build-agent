"""RAG Studio Python SDK（R368）。

只依赖 `httpx`（API 已内置），覆盖知识库 / 文档 / 流水线作业 / 召回测试 /
Agent 对话（SSE）/ 反馈。

```python
from rag_studio import Client

with Client("http://localhost:7201/api") as client:
    kb = client.create_kb("demo")
    doc = client.upload_document(kb["id"], "notes.md")
    job_id = client.process_document(doc["id"])
    job = client.wait_job(job_id)
    print(job["status"], job["result"]["chunks"])

    hits = client.retrieval_test(kb["id"], "部署步骤", top_k=5)
    print(hits["stages"]["fused"][:3])

    for event in client.chat(agent_id, "怎么部署？"):
        if event.event == "token":
            print(event.data["delta"], end="")
```

约定：

- 失败抛 `RagStudioError`，带 `.status_code` / `.code` / `.details`；
- `chat()` 返回惰性 SSE 事件迭代器（`SSEEvent.event` + `SSEEvent.data`，
  data 已按 JSON 解析）；
- `wait_job()` 等到终态（succeeded / failed / cancelled）返回 job dict；
- 所有 id 参数都可以传 `str` 或 `uuid.UUID`。
"""

from __future__ import annotations

import json
import mimetypes
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self

import httpx

__all__ = [
    "JOB_TERMINAL_STATUSES",
    "Client",
    "RagStudioError",
    "RagStudioTimeout",
    "SSEEvent",
]

DEFAULT_BASE_URL = "http://localhost:7201/api"
JOB_TERMINAL_STATUSES = frozenset({"succeeded", "failed", "cancelled"})

RETRIEVAL_OPTIONS = (
    "top_k",
    "engines",
    "rewrite",
    "multi_query",
    "hyde",
    "compression",
    "min_score",
)

AGENT_PATCHABLE = (
    "name",
    "prompt",
    "model",
    "top_k",
    "monthly_quota_tokens",
    "memory_window",
)


class RagStudioError(Exception):
    """API 返回的错误（或非 2xx 响应）。"""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        details: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details or {}
        self.request_id = request_id

    def __str__(self) -> str:
        prefix = f"[{self.status_code} {self.code}] " if self.status_code else ""
        return f"{prefix}{self.message}"


class RagStudioTimeout(RagStudioError):
    """`wait_job()` 超时（作业仍在跑）。"""

    def __init__(self, message: str, *, job: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="TIMEOUT")
        self.job = job or {}


@dataclass
class SSEEvent:
    """一条 SSE 事件：`event: <name>` + `data: <json>`。"""

    event: str
    data: Any

    def __repr__(self) -> str:  # pragma: no cover - 仅调试用
        return f"SSEEvent(event={self.event!r}, data={self.data!r})"


def _parse_data(raw: str) -> Any:
    if raw == "":
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def iter_sse(lines: Iterable[str]) -> Iterator[SSEEvent]:
    """把 SSE 文本行解析成事件（模块级函数，便于单测）。"""
    event = "message"
    data_lines: list[str] = []

    def _flush() -> SSEEvent | None:
        nonlocal event, data_lines
        if not data_lines:
            if event == "message":
                return None
            payload: Any = None
        else:
            payload = _parse_data("\n".join(data_lines))
        item = SSEEvent(event=event, data=payload)
        event = "message"
        data_lines = []
        return item

    for line in lines:
        line = line.rstrip("\r")
        if line == "":
            item = _flush()
            if item is not None:
                yield item
            continue
        if line.startswith(":"):  # 注释 / 心跳
            continue
        field, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if field == "event":
            event = value
        elif field == "data":
            data_lines.append(value)
        # id / retry 忽略
    item = _flush()
    if item is not None:
        yield item


class Client:
    """RAG Studio API 客户端。

    Args:
        base_url: API 根地址，默认 `http://localhost:7201/api`。
        api_key: Agent API Key（配置了 key 的 Agent 需要；也作为 `X-API-Key` 发送）。
        timeout: 普通请求超时（秒）；SSE 流不设总超时。
    """

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        api_key: str | None = None,
        *,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(timeout, connect=5.0),
        )

    # --- 生命周期 -------------------------------------------------------- #
    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # --- 内部 ------------------------------------------------------------ #
    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        if extra:
            headers.update(extra)
        return headers

    @staticmethod
    def _error(response: httpx.Response) -> RagStudioError:
        code: str | None = None
        message = response.reason_phrase or f"HTTP {response.status_code}"
        details: dict[str, Any] = {}
        request_id: str | None = None
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict):
                code = err.get("code")
                message = err.get("message") or message
                details = err.get("details") or {}
                request_id = err.get("request_id")
        return RagStudioError(
            str(message),
            status_code=response.status_code,
            code=code,
            details=details,
            request_id=request_id,
        )

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = self._headers(kwargs.pop("headers", None))
        response = self._client.request(method, path, headers=headers, **kwargs)
        if response.status_code >= 400:
            raise self._error(response)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    # --- 知识库 ---------------------------------------------------------- #
    def list_kbs(self) -> list[dict[str, Any]]:
        return self._request("GET", "/kbs")

    def create_kb(self, name: str, description: str = "") -> dict[str, Any]:
        return self._request(
            "POST", "/kbs", json={"name": name, "description": description}
        )

    def get_kb(self, kb_id: str) -> dict[str, Any]:
        return self._request("GET", f"/kbs/{kb_id}")

    def delete_kb(self, kb_id: str) -> None:
        self._request("DELETE", f"/kbs/{kb_id}")

    # --- 文档 ------------------------------------------------------------ #
    def list_documents(self, kb_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/kbs/{kb_id}/documents")

    def upload_document(self, kb_id: str, file_path: str | Path) -> dict[str, Any]:
        """multipart 上传；返回 Document（`status=uploaded`）。"""
        path = Path(file_path)
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        with path.open("rb") as handle:
            return self._request(
                "POST",
                f"/kbs/{kb_id}/documents",
                files={"file": (path.name, handle, mime)},
                headers={"Accept": "application/json"},
            )

    def get_document(self, document_id: str) -> dict[str, Any]:
        return self._request("GET", f"/documents/{document_id}")

    def list_chunks(self, document_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/documents/{document_id}/chunks")

    def delete_document(self, document_id: str) -> None:
        self._request("DELETE", f"/documents/{document_id}")

    # --- 作业 ------------------------------------------------------------ #
    def process_document(self, document_id: str) -> str:
        """触发流水线；返回 job_id（用 `wait_job` 等结果）。"""
        data = self._request("POST", f"/documents/{document_id}/process")
        return str((data or {}).get("job_id"))

    def get_job(self, job_id: str) -> dict[str, Any]:
        return self._request("GET", f"/jobs/{job_id}")

    def list_jobs(
        self,
        *,
        status: str | None = None,
        type: str | None = None,  # 与 API 查询参数同名
        target_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": limit}
        if status:
            params["status"] = status
        if type:
            params["type"] = type
        if target_id:
            params["target_id"] = target_id
        return self._request("GET", "/jobs", params=params)

    def wait_job(
        self,
        job_id: str,
        *,
        timeout: float = 600.0,
        interval: float = 0.5,
    ) -> dict[str, Any]:
        """轮询到 `succeeded / failed / cancelled`，返回 job dict。"""
        deadline = time.monotonic() + timeout
        job: dict[str, Any] = {}
        while True:
            job = self.get_job(job_id)
            if job.get("status") in JOB_TERMINAL_STATUSES:
                return job
            if time.monotonic() >= deadline:
                raise RagStudioTimeout(
                    f"job {job_id} not finished after {timeout}s",
                    job=job,
                )
            time.sleep(interval)

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        return self._request("POST", f"/jobs/{job_id}/cancel")

    # --- 召回测试 -------------------------------------------------------- #
    def retrieval_test(self, kb_id: str, query: str, **options: Any) -> dict[str, Any]:
        """`POST /kbs/:id/retrieval/test`，返回分阶段结果（stages + latency_ms）。"""
        unknown = sorted(set(options) - set(RETRIEVAL_OPTIONS))
        if unknown:
            raise ValueError(
                f"unknown retrieval option(s): {', '.join(unknown)}; "
                f"allowed: {', '.join(RETRIEVAL_OPTIONS)}"
            )
        body: dict[str, Any] = {"query": query, **options}
        return self._request("POST", f"/kbs/{kb_id}/retrieval/test", json=body)

    def save_retrieval_run(
        self, kb_id: str, query: str, **options: Any
    ) -> dict[str, Any]:
        unknown = sorted(set(options) - set(RETRIEVAL_OPTIONS))
        if unknown:
            raise ValueError(
                f"unknown retrieval option(s): {', '.join(unknown)}; "
                f"allowed: {', '.join(RETRIEVAL_OPTIONS)}"
            )
        body: dict[str, Any] = {"query": query, **options}
        return self._request("POST", f"/kbs/{kb_id}/retrieval/runs", json=body)

    # --- Agent ----------------------------------------------------------- #
    def list_agents(self) -> list[dict[str, Any]]:
        return self._request("GET", "/agents")

    def create_agent(
        self,
        name: str,
        kb_id: str,
        *,
        prompt: str = "",
        model: str = "",
        top_k: int = 5,
        monthly_quota_tokens: int | None = None,
        memory_window: int | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "name": name,
            "kb_id": kb_id,
            "prompt": prompt,
            "model": model,
            "top_k": top_k,
        }
        if monthly_quota_tokens is not None:
            body["monthly_quota_tokens"] = monthly_quota_tokens
        if memory_window is not None:
            body["memory_window"] = memory_window
        return self._request("POST", "/agents", json=body)

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        return self._request("GET", f"/agents/{agent_id}")

    def update_agent(self, agent_id: str, **fields: Any) -> dict[str, Any]:
        unknown = sorted(set(fields) - set(AGENT_PATCHABLE))
        if unknown:
            raise ValueError(
                f"unknown agent field(s): {', '.join(unknown)}; "
                f"allowed: {', '.join(AGENT_PATCHABLE)}"
            )
        return self._request("PATCH", f"/agents/{agent_id}", json=fields)

    def delete_agent(self, agent_id: str) -> None:
        self._request("DELETE", f"/agents/{agent_id}")

    # --- Chat（SSE）------------------------------------------------------ #
    def chat(
        self,
        agent_id: str,
        message: str,
        conversation_id: str | None = None,
        *,
        api_key: str | None = None,
        timeout: float | None = None,
    ) -> Iterator[SSEEvent]:
        """SSE 事件迭代器。

        惰性：请求在第一次迭代时发出；401/429 会在迭代时抛 `RagStudioError`
        （带 `.status_code` / `.code`）。事件：metadata / retrieval / token /
        citations / done / error。
        """
        payload: dict[str, Any] = {"message": message}
        if conversation_id is not None:
            payload["conversation_id"] = str(conversation_id)
        headers = self._headers({"Accept": "text/event-stream"})
        if api_key:
            headers["X-API-Key"] = api_key
        stream_timeout = (
            httpx.Timeout(30.0, connect=5.0, read=timeout)
            if timeout is not None
            else httpx.Timeout(30.0, connect=5.0, read=None)
        )

        def _iterate() -> Iterator[SSEEvent]:
            with self._client.stream(
                "POST",
                f"/agents/{agent_id}/chat",
                json=payload,
                headers=headers,
                timeout=stream_timeout,
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    raise self._error(response)
                yield from iter_sse(response.iter_lines())

        return _iterate()

    def conversation(self, conversation_id: str) -> dict[str, Any]:
        return self._request("GET", f"/conversations/{conversation_id}")

    # --- 反馈 ------------------------------------------------------------ #
    def feedback(
        self, message_id: str, rating: int, comment: str | None = None
    ) -> dict[str, Any]:
        """`rating` 必须是 -1 或 1。"""
        if rating not in (-1, 1):
            raise ValueError("rating must be -1 or 1")
        body: dict[str, Any] = {"rating": rating}
        if comment is not None:
            body["comment"] = comment
        return self._request("POST", f"/messages/{message_id}/feedback", json=body)


def main() -> None:  # pragma: no cover - 示例
    print(
        "RAG Studio Python SDK — usage:\n"
        "\n"
        "    from rag_studio import Client\n"
        '    with Client("http://localhost:7201/api") as client:\n'
        '        kb = client.create_kb("demo")\n'
        '        doc = client.upload_document(kb["id"], "notes.md")\n'
        "        job = client.wait_job(client.process_document(doc[\"id\"]))\n"
        '        print(job["status"], job["result"])\n'
        '        print(client.retrieval_test(kb["id"], "部署步骤", top_k=5)["stages"])\n'
        "        for event in client.chat(agent_id, \"怎么部署？\"):\n"
        '            print(event.event, event.data)\n'
    )


if __name__ == "__main__":
    main()

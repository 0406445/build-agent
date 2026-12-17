"""Build Agent 全流程回归：建库 → 上传 → 处理 → 切片 → 引擎 → 召回 → 评测 → 发布 → 验收。

直打运行中的 API（默认 http://localhost:7201/api）；模块结束删除自己的 KB。
"""

from __future__ import annotations

import json
import os
import time
import uuid
import io
import zipfile

import httpx
import pytest

BASE_URL = os.environ.get("RAG_API_URL", "http://localhost:7201/api")
QUERY = "退款多久到账"
MD = """# 退换货政策

## 退款到账

退款审核通过后，款项将在 3 个工作日内原路退回。支付宝与微信通常当天到账，银行卡最长 7 个工作日。

## 退货条件

签收后 7 天内，商品未使用且包装完整，可以申请无理由退货。生鲜、定制商品不支持无理由退货。

## 发票

电子发票可在订单完成后于「我的订单」页面自助申请，开具后发送至预留邮箱。
"""


def show(resp: httpx.Response) -> str:
    return f"\n[{resp.request.method} {resp.request.url}] -> {resp.status_code}\n{resp.text[:2000]}"


def check(resp: httpx.Response, status: int) -> httpx.Response:
    assert resp.status_code == status, show(resp)
    return resp


def parse_sse(resp: httpx.Response) -> list[tuple[str, object]]:
    events: list[tuple[str, object]] = []
    event, data = None, []
    for line in resp.iter_lines():
        if line == "":
            if event is not None:
                raw = "\n".join(data)
                events.append((event, json.loads(raw) if raw else None))
            event, data = None, []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    if event is not None:
        raw = "\n".join(data)
        events.append((event, json.loads(raw) if raw else None))
    return events


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=BASE_URL, timeout=180) as c:
        yield c


@pytest.fixture(scope="module")
def state(client):
    s: dict = {"suffix": uuid.uuid4().hex[:8]}
    yield s
    if "kb_id" in s:
        client.delete(f"/kbs/{s['kb_id']}")


def wait_job(client: httpx.Client, job_id: str, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    job: dict = {}
    while time.monotonic() < deadline:
        job = check(client.get(f"/jobs/{job_id}"), 200).json()
        if job["status"] in ("succeeded", "failed", "cancelled"):
            return job
        time.sleep(0.2)
    raise AssertionError(f"job timeout: {job}")


def test_01_session_and_status(client, state):
    name = f"pytest-build-{state['suffix']}"
    kb = check(client.post("/kbs", json={"name": name, "description": "build e2e"}), 201).json()
    state["kb_id"] = kb["id"]

    build = check(
        client.post(
            f"/kbs/{kb['id']}/build-sessions",
            json={"goal": "pytest build", "reuse": True},
        ),
        201,
    ).json()
    state["build_id"] = build["id"]
    assert build["kb_id"] == kb["id"]

    status = check(client.get(f"/build-sessions/{build['id']}/status"), 200).json()
    assert status["current_step"] == "upload"
    assert status["progress"] == 0
    assert len(status["steps"]) == 9
    assert status["steps"][0]["status"] == "pending"
    assert any(item["code"] == "NO_DOCUMENTS" for item in status["steps"][0]["blockers"])


def test_02_upload_and_process(client, state):
    kb_id = state["kb_id"]
    filename = f"build-refund-{state['suffix']}.md"
    files = {"file": (filename, MD.encode(), "text/markdown")}
    doc = check(client.post(f"/kbs/{kb_id}/documents", files=files), 201).json()
    state["doc_id"] = doc["id"]

    job = check(client.post(f"/documents/{doc['id']}/process"), 202).json()
    result = wait_job(client, job["job_id"])
    assert result["status"] == "succeeded", result
    detail = check(client.get(f"/documents/{doc['id']}"), 200).json()
    assert detail["status"] == "ready", detail.get("error")

    status = check(client.get(f"/build-sessions/{state['build_id']}/status"), 200).json()
    steps = {item["key"]: item for item in status["steps"]}
    assert steps["upload"]["status"] == "done"
    assert steps["process"]["status"] == "done"
    assert steps["chunks"]["status"] == "done"


def test_03_chunks_and_skip_labels(client, state):
    build_id = state["build_id"]
    run = check(
        client.post(f"/build-sessions/{build_id}/steps/chunks/run", json={"params": {}}),
        200,
    ).json()
    assert run["status"] == "done"
    assert run["status_snapshot"]["steps"][2]["key"] == "chunks"

    skipped = check(
        client.post(f"/build-sessions/{build_id}/steps/labels/skip"), 200
    ).json()
    labels = next(item for item in skipped["steps"] if item["key"] == "labels")
    assert labels["status"] == "skipped"


def test_04_engines_and_retrieval(client, state):
    kb_id, build_id = state["kb_id"], state["build_id"]
    configs = [
        {"engine": "pg_bm25", "config": {}, "enabled": True},
        {"engine": "pg_vector", "config": {}, "enabled": True},
    ]
    check(client.put(f"/kbs/{kb_id}/engines", json=configs), 200)

    run = check(
        client.post(f"/build-sessions/{build_id}/steps/engines/run", json={"params": {}}),
        200,
    ).json()
    assert run["result"]["chunks"] >= 1

    retrieval = check(
        client.post(
            f"/build-sessions/{build_id}/steps/retrieval/run",
            json={"params": {"query": QUERY, "top_k": 5, "rewrite": False}},
        ),
        200,
    ).json()
    assert retrieval["result"]["fused"] >= 1, retrieval
    assert retrieval["result"]["hits"], retrieval


def test_05_eval_and_confirm_gate(client, state):
    build_id = state["build_id"]
    evaluation = check(
        client.post(
            f"/build-sessions/{build_id}/steps/eval/run",
            json={"params": {"max_cases": 3}},
        ),
        200,
    ).json()
    assert evaluation["result"]["status"] == "succeeded", evaluation
    assert evaluation["result"]["metrics"]["hit"] >= 0

    refused = check(
        client.post(f"/build-sessions/{build_id}/steps/agent/run", json={"confirm": False}),
        409,
    )
    error = refused.json()["error"]
    assert error["code"] == "CONFIRM_REQUIRED"

    published = check(
        client.post(
            f"/build-sessions/{build_id}/steps/agent/run",
            json={"confirm": True, "params": {"monthly_quota_tokens": 0}},
        ),
        200,
    ).json()
    key = published["result"].get("api_key")
    assert isinstance(key, str) and key.startswith("rg_")
    state["api_key"] = key
    state["agent_id"] = published["result"]["agent_id"]


def test_06_acceptance_chat_and_audit(client, state):
    kb_id, build_id = state["kb_id"], state["build_id"]
    agent_id = state["agent_id"]
    resp = client.post(
        f"/agents/{agent_id}/chat",
        json={"message": QUERY},
        headers={"X-API-Key": state["api_key"]},
    )
    check(resp, 200)
    events = parse_sse(resp)
    names = [name for name, _ in events]
    assert "token" in names and "done" in names, names
    citations = next((data for name, data in events if name == "citations"), [])
    assert citations and citations[0]["filename"].endswith(".md"), citations

    status = check(client.get(f"/build-sessions/{build_id}/status"), 200).json()
    steps = {item["key"]: item for item in status["steps"]}
    assert steps["agent"]["status"] == "done"
    assert steps["acceptance"]["status"] == "done"
    assert status["status"] == "completed"
    assert status["progress"] == 100

    events = check(
        client.get(f"/build-sessions/{build_id}/events?limit=200"), 200
    ).json()
    event_types = {item["type"] for item in events}
    assert {"session.created", "step.succeeded"} <= event_types


def test_07_zip_batch_upload(client, state):
    kb_id = state["kb_id"]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("docs/refund.md", "# 退款\n\n退款 3 个工作日到账。\n")
        archive.writestr("docs/logistics.md", "# 物流\n\n48 小时内发货。\n")
        archive.writestr("../evil.md", "# 不应被解压\n")
        archive.writestr("docs/readme.txt", "纯文本说明\n")
        archive.writestr("docs/image.png", b"\x89PNG\r\n")
    payload = buffer.getvalue()

    response = client.post(
        f"/kbs/{kb_id}/documents/batch",
        files={"files": ("bundle.zip", payload, "application/zip")},
    )
    result = check(response, 201).json()
    assert result["created"] == 3, result
    assert result["failed"] == 2, result  # ../evil.md + image.png 被拒绝
    assert result["duplicates"] == 0
    names = {item["filename"] for item in result["documents"]}
    assert {"docs/refund.md", "docs/logistics.md", "docs/readme.txt"} <= names, names
    assert any(item["status"] == "failed" for item in result["results"])

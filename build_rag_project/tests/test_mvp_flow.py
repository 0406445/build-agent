"""RAG Studio MVP 回归：直打运行中的 API（默认 http://localhost:7201/api）。

测试按文件顺序共享一个唯一命名的 KB，最后级联删除。
"""

from __future__ import annotations

import json
import os
import time
import uuid

import httpx
import pytest

BASE_URL = os.environ.get("RAG_API_URL", "http://localhost:7201/api")
QUERY = "退款多久到账"
MD = """# 售后政策

## 退款说明

用户申请退款后，审核通过的订单将在 3 个工作日内原路退回，退款到账时间取决于银行处理速度，一般为 1 至 3 个工作日。
退款多久到账取决于支付渠道：支付宝与微信通常当天到账，银行卡最长 7 个工作日。

## 发货与物流

我们在付款后 48 小时内发货，默认使用顺丰快递。偏远地区可能延迟 1 至 2 天送达，请耐心等待。

## 发票开具

电子发票可在订单完成后于「我的订单」页面自助申请，开具后将发送至您预留的邮箱。

## 联系客服

客服热线 400-000-0000，服务时间为每天 9:00 至 21:00。
"""


def show(resp: httpx.Response) -> str:
    return f"\n[{resp.request.method} {resp.request.url}] -> {resp.status_code}\n{resp.text[:2000]}"


def check(resp: httpx.Response, status: int) -> httpx.Response:
    assert resp.status_code == status, show(resp)
    return resp


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=BASE_URL, timeout=120) as c:
        yield c


@pytest.fixture(scope="module")
def state(client):
    """跨测试共享状态；模块结束时无论成败都清理测试 KB。"""
    s: dict = {"suffix": uuid.uuid4().hex[:8]}
    yield s
    if "kb_id" in s:
        client.delete(f"/kbs/{s['kb_id']}")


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


# 1. KB ---------------------------------------------------------------------
def test_01_kb_create_list_detail(client, state):
    name = f"pytest-kb-{state['suffix']}"
    r = check(client.post("/kbs", json={"name": name, "description": "pytest"}), 201)
    kb = r.json()
    assert kb["name"] == name and kb["id"]
    state["kb_id"], state["kb_name"] = kb["id"], name

    listed = check(client.get("/kbs"), 200).json()
    assert any(k["id"] == kb["id"] for k in listed), show(client.get("/kbs"))

    detail = check(client.get(f"/kbs/{kb['id']}"), 200).json()
    assert detail["id"] == kb["id"] and detail["name"] == name
    for field in ("description", "created_at", "updated_at"):
        assert field in detail


# 2. 上传 -------------------------------------------------------------------
def test_02_upload_and_duplicate(client, state):
    kb_id = state["kb_id"]
    files = {"file": (f"refund-{state['suffix']}.md", MD.encode(), "text/markdown")}
    doc = check(client.post(f"/kbs/{kb_id}/documents", files=files), 201).json()
    assert doc["kb_id"] == kb_id
    assert doc["filename"] == f"refund-{state['suffix']}.md"
    assert doc["status"] == "uploaded"
    state["doc_id"], state["filename"] = doc["id"], doc["filename"]

    files = {"file": (f"refund-{state['suffix']}.md", MD.encode(), "text/markdown")}
    dup = check(client.post(f"/kbs/{kb_id}/documents", files=files), 409)
    err = dup.json()["error"]
    assert err["code"] == "CONFLICT"
    assert err["details"]["document_id"] == doc["id"], show(dup)


# 3. 处理 -------------------------------------------------------------------
def test_03_process_until_ready(client, state):
    doc_id = state["doc_id"]
    check(client.post(f"/documents/{doc_id}/process"), 202)

    seen: list[str] = []
    deadline = time.monotonic() + 90
    last = None
    while time.monotonic() < deadline:
        r = check(client.get(f"/documents/{doc_id}"), 200)
        last = r
        status = r.json()["status"]
        if not seen or seen[-1] != status:
            seen.append(status)
        if status in ("ready", "failed", "error"):
            break
        time.sleep(0.05)
    assert seen[-1] == "ready", f"statuses={seen}" + show(last)
    # 流水线很快时轮询可能错过 parsing 中间态，故只要求所有观察到的状态合法。
    allowed = {"uploaded", "parsing", "parsed", "cleaning", "chunked", "indexing", "ready"}
    assert set(seen) <= allowed, f"unexpected statuses: {seen}"
    state["statuses"] = seen

    final = last.json()
    assert final["error"] is None and final["processed_at"]
    assert final["raw_text"] and final["cleaned_text"]


# 4. 清洗 -------------------------------------------------------------------
def test_04_clean_preview(client, state):
    r = check(client.get(f"/documents/{state['doc_id']}/clean-preview"), 200)
    body = r.json()
    for field in ("document_id", "raw_chars", "cleaned_chars", "removed_lines", "diff"):
        assert field in body, show(r)
    assert body["document_id"] == state["doc_id"]
    assert body["raw_chars"] > 0 and body["cleaned_chars"] > 0
    assert body["removed_lines"] >= 0 and isinstance(body["diff"], str)


# 5. 切片 -------------------------------------------------------------------
def test_05_chunks_patch_delete(client, state):
    r = check(client.get(f"/documents/{state['doc_id']}/chunks"), 200)
    chunks = r.json()
    assert len(chunks) >= 1, show(r)
    for c in chunks:
        assert c["content"] and c["document_id"] == state["doc_id"]

    # 只改/删与退款无关的块，保证后续召回仍可命中。
    others = [c for c in chunks if "退款" not in c["content"]]
    if len(others) < 2:
        pytest.skip(f"需要至少 2 个无关块用于 PATCH/DELETE，实际 {len(others)}（共 {len(chunks)}）")
    target, victim = others[0], others[1]

    new_content = target["content"] + f"\n补充说明 {state['suffix']}"
    p = check(client.patch(f"/chunks/{target['id']}", json={"content": new_content}), 200)
    assert p.json()["content"] == new_content, show(p)

    after = {c["id"]: c for c in client.get(f"/documents/{state['doc_id']}/chunks").json()}
    assert after[target["id"]]["content"] == new_content

    check(client.delete(f"/chunks/{victim['id']}"), 204)
    remaining = client.get(f"/documents/{state['doc_id']}/chunks").json()
    assert victim["id"] not in {c["id"] for c in remaining}
    assert len(remaining) == len(chunks) - 1
    check(client.delete(f"/chunks/{victim['id']}"), 404)


# 6. 召回 -------------------------------------------------------------------
def test_06_retrieval(client, state):
    r = check(client.post(f"/kbs/{state['kb_id']}/retrieval/test", json={"query": QUERY}), 200)
    body = r.json()
    stages = body["stages"]
    assert stages["chunk_hits"], show(r)
    assert any(group["hits"] for group in stages["chunk_hits"]), show(r)
    assert stages["fused"], show(r)
    top = stages["fused"][0]
    assert top["document_id"] == state["doc_id"]
    assert "退款" in top["content"]
    assert body["latency_ms"] >= 0


# 7. Agent + SSE ------------------------------------------------------------
def test_07_agent_chat_sse(client, state):
    agent = check(
        client.post("/agents", json={"name": f"pytest-agent-{state['suffix']}", "kb_id": state["kb_id"]}),
        201,
    ).json()
    state["agent_id"] = agent["id"]
    assert agent["kb_id"] == state["kb_id"]

    with client.stream(
        "POST", f"/agents/{agent['id']}/chat", json={"message": QUERY}, timeout=120
    ) as resp:
        if resp.status_code != 200:
            resp.read()
        assert resp.status_code == 200, show(resp)
        assert resp.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(resp)

    names = [n for n, _ in events]
    dump = "\nevents=" + json.dumps(events, ensure_ascii=False)[:3000]
    assert "error" not in names, dump
    for required in ("metadata", "retrieval", "token", "citations", "done"):
        assert required in names, f"missing {required}" + dump
    assert names[0] == "metadata" and names[-1] == "done", dump
    assert names.index("retrieval") < names.index("token") < names.index("citations"), dump

    data = {n: d for n, d in events if n != "token"}
    answer = "".join(d["delta"] for n, d in events if n == "token")
    assert answer.strip(), dump
    assert data["metadata"]["agent_id"] == agent["id"]
    assert data["retrieval"]["hits"], dump
    citations = data["citations"]
    assert citations, dump
    assert any(c["filename"] == state["filename"] for c in citations), dump
    assert all(c["filename"] for c in citations), dump
    assert data["done"]["message_id"] == data["metadata"]["message_id"]


# 8. 清理 -------------------------------------------------------------------
def test_08_delete_kb_cascade(client, state):
    kb_id, doc_id, agent_id = state["kb_id"], state["doc_id"], state["agent_id"]
    check(client.delete(f"/kbs/{kb_id}"), 204)
    check(client.get(f"/kbs/{kb_id}"), 404)
    check(client.get(f"/documents/{doc_id}"), 404)
    assert client.get(f"/documents/{doc_id}/chunks").json() == []
    assert client.get(f"/agents/{agent_id}").status_code == 404
    state.pop("kb_id")

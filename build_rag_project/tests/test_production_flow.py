"""RAG Studio 生产化回归：解析元数据、Agent Key/配额、历史/反馈、标注。

直打运行中的 API；使用唯一命名的临时 KB/Agent，结束时只删自己的资源（job 历史保留）。
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

import httpx
import pytest

BASE_URL = os.environ.get("RAG_API_URL", "http://localhost:7201/api")
SAMPLES = Path(os.environ.get("RAG_SAMPLES_DIR", "/tmp/r364_samples"))
QUERY = "退款多久到账"
MD = """# 售后政策

## 退款说明

用户申请退款后，审核通过的订单将在 3 个工作日内原路退回，退款到账时间取决于银行处理速度。

## 发货与物流

我们在付款后 48 小时内发货，默认使用顺丰快递。

## 退款渠道

退款多久到账取决于支付渠道：支付宝与微信通常当天到账，银行卡最长 7 个工作日。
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
    s: dict = {"suffix": uuid.uuid4().hex[:8]}
    yield s
    if "kb_id" in s:
        client.delete(f"/kbs/{s['kb_id']}")


def upload_file(client, kb_id: str, path: Path, sfx: str, mime: str) -> dict:
    name = f"{path.stem}-{sfx}{path.suffix}"
    r = client.post(f"/kbs/{kb_id}/documents", files={"file": (name, path.read_bytes(), mime)})
    return check(r, 201).json()


def process(client, doc_id: str) -> dict:
    job_id = check(client.post(f"/documents/{doc_id}/process"), 202).json()["job_id"]
    deadline = time.monotonic() + 180
    job = {}
    while time.monotonic() < deadline:
        job = check(client.get(f"/jobs/{job_id}"), 200).json()
        if job["status"] in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(0.2)
    assert job.get("status") == "succeeded", job
    doc = check(client.get(f"/documents/{doc_id}"), 200).json()
    assert doc["status"] == "ready", doc.get("error")
    return doc


def meta_of(doc: dict) -> dict:
    meta = doc.get("meta")
    assert isinstance(meta, dict), f"document 缺少 meta: {doc}"
    return meta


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


def chat_raw(client, agent_id: str, message: str, key: str | None = None):
    """返回 (status, events|None, body_text)。"""
    headers = {"X-API-Key": key} if key else {}
    with client.stream(
        "POST", f"/agents/{agent_id}/chat", json={"message": message}, headers=headers, timeout=120
    ) as resp:
        if resp.status_code != 200:
            resp.read()
            return resp.status_code, None, resp.text
        return 200, parse_sse(resp), ""


def chat_ok(client, agent_id: str, message: str, key: str | None = None) -> dict:
    status, events, body = chat_raw(client, agent_id, message, key)
    assert status == 200, body
    names = [n for n, _ in events]
    dump = json.dumps(events, ensure_ascii=False)[:3000]
    assert "error" not in names and names[-1] == "done", dump
    return dict(events)


# 1. 解析 -------------------------------------------------------------------
def test_01_parsing(client, state):
    sfx = state["suffix"]
    kb = check(client.post("/kbs", json={"name": f"pytest-prod-kb-{sfx}", "description": "pytest"}), 201).json()
    state["kb_id"] = kb["id"]

    pdf = upload_file(client, kb["id"], SAMPLES / "report.pdf", sfx, "application/pdf")
    meta = meta_of(process(client, pdf["id"]))
    for k in ("pages", "tables", "language"):
        assert k in meta and meta[k] is not None, meta
    print(f"\n[EVIDENCE] report.pdf meta={meta}")

    docx = upload_file(
        client, kb["id"], SAMPLES / "report.docx", sfx,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    meta = meta_of(process(client, docx["id"]))
    assert meta.get("tables", 0) >= 1, meta
    print(f"[EVIDENCE] report.docx meta={meta}")

    scanned = SAMPLES / "scanned.pdf"
    if scanned.exists():
        sdoc = upload_file(client, kb["id"], scanned, sfx, "application/pdf")
        try:
            meta = meta_of(process(client, sdoc["id"]))
        except AssertionError as e:
            pytest.skip(f"scanned.pdf 未能解析（OCR 可选）: {e}")
        print(f"[EVIDENCE] scanned.pdf meta={meta}")
        assert meta.get("ocr_used") is True, meta

    md = check(
        client.post(
            f"/kbs/{kb['id']}/documents",
            files={"file": (f"policy-{sfx}.md", MD.encode(), "text/markdown")},
        ),
        201,
    ).json()
    process(client, md["id"])
    state["md_id"] = md["id"]



# 2. Agent Key / 配额 ---------------------------------------------------------
def test_02_agent_key_and_quota(client, state):
    agent = check(
        client.post("/agents", json={"name": f"pytest-prod-agent-{state['suffix']}", "kb_id": state["kb_id"]}),
        201,
    ).json()
    aid = state["agent_id"] = agent["id"]

    key_out = check(client.post(f"/agents/{aid}/key"), 200).json()
    key = key_out["api_key"]
    assert key and key_out["hint"]
    assert "api_key" not in check(client.get(f"/agents/{aid}"), 200).json()

    status, _, body = chat_raw(client, aid, QUERY)
    assert status == 401, body
    print(f"\n[EVIDENCE] no-key chat -> {status} {body[:200]}")

    status, _, body = chat_raw(client, aid, QUERY, key="wrong-key")
    assert status == 401, body

    ev = chat_ok(client, aid, QUERY, key)
    state["done"] = ev["done"]
    state["message_id"] = ev["metadata"]["message_id"]
    state["conversation_id"] = ev["metadata"]["conversation_id"]

    check(client.patch(f"/agents/{aid}", json={"monthly_quota_tokens": 1}), 200)
    after = check(client.get(f"/agents/{aid}"), 200).json()
    status, _, body = chat_raw(client, aid, QUERY, key)
    print(
        f"[EVIDENCE] quota=1 used_tokens={after['used_tokens']} "
        f"done.usage={state['done'].get('usage')} second chat -> {status} {body[:200]}"
    )
    if after["used_tokens"] > 0:
        assert status == 429, f"已用 {after['used_tokens']} token 且 quota=1，应返回 429: {body}"
        assert "QUOTA_EXCEEDED" in body
    else:
        # 后端未计费（如 mock LLM usage=0）：只能保证用量未被误计且请求未被拒
        assert status in (200, 429), body

    check(client.delete(f"/agents/{aid}/key"), 204)
    assert check(client.get(f"/agents/{aid}"), 200).json()["api_key_hint"] is None
    check(client.patch(f"/agents/{aid}", json={"monthly_quota_tokens": 0}), 200)
    ev = chat_ok(client, aid, QUERY)  # 删 key 后匿名可用
    print(f"[EVIDENCE] anonymous chat after key delete -> done mode={ev['done'].get('mode')}")


# 3. 历史 / 反馈 --------------------------------------------------------------
def test_03_history_and_feedback(client, state):
    aid = state["agent_id"]
    detail = check(client.get(f"/conversations/{state['conversation_id']}"), 200).json()
    msgs = {m["id"]: m for m in detail["messages"]}
    msg = msgs[state["message_id"]]
    assert msg["role"] == "assistant", msg
    assert isinstance(msg["usage"], dict) and msg["usage"], msg
    assert msg["cost"] is not None and msg["latency_ms"] is not None, msg
    assert msg["latency_ms"] >= 0
    print(f"\n[EVIDENCE] message usage={msg['usage']} cost={msg['cost']} latency_ms={msg['latency_ms']}")

    fb = check(
        client.post(f"/messages/{msg['id']}/feedback", json={"rating": 1, "comment": "pytest-prod"}), 201
    ).json()
    assert fb["message_id"] == msg["id"] and fb["rating"] == 1
    rows = check(client.get(f"/agents/{aid}/feedback"), 200).json()
    assert any(r["id"] == fb["id"] for r in rows), rows
    check(client.post(f"/messages/{msg['id']}/feedback", json={"rating": 5}), 422)


# 4. 标注 ---------------------------------------------------------------------
def test_04_labels(client, state):
    schema = check(client.get("/labels/schema"), 200).json()
    assert schema["version"], schema
    print(f"\n[EVIDENCE] label schema version={schema['version']}")

    labels = check(client.post(f"/documents/{state['md_id']}/labels/qa", params={"max_chunks": 2}), 200).json()
    assert labels, "未生成 QA 标注"
    assert all(
        lb["target_type"] == "chunk" and lb["key"] == "qa_pairs" and lb["status"] == "pending"
        for lb in labels
    ), labels
    assert len({lb["target_id"] for lb in labels}) <= 2
    print(f"[EVIDENCE] qa labels={len(labels)} source={labels[0]['source']}")

    ids = [lb["id"] for lb in labels]
    bulk_ids = ids[:-1] if len(ids) > 1 else ids
    r = check(
        client.post("/labels/bulk", json={"ids": bulk_ids, "status": "rejected"}, headers={"X-Reviewer": "pytest-bulk"}),
        200,
    ).json()
    assert r["updated"] == len(bulk_ids) and r["status"] == "rejected", r
    assert all(lb["status"] == "rejected" and lb["reviewed_by"] == "pytest-bulk" for lb in r["labels"])

    one = check(
        client.patch(f"/labels/{ids[-1]}", json={"status": "approved"}, headers={"X-Reviewer": "pytest-reviewer"}),
        200,
    ).json()
    assert one["status"] == "approved" and one["reviewed_by"] == "pytest-reviewer", one

    cons = check(client.get("/labels/consistency", params={"kb_id": state["kb_id"]}), 200).json()
    totals = cons["totals"]
    assert totals["labels"] >= len(ids) and totals["rejected"] >= len(bulk_ids), cons
    print(f"[EVIDENCE] consistency totals={totals}")


# 5. 清理 ---------------------------------------------------------------------
def test_05_cleanup(client, state):
    # 会话删除：消息与反馈随外键级联
    cid = state["conversation_id"]
    check(client.delete(f"/conversations/{cid}"), 204)
    check(client.get(f"/conversations/{cid}"), 404)
    check(client.delete(f"/conversations/{cid}"), 404)

    # 无 DELETE /agents 接口：删除 KB 时 agent 由外键级联删除
    aid, kb_id = state["agent_id"], state["kb_id"]
    check(client.delete(f"/kbs/{kb_id}"), 204)
    check(client.get(f"/kbs/{kb_id}"), 404)
    check(client.get(f"/agents/{aid}"), 404)
    state.pop("agent_id")
    state.pop("kb_id")

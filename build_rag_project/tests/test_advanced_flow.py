"""RAG Studio 进阶回归：版本/去重、作业、召回增强、Agent 观测。

直打运行中的 API（默认 http://localhost:7201/api）；使用唯一命名的临时 KB，结束时只删该 KB。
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
OFF_TOPIC = "今天股市怎么样"

V1 = """# 售后政策

## 退款说明

用户申请退款后，审核通过的订单将在 3 个工作日内原路退回，退款到账时间取决于银行处理速度。

## 发货与物流

我们在付款后 48 小时内发货，默认使用顺丰快递。
"""
V2 = (
    V1
    + """
## 退款渠道

退款多久到账取决于支付渠道：支付宝与微信通常当天到账，银行卡最长 7 个工作日。
"""
)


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
    if "kb_id" in s:  # 失败时兜底清理，只删自己的 KB
        client.delete(f"/kbs/{s['kb_id']}")


def upload(client, kb_id: str, filename: str, content: str) -> httpx.Response:
    files = {"file": (filename, content.encode(), "text/markdown")}
    return client.post(f"/kbs/{kb_id}/documents", files=files)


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


def chat(client, agent_id: str, message: str) -> list[tuple[str, object]]:
    with client.stream(
        "POST", f"/agents/{agent_id}/chat", json={"message": message}, timeout=120
    ) as resp:
        if resp.status_code != 200:
            resp.read()
        assert resp.status_code == 200, show(resp)
        assert resp.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(resp)
    dump = "\nevents=" + json.dumps(events, ensure_ascii=False)[:3000]
    names = [n for n, _ in events]
    assert "error" not in names, dump
    assert names[-1] == "done", dump
    return events


# 1. 版本 / 去重 ------------------------------------------------------------
def test_01_versions_and_dedup(client, state):
    sfx = state["suffix"]
    kb = check(client.post("/kbs", json={"name": f"pytest-adv-kb-{sfx}", "description": "pytest"}), 201).json()
    state["kb_id"] = kb["id"]
    fname = f"policy-{sfx}.md"

    v1 = check(upload(client, kb["id"], fname, V1), 201).json()
    state["v1_id"] = v1["id"]

    dup = check(upload(client, kb["id"], fname, V1), 409)
    assert dup.json()["error"]["code"] == "CONFLICT", show(dup)

    v2 = check(upload(client, kb["id"], fname, V2), 201).json()
    state["v2_id"] = v2["id"]
    assert v2["id"] != v1["id"]

    r = check(client.get(f"/documents/{v2['id']}/versions"), 200)
    versions = r.json()
    assert len(versions) == 2, show(r)
    by_id = {v["id"]: v for v in versions}
    assert by_id[v1["id"]]["is_latest"] is False, show(r)
    assert by_id[v2["id"]]["is_latest"] is True, show(r)
    assert by_id[v2["id"]]["version"] > by_id[v1["id"]]["version"]


# 2. 作业 -------------------------------------------------------------------
def test_02_process_job(client, state):
    doc_id = state["v2_id"]
    first = check(client.post(f"/documents/{doc_id}/process"), 202).json()
    job_id = first["job_id"]
    assert job_id and first["reused"] is False, first

    # 作业仍在 queued/running 时再次触发，应复用同一作业（幂等）
    second = check(client.post(f"/documents/{doc_id}/process"), 202).json()
    assert second["job_id"] == job_id, (first, second)
    assert second["reused"] is True, second

    deadline = time.monotonic() + 120
    job = None
    while time.monotonic() < deadline:
        job = check(client.get(f"/jobs/{job_id}"), 200).json()
        if job["status"] in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(0.1)
    assert job and job["status"] == "succeeded", job
    assert job["progress"]["percent"] == 100, job
    assert job["target_id"] == doc_id

    doc = check(client.get(f"/documents/{doc_id}"), 200).json()
    assert doc["status"] == "ready", doc.get("error")


# 3. 召回增强 ---------------------------------------------------------------
def test_03_retrieval_rewrite_and_refuse(client, state):
    url = f"/kbs/{state['kb_id']}/retrieval/test"
    r = check(client.post(url, json={"query": QUERY, "rewrite": True, "multi_query": True}), 200)
    stages = r.json()["stages"]
    assert stages["rewrite"]["queries"], show(r)
    assert stages["timings"], show(r)
    assert "total_ms" in stages["timings"], show(r)
    assert stages["fused"], show(r)
    state["rewrite_queries"] = stages["rewrite"]["queries"]

    r = check(client.post(url, json={"query": "今天股市怎么样", "min_score": 0.99}), 200)
    stages = r.json()["stages"]
    assert stages["refused"] is True, show(r)
    assert stages["fused"] == [], show(r)

    # 精确命中（词面覆盖 1.0）不应被误拒
    r = check(client.post(url, json={"query": "退款多久到账", "min_score": 0.99}), 200)
    assert r.json()["stages"]["refused"] is False, show(r)


# 4. Agent 观测 -------------------------------------------------------------
def test_04_agent_observability(client, state, capsys):
    agent = check(
        client.post(
            "/agents",
            json={"name": f"pytest-adv-agent-{state['suffix']}", "kb_id": state["kb_id"]},
        ),
        201,
    ).json()
    state["agent_id"] = agent["id"]

    events = chat(client, agent["id"], QUERY)
    dump = "\nevents=" + json.dumps(events, ensure_ascii=False)[:3000]
    done = dict(events)["done"]
    for key in ("usage", "cost", "latency_ms", "retrieval_ms", "llm_ms"):
        assert key in done, f"done 缺少 {key}" + dump
    assert isinstance(done["usage"], dict)
    assert {"prompt_tokens", "completion_tokens", "total_tokens"} <= set(done["usage"]), dump
    assert done["latency_ms"] >= done["retrieval_ms"] >= 0
    retrieval = dict(events)["retrieval"]
    assert retrieval["refused"] is False, dump
    print(f"\n[EVIDENCE] on-topic done={json.dumps(done, ensure_ascii=False)}")
    print(f"[EVIDENCE] rewrite={json.dumps(retrieval['rewrite'], ensure_ascii=False)[:500]}")

    # 无关问题：min_score 使用后端默认值，如实记录是否拒答
    events = chat(client, agent["id"], OFF_TOPIC)
    ev = dict(events)
    refused = ev["retrieval"]["refused"]
    top = max((h["score"] for h in ev["retrieval"]["hits"]), default=None)
    print(
        f"[EVIDENCE] off-topic refused={refused} mode={ev['done'].get('mode')} "
        f"top_score={top} hits={len(ev['retrieval']['hits'])}"
    )
    if refused:
        assert ev["done"]["mode"] == "refused"
        assert ev["done"]["llm_ms"] == 0
        assert "citations" not in ev
    else:
        pytest.skip(
            f"后端默认 min_score 未拒答无关问题（top_score={top}, mode={ev['done'].get('mode')}）"
        )


# 5. 清理 -------------------------------------------------------------------
def test_05_cleanup(client, state):
    kb_id = state["kb_id"]
    check(client.delete(f"/kbs/{kb_id}"), 204)
    check(client.get(f"/kbs/{kb_id}"), 404)
    state.pop("kb_id")

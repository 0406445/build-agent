"""P1 优化回归：min_score 校准、上下文预算、chunk 同步、答案侧评测。"""

from __future__ import annotations

import os
import time
import uuid

import httpx
import pytest

BASE_URL = os.environ.get("RAG_API_URL", "http://localhost:7201/api")
MD = """# 退款政策

退款审核通过后，款项将在 3 个工作日内原路退回。支付宝与微信通常当天到账。

## 退货

签收后 7 天内可以申请无理由退货。生鲜、定制商品不支持无理由退货。

## 发票

电子发票可在订单完成后于「我的订单」页面自助申请。
"""


def check(resp: httpx.Response, status: int) -> httpx.Response:
    assert resp.status_code == status, f"{resp.request.method} {resp.request.url} -> {resp.status_code}\n{resp.text[:1200]}"
    return resp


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


def wait_job(client: httpx.Client, job_id: str) -> dict:
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        job = check(client.get(f"/jobs/{job_id}"), 200).json()
        if job["status"] in ("succeeded", "failed", "cancelled"):
            return job
        time.sleep(0.2)
    raise AssertionError("job timeout")


def test_01_setup(client, state):
    kb = check(client.post("/kbs", json={"name": f"p1-{state['suffix']}"}), 201).json()
    state["kb_id"] = kb["id"]
    files = {"file": (f"p1-{state['suffix']}.md", MD.encode(), "text/markdown")}
    doc = check(client.post(f"/kbs/{kb['id']}/documents", files=files), 201).json()
    state["doc_id"] = doc["id"]
    job = check(client.post(f"/documents/{doc['id']}/process"), 202).json()
    result = wait_job(client, job["job_id"])
    assert result["status"] == "succeeded", result
    chunks = check(client.get(f"/documents/{doc['id']}/chunks"), 200).json()
    assert len(chunks) >= 2, chunks
    state["chunk_id"] = chunks[0]["id"]


def test_02_min_score_and_context(client, state):
    response = check(
        client.post(
            f"/kbs/{state['kb_id']}/retrieval/test",
            json={"query": "退款多久到账", "top_k": 5, "min_score": 0.08},
        ),
        200,
    ).json()
    stages = response["stages"]
    fusion = stages["fusion"]
    assert fusion["requested_min_score"] == 0.08
    assert fusion["effective_min_score"] >= 0.08
    assert fusion["relative_floor"] > 0
    assert "weights" in fusion
    assert stages["context_meta"]["token_budget"] > 0
    assert "items" in stages["context_meta"] or "tokens" in stages["context_meta"]
    assert stages.get("cache", {}).get("hit") is False

    cached = check(
        client.post(
            f"/kbs/{state['kb_id']}/retrieval/test",
            json={"query": "退款多久到账", "top_k": 5, "min_score": 0.08},
        ),
        200,
    ).json()
    assert cached["stages"].get("cache", {}).get("hit") is True


def test_03_chunk_patch_sync_and_delete(client, state):
    chunk_id = state["chunk_id"]
    updated = check(
        client.patch(
            f"/chunks/{chunk_id}",
            json={"content": "退款审核通过后 1 个工作日内到账。", "meta": {"reviewed": True}},
        ),
        200,
    ).json()
    assert "1 个工作日" in updated["content"]
    assert updated["tokens"] > 0

    # 关键词索引来自 search_tokens，PATCH 后应立刻能命中新内容
    retrieval = check(
        client.post(
            f"/kbs/{state['kb_id']}/retrieval/test",
            json={"query": "1 个工作日", "top_k": 5, "min_score": 0},
        ),
        200,
    ).json()
    ids = [item["chunk_id"] for item in retrieval["stages"]["fused"]]
    assert chunk_id in ids, retrieval["stages"]

    check(client.delete(f"/chunks/{chunk_id}"), 204)
    remaining = check(client.get(f"/documents/{state['doc_id']}/chunks"), 200).json()
    assert all(item["id"] != chunk_id for item in remaining)


def test_04_eval_answer_metrics_and_config(client, state):
    eval_set = check(
        client.post(f"/kbs/{state['kb_id']}/eval-sets", json={"name": "p1-eval"}), 201
    ).json()
    state["eval_set_id"] = eval_set["id"]
    chunks = check(client.get(f"/documents/{state['doc_id']}/chunks"), 200).json()
    target = next(
        (item for item in chunks if "退货" in item["content"] or "7 天" in item["content"]),
        chunks[0] if chunks else None,
    )
    question = "无理由退货"
    check(
        client.post(
            f"/eval-sets/{eval_set['id']}/cases",
            json={
                "question": question,
                "expected_chunk_ids": [target["id"]] if target else [],
                "expected_answer": "7 天",
            },
        ),
        201,
    )
    run = check(
        client.post(
            f"/eval-sets/{eval_set['id']}/run",
            json={"k": 5, "config": {"answer_mode": "extractive", "rewrite": False}},
        ),
        201,
    ).json()
    assert run["status"] == "succeeded", run
    assert "hit" in run["metrics"]
    assert "answer_relevancy" in run["metrics"]
    assert "faithfulness" in run["metrics"]
    assert "answer_f1" in run["metrics"]
    assert run["details"]["config"]["answer_mode"] == "extractive"
    assert run["details"]["cases"][0]["answer"]


def test_05_document_acl_filter(client, state):
    check(
        client.patch(
            f"/documents/{state['doc_id']}",
            json={"meta": {"acl": ["team-a"]}},
        ),
        200,
    )
    body = {"query": "无理由退货", "top_k": 5, "min_score": 0, "filters": {"principals": ["team-b"]}}
    denied = check(client.post(f"/kbs/{state['kb_id']}/retrieval/test", json=body), 200).json()
    assert denied["stages"]["refused"] is True, denied["stages"]
    assert denied["stages"]["filters"]["acl_filtered"] >= 1

    body["filters"] = {"principals": ["team-a"]}
    allowed = check(client.post(f"/kbs/{state['kb_id']}/retrieval/test", json=body), 200).json()
    assert allowed["stages"]["refused"] is False
    assert allowed["stages"]["fused"]

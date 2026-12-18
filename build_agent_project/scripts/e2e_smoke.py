#!/usr/bin/env python3
"""第一条垂直切片 E2E（Integration 用）。

用法：
    cd apps/api && uv run python ../../scripts/e2e_smoke.py
    uv run python ../../scripts/e2e_smoke.py --keep        # 保留测试数据/镜像
    uv run python ../../scripts/e2e_smoke.py --require-chat  # 聊天必须有真实回复

流程：创建 -> 上传代码 -> 构建 -> 校验图 -> 发布 -> 建 thread -> 流式一条消息
      -> 再构建/发布 v2 -> 回滚到 v1。
本机默认端口：API 7101，Postgres 7103，容器 agent-builder-project-postgres。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get("API_BASE", "http://localhost:7101/api")
CODE_PATH = os.environ.get("E2E_CODE_PATH", str(ROOT / "agent-template"))
PG_CONTAINER = os.environ.get("E2E_PG_CONTAINER", "agent-builder-project-postgres")
TIMEOUT = int(os.environ.get("E2E_TIMEOUT", "300"))


def log(ok: bool | None, name: str, detail: str = "") -> None:
    tag = "[ OK ]" if ok else ("[SKIP]" if ok is None else "[FAIL]")
    print(f"{tag} {name}" + (f" — {detail}" if detail else ""))


class E2E:
    def __init__(self, require_chat: bool) -> None:
        self.client = httpx.Client(timeout=120)
        self.require_chat = require_chat
        self.failures: list[str] = []
        self.agent_id: str | None = None
        self.version_ids: list[str] = []

    def check(self, condition: bool, name: str, detail: str = "") -> bool:
        log(condition, name, detail)
        if not condition:
            self.failures.append(name)
        return condition

    def call(self, method: str, path: str, **kwargs):
        resp = self.client.request(method, f"{BASE}{path}", **kwargs)
        return resp

    def build(self, agent_id: str) -> dict:
        resp = self.call("POST", f"/agents/{agent_id}/builds", json={})
        self.check(resp.status_code == 202, "POST /builds 202", resp.text[:160])
        build = resp.json()
        deadline = time.time() + TIMEOUT
        while time.time() < deadline:
            time.sleep(3)
            cur = self.call("GET", f"/builds/{build['id']}").json()
            if cur["status"] in ("succeeded", "failed"):
                break
        else:
            self.check(False, "build finished", "timeout")
            return cur
        self.check(cur["status"] == "succeeded", "build succeeded", str(cur.get("error")))
        return cur

    def stream_chat(self, thread_id: str, text: str) -> str:
        events: list[str] = []
        payload = {"input": {"messages": [{"role": "user", "content": text}]}}
        try:
            with self.client.stream(
                "POST", f"{BASE}/threads/{thread_id}/runs/stream", json=payload
            ) as resp:
                if resp.status_code >= 400:
                    return f"http {resp.status_code}"
                event = None
                for line in resp.iter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                        if event not in events:
                            events.append(event)
                        if event in ("done", "error"):
                            if event == "error":
                                return "error event"
                            break
        except httpx.HTTPError as exc:
            return f"transport: {exc}"
        log("messages" in events, "SSE messages", ",".join(events))
        return "ok" if "messages" in events else "no messages"

    def builder_chat(self, agent_id: str, text: str) -> dict:
        sess = self.call(
            "POST", f"/agents/{agent_id}/builder/sessions", json={"title": "e2e builder"}
        )
        if sess.status_code != 201:
            self.check(False, "builder session", sess.text[:160])
            return {}
        session_id = sess.json()["id"]
        texts: list[str] = []
        done: dict = {}
        try:
            with self.client.stream(
                "POST",
                f"{BASE}/builder/sessions/{session_id}/messages/stream",
                json={"content": text},
            ) as resp:
                if resp.status_code >= 400:
                    self.check(False, "builder stream", resp.text[:160])
                    return {}
                event = None
                for line in resp.iter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        payload = json.loads(line[5:].strip())
                        if event == "text":
                            texts.append(str(payload.get("delta") or ""))
                        elif event == "error":
                            self.check(False, "builder error", str(payload)[:160])
                        elif event == "done":
                            done = payload
                            break
        except httpx.HTTPError as exc:
            self.check(False, "builder transport", str(exc))
            return {}
        files = (done.get("diff") or {}).get("files") or []
        self.check(bool("".join(texts).strip()), "builder reply", "".join(texts)[:120])
        self.check(bool(files), "builder diff", str(files)[:160])
        return done

    def cleanup(self) -> None:
        if self.agent_id:
            subprocess.run(
                [
                    "docker",
                    "exec",
                    PG_CONTAINER,
                    "psql",
                    "-U",
                    "builder",
                    "-d",
                    "builder",
                    "-c",
                    f"DELETE FROM workspace_snapshot; DELETE FROM agent WHERE id = '{self.agent_id}';",
                ],
                check=False,
                capture_output=True,
            )
        for version in self.version_ids:
            short = version.replace("-", "")[:8]
            subprocess.run(
                ["docker", "rm", "-f", f"agent-builder-agents-prod-{short}"],
                check=False,
                capture_output=True,
            )
            result = subprocess.run(
                [
                    "docker",
                    "images",
                    "-q",
                    "--filter",
                    f"label=com.agent-builder.version-id={version}",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            image_ids = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            if image_ids:
                subprocess.run(
                    ["docker", "rmi", "-f", *image_ids],
                    check=False,
                    capture_output=True,
                )
            for tag in (
                f"agent-builder/agent:{version}",
                f"builder-agent:{version}",
            ):
                subprocess.run(
                    ["docker", "rmi", "-f", tag],
                    check=False,
                    capture_output=True,
                )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="保留测试数据与镜像")
    parser.add_argument("--require-chat", action="store_true", help="聊天必须有真实回复")
    parser.add_argument("--with-builder", action="store_true", help="追加 Builder Chat（需要 sidecar + OpenCode）")
    args = parser.parse_args()

    e2e = E2E(args.require_chat)
    try:
        health = e2e.call("GET", "/health").json()
        e2e.check(health.get("status") in {"ok", "degraded"}, "health", health.get("db"))

        agent = e2e.call("POST", "/agents", json={"name": "E2E Agent"}).json()
        e2e.agent_id = agent["id"]
        e2e.check(agent.get("slug") == "e2e-agent", "create agent", agent.get("slug"))

        requirement = e2e.call(
            "PUT",
            f"/agents/{agent['id']}/requirement",
            json={
                "goal": "订单查询助手",
                "constraints": ["只读"],
                "open_questions": [],
                "assumptions": [],
                "acceptance": ["能按订单号返回状态"],
            },
        )
        confirmed = e2e.call("POST", f"/agents/{agent['id']}/requirement/confirm")
        e2e.check(
            requirement.status_code == 200 and confirmed.status_code == 200,
            "confirm requirement",
            confirmed.text[:120],
        )

        code = e2e.call(
            "POST", f"/agents/{agent['id']}/code", json={"kind": "local", "path": CODE_PATH}
        )
        e2e.check(code.status_code == 202, "upload code", f"files={code.json().get('files_count')}")

        build = e2e.build(agent["id"])
        v1 = e2e.call("GET", f"/agents/{agent['id']}/versions").json()["items"][0]
        e2e.version_ids.append(v1["id"])
        e2e.check(v1["status"] == "draft_validated", "version validated", v1["status"])

        graph = e2e.call("GET", f"/agents/{agent['id']}/versions/{v1['id']}/graph")
        graph_json = graph.json().get("graph_json", {}) if graph.status_code == 200 else {}
        e2e.check(
            len(graph_json.get("nodes", [])) >= 4,
            "get graph",
            f"nodes={len(graph_json.get('nodes', []))} subgraphs={list(graph_json.get('subgraphs', {}))}",
        )

        validate = e2e.call(
            "POST", f"/agents/{agent['id']}/versions/{v1['id']}/graph/validate"
        ).json()
        e2e.check(not validate.get("errors"), "graph validate", str(validate.get("errors")))

        release1 = e2e.call(
            "POST", f"/agents/{agent['id']}/publish", json={"agent_version_id": v1["id"]}
        )
        e2e.check(release1.status_code == 201, "publish v1", release1.text[:120])

        if args.with_builder:
            e2e.builder_chat(
                agent["id"],
                "在 agent/tools.py 末尾加一行注释 # e2e-builder，不要改其他内容",
            )

        thread = e2e.call(
            "POST", f"/agents/{agent['id']}/threads", json={"title": "e2e"}
        )
        thread_id = thread.json().get("id") if thread.status_code == 201 else None
        e2e.check(bool(thread_id), "create thread", thread.text[:160])

        if thread_id:
            chat = e2e.stream_chat(thread_id, "请帮我退款 88 元")
            require = e2e.require_chat
            e2e.check(chat == "ok" or not require, "run chat", chat)

        build2 = e2e.build(agent["id"])
        versions = e2e.call("GET", f"/agents/{agent['id']}/versions").json()["items"]
        v2 = versions[0]
        e2e.version_ids.append(v2["id"])
        e2e.check(v2["id"] != v1["id"], "second build new version", v2["status"])
        release2 = e2e.call(
            "POST", f"/agents/{agent['id']}/publish", json={"agent_version_id": v2["id"]}
        )
        e2e.check(release2.status_code == 201, "publish v2", release2.text[:120])

        rollback = e2e.call(
            "POST", f"/agents/{agent['id']}/rollback", json={"release_id": release1.json()["id"]}
        )
        active = e2e.call("GET", f"/agents/{agent['id']}/releases/active").json()
        e2e.check(
            rollback.status_code == 200 and active.get("id") == release1.json()["id"],
            "rollback to v1",
            active.get("id", "")[:8],
        )

        _ = build2
    except Exception as exc:  # noqa: BLE001
        log(False, "unexpected error", repr(exc))
        e2e.failures.append(str(exc))
    finally:
        if not args.keep:
            e2e.cleanup()

    print()
    if e2e.failures:
        print(f"FAILED: {len(e2e.failures)} -> {e2e.failures}")
        return 1
    print("PASSED: first vertical slice")
    return 0


if __name__ == "__main__":
    sys.exit(main())

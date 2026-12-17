"""构建期自动生成业务节点名 / 分支条件（Builder 内置能力）。

输入：需求卡 + 图拓扑 + 关键代码片段；输出：补全 GraphJSON 的 label/description。
代码里显式声明的 NODE_LABELS / EDGE_LABELS 优先，这里只填缺失项。
模型不可用时静默跳过，由 apply_fallbacks 兜底。
"""

from __future__ import annotations

import json
from typing import Any

import httpx

MAX_CODE_CHARS = 6000


def _prompt(graph: dict[str, Any], requirement: dict[str, Any], code: str) -> str:
    nodes = [
        {"id": n.get("id"), "name": n.get("name"), "type": n.get("type"), "parent": n.get("parent")}
        for n in graph.get("nodes") or []
    ]
    edges = [
        {"source": e.get("source"), "target": e.get("target"), "conditional": e.get("conditional")}
        for e in graph.get("edges") or []
    ]
    for ns, sub in (graph.get("subgraphs") or {}).items():
        for n in sub.get("nodes") or []:
            nodes.append({"id": n.get("id"), "name": n.get("name"), "type": "subgraph-node", "parent": ns})
        for e in sub.get("edges") or []:
            edges.append({"source": e.get("source"), "target": e.get("target"), "conditional": e.get("conditional")})

    return f"""你是业务流程分析助手。根据下面信息，为 LangGraph 流程图的每个节点起业务名称，并为每条条件边写清业务条件。

要求：
- 名称必须是业务语言，面向非技术同事；不要出现 agent/tools/node/calc 这类技术词。
- 节点名称不超过 12 个汉字；说明不超过 30 字。
- 条件边必须回答「什么情况下走这条线」，不超过 25 个汉字。
- 不要编造不存在的节点或边。
- 只输出 JSON，不要 Markdown。

需求目标：{requirement.get("goal") or "未填写"}
约束：{requirement.get("constraints") or []}
验收标准：{requirement.get("acceptance") or []}

节点：
{json.dumps(nodes, ensure_ascii=False)}

条件边：
{json.dumps(edges, ensure_ascii=False)}

代码片段：
{code[:MAX_CODE_CHARS]}

输出格式：
{{"nodes": {{"<node id>": {{"label": "...", "description": "..."}}}},
 "edges": {{"<source>-><target>": {{"label": "...", "description": "..."}}}}}}
"""


async def _chat_json(cfg: dict[str, str], prompt: str, timeout: int) -> dict[str, Any]:
    base = (cfg.get("base_url") or "").rstrip("/")
    api_key = cfg.get("api_key") or ""
    provider = (cfg.get("provider") or "ollama").lower()
    model = cfg.get("model") or ""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    async with httpx.AsyncClient(timeout=timeout) as client:
        if provider == "ollama":
            resp = await client.post(
                f"{base}/api/chat",
                headers=headers,
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0},
                },
            )
            resp.raise_for_status()
            content = (resp.json().get("message") or {}).get("content") or "{}"
        else:
            resp = await client.post(
                f"{base}/chat/completions",
                headers=headers,
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "你是业务流程分析助手，只输出 JSON。"},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                },
            )
            resp.raise_for_status()
            content = (
                (resp.json().get("choices") or [{}])[0].get("message", {}).get("content") or "{}"
            )

    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text.split("\n", 1)[1] if "\n" in text else "{}"
    return json.loads(text)


def _apply(graph: dict[str, Any], payload: dict[str, Any]) -> int:
    node_map: dict[str, Any] = payload.get("nodes") or {}
    edge_map: dict[str, Any] = payload.get("edges") or {}
    changed = 0

    def fill_node(node: dict[str, Any]) -> None:
        nonlocal changed
        if node.get("label"):
            return
        item = node_map.get(str(node.get("id"))) or node_map.get(str(node.get("name")))
        if not isinstance(item, dict) or not item.get("label"):
            return
        node["label"] = str(item["label"])[:40]
        if item.get("description"):
            node["description"] = str(item["description"])[:120]
        changed += 1

    def fill_edge(edge: dict[str, Any]) -> None:
        nonlocal changed
        if edge.get("label"):
            return
        source = str(edge.get("source"))
        target = str(edge.get("target"))
        keys = [
            f"{source}->{target}",
            f"{source}->{target.split(':')[-1]}",
            f"{source.replace('__start__', 'start').replace('__end__', 'end')}->"
            f"{target.replace('__start__', 'start').replace('__end__', 'end')}",
        ]
        item = next((edge_map.get(key) for key in keys if edge_map.get(key)), None)
        if not isinstance(item, dict) or not item.get("label"):
            return
        edge["label"] = str(item["label"])[:60]
        if item.get("description"):
            edge["description"] = str(item["description"])[:160]
        changed += 1

    for node in graph.get("nodes") or []:
        fill_node(node)
    for edge in graph.get("edges") or []:
        fill_edge(edge)
    for sub in (graph.get("subgraphs") or {}).values():
        for node in sub.get("nodes") or []:
            fill_node(node)
        for edge in sub.get("edges") or []:
            fill_edge(edge)
    return changed


async def auto_label(
    graph: dict[str, Any],
    requirement: dict[str, Any],
    code: str,
    cfg: dict[str, str],
    timeout: int = 60,
) -> tuple[dict[str, Any], int]:
    if not cfg.get("model") or not cfg.get("base_url"):
        return graph, 0
    payload = await _chat_json(cfg, _prompt(graph, requirement, code), timeout)
    return graph, _apply(graph, payload)

"""Graph 归一化 / 校验（CONTRACTS §5）。

输入是 LangGraph `get_graph(xray=True).to_json()` 的原始输出：
- 节点只有 id/type/data，子图内部节点形如 `research:planner`；
- 没有子图容器节点；
- type 是 `runnable`；
- 条件边的 `conditional` 可能为 True/None/缺省。

输出是平台 GraphJSON：带 parent / subgraphs / 映射后的 type。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

START = "__start__"
END = "__end__"

# 业务兜底名称：模板里的节点即使没有 NODE_LABELS 也不会露出技术 id
DEFAULT_LABELS = {
    START: "开始",
    END: "结束",
    "agent": "理解需求并生成回答",
    "tools": "调用业务工具",
    "calc": "计算",
    "research": "资料检索",
    "planner": "制定计划",
    "searcher": "检索资料",
    "summarizer": "汇总结论",
    "approval": "等待人工确认",
    "execute": "执行操作",
    "rejected": "拒绝并说明",
    "plan": "制定操作计划",
}
DEFAULT_DESCRIPTIONS = {
    START: "流程入口",
    END: "流程结束",
    "agent": "理解用户问题，决定直接回答还是调用工具",
    "tools": "执行实际的业务动作（查询、计算、写入等）",
    "calc": "本地计算表达式，不调用大模型",
    "research": "先检索资料，再交给主流程",
    "approval": "敏感操作前暂停，等待人工审批",
}


def _split(node_id: str) -> tuple[str | None, str]:
    if ":" in node_id:
        parent, name = node_id.split(":", 1)
        return parent, name
    return None, node_id


def _node_type(node_id: str, is_subgraph_parent: bool) -> str:
    if is_subgraph_parent:
        return "subgraph"
    if node_id == START:
        return "start"
    if node_id == END:
        return "end"
    return "node"


def _label_for(
    node_id: str, name: str, _node_type: str, labels: dict[str, str]
) -> str | None:
    for key in (node_id, name):
        if labels.get(key):
            return labels[key]
    return None


def _description_for(name: str, descriptions: dict[str, str]) -> str | None:
    return descriptions.get(name) or None


def _alias(node_id: str) -> str:
    return node_id.replace("__start__", "start").replace("__end__", "end")


def _edge_label(
    source: str,
    target: str,
    conditional: bool,
    labels: dict[str, str],
) -> str | None:
    candidates = {
        (source, target),
        (source, target.split(":")[-1]),
        (_alias(source), _alias(target)),
        (_alias(source), target.split(":")[-1]),
    }
    for src_key, dst_key in candidates:
        value = labels.get(f"{src_key}->{dst_key}")
        if value:
            return value
    return None


def _fallback_edge_label(source: str, target: str) -> str | None:
    src = source.split(":")[-1]
    dst = target.split(":")[-1]
    if dst == "tools":
        return "需要调用工具时"
    if target == END or dst == END:
        return "可直接回答时" if src == "agent" else "完成"
    if src == START and dst == "calc":
        return "输入是纯算式时"
    if src == START and dst == "agent":
        return "自然语言输入时"
    if src == "tools" and dst == "agent":
        return "工具返回后继续"
    return "满足条件时"


def apply_fallbacks(graph: dict[str, Any]) -> dict[str, Any]:
    """给自动标注后仍然缺失的节点/条件边补平台兜底名称。"""
    for node in graph.get("nodes") or []:
        if node.get("label"):
            continue
        node_type = node.get("type")
        name = str(node.get("name") or node.get("id"))
        if node_type == "start":
            node["label"] = DEFAULT_LABELS[START]
            node.setdefault("description", DEFAULT_DESCRIPTIONS[START])
        elif node_type == "end":
            node["label"] = DEFAULT_LABELS[END]
            node.setdefault("description", DEFAULT_DESCRIPTIONS[END])
        else:
            node["label"] = DEFAULT_LABELS.get(name, name)
            node.setdefault("description", DEFAULT_DESCRIPTIONS.get(name, ""))

    for ns, sub in (graph.get("subgraphs") or {}).items():
        for node in sub.get("nodes") or []:
            if node.get("label"):
                continue
            name = str(node.get("name") or node.get("id"))
            node["label"] = DEFAULT_LABELS.get(name, name)
            node.setdefault("description", DEFAULT_DESCRIPTIONS.get(name, ""))
        for edge in sub.get("edges") or []:
            if edge.get("label") or not edge.get("conditional"):
                continue
            edge["label"] = _fallback_edge_label(edge["source"], edge["target"])

    for edge in graph.get("edges") or []:
        if edge.get("label") or not edge.get("conditional"):
            continue
        edge["label"] = _fallback_edge_label(edge["source"], edge["target"])
    return graph


def graph_review(graph: dict[str, Any]) -> dict[str, Any]:
    """构建期客观结构检查，配合 Builder 的自审输出。"""
    main_nodes = [n for n in graph.get("nodes") or [] if not n.get("parent")]
    edges = graph.get("edges") or []
    subgraphs = graph.get("subgraphs") or {}
    out_degree: dict[str, int] = {}
    for edge in edges:
        out_degree[edge["source"]] = out_degree.get(edge["source"], 0) + 1
    max_out = max(out_degree.values()) if out_degree else 0
    busiest = max(out_degree, key=out_degree.get) if out_degree else None
    unlabeled_edges = [
        e for e in edges if e.get("conditional") and not e.get("label")
    ]
    advice: list[str] = []
    if len(main_nodes) > 10 and not subgraphs:
        advice.append("主图节点超过 10 个且没有子图，考虑拆分固定流程")
    if max_out >= 3:
        advice.append(f"节点 {busiest} 有 {max_out} 条出边，检查条件分支是否互相隔离")
    if unlabeled_edges:
        advice.append(f"{len(unlabeled_edges)} 条条件边缺少业务条件")
    return {
        "main_nodes": len(main_nodes),
        "edges": len(edges),
        "conditional_edges": sum(1 for e in edges if e.get("conditional")),
        "subgraphs": len(subgraphs),
        "max_out_degree": max_out,
        "busiest_node": busiest,
        "advice": advice,
    }


def normalize_graph(
    raw: dict[str, Any],
    labels: dict[str, str] | None = None,
    descriptions: dict[str, str] | None = None,
    edge_labels: dict[str, str] | None = None,
    edge_descriptions: dict[str, str] | None = None,
) -> dict[str, Any]:
    raw_nodes: list[dict[str, Any]] = list(raw.get("nodes") or [])
    raw_edges: list[dict[str, Any]] = list(raw.get("edges") or [])

    node_ids: set[str] = {str(node.get("id")) for node in raw_nodes}
    namespaces: set[str] = set()
    for node_id in node_ids:
        parent, _ = _split(node_id)
        if parent:
            namespaces.add(parent)

    labels = labels or {}
    descriptions = descriptions or {}
    edge_labels = edge_labels or {}
    edge_descriptions = edge_descriptions or {}

    nodes: list[dict[str, Any]] = []
    for node_id in sorted(node_ids):
        parent, name = _split(node_id)
        node_type = _node_type(node_id, is_subgraph_parent=False)
        nodes.append(
            {
                "id": node_id,
                "name": name,
                "type": node_type,
                "label": _label_for(node_id, name, node_type, labels),
                "description": _description_for(name, descriptions),
                "parent": parent,
            }
        )
    # 合成子图父节点
    for ns in sorted(namespaces):
        nodes.append(
            {
                "id": ns,
                "name": ns,
                "type": "subgraph",
                "label": _label_for(ns, ns, "subgraph", labels),
                "description": _description_for(ns, descriptions),
                "parent": None,
            }
        )

    main_edges: list[dict[str, Any]] = []
    subgraph_edges: dict[str, list[dict[str, Any]]] = {ns: [] for ns in namespaces}

    for edge in raw_edges:
        source = str(edge.get("source"))
        target = str(edge.get("target"))
        src_parent, _ = _split(source)
        dst_parent, _ = _split(target)
        data = edge.get("data")
        conditional = bool(edge.get("conditional")) or data is not None
        payload = {
            "source": source,
            "target": target,
            "conditional": conditional,
            "data": data if isinstance(data, (str, type(None))) else str(data),
            "label": _edge_label(source, target, conditional, edge_labels),
            "description": edge_descriptions.get(f"{source}->{target}") or edge_descriptions.get(
                f"{source}->{target.split(':')[-1]}"
            ),
        }

        if src_parent and src_parent == dst_parent:
            subgraph_edges[src_parent].append(payload)
            continue

        main_edges.append(
            {
                "source": src_parent or source,
                "target": dst_parent or target,
                "conditional": conditional,
                "data": payload["data"],
                "label": payload["label"],
                "description": payload["description"],
            }
        )

    # 去重：同 source/target/conditional/data 只留一条
    def _dedupe(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[tuple] = set()
        out: list[dict[str, Any]] = []
        for edge in edges:
            key = (
                edge["source"],
                edge["target"],
                edge["conditional"],
                edge["data"],
                edge.get("label"),
            )
            if key in seen:
                continue
            seen.add(key)
            out.append(edge)
        return out

    subgraphs: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for ns in sorted(namespaces):
        sub_nodes = [
            {
                "id": node_id,
                "name": _split(node_id)[1],
                "type": _node_type(node_id, is_subgraph_parent=False),
                "label": _label_for(
                    node_id,
                    _split(node_id)[1],
                    _node_type(node_id, is_subgraph_parent=False),
                    labels,
                ),
                "description": _description_for(_split(node_id)[1], descriptions),
                "parent": ns,
            }
            for node_id in sorted(node_ids)
            if _split(node_id)[0] == ns
        ]
        subgraphs[ns] = {"nodes": sub_nodes, "edges": _dedupe(subgraph_edges[ns])}

    return {
        "nodes": nodes,
        "edges": _dedupe(main_edges),
        "subgraphs": subgraphs,
    }


def validate_graph(graph: dict[str, Any]) -> list[str]:
    """结构校验，返回错误列表（空 = 通过）。"""
    errors: list[str] = []
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    subgraphs = graph.get("subgraphs") or {}

    if not nodes:
        errors.append("graph has no nodes")
    ids = [node.get("id") for node in nodes]
    if len(ids) != len(set(ids)):
        errors.append("duplicate node ids")
    id_set = set(ids)

    if START not in id_set:
        errors.append(f"missing {START} node")
    if END not in id_set:
        errors.append(f"missing {END} node")

    if not edges:
        errors.append("graph has no edges")

    for edge in edges:
        if edge.get("source") not in id_set:
            errors.append(f"edge source not found: {edge.get('source')}")
        if edge.get("target") not in id_set:
            errors.append(f"edge target not found: {edge.get('target')}")

    if not errors:
        adjacency: dict[str, list[str]] = {}
        for edge in edges:
            adjacency.setdefault(edge["source"], []).append(edge["target"])
        if not adjacency.get(START):
            errors.append(f"{START} has no outgoing edge")
        if not any(edge["target"] == END for edge in edges):
            errors.append(f"{END} has no incoming edge")
        seen = {START}
        queue = [START]
        while queue:
            node = queue.pop()
            for target in adjacency.get(node, []):
                if target not in seen:
                    seen.add(target)
                    queue.append(target)
        # 子图内部节点单独在 subgraphs 里校验，不参与主图可达性
        main_ids = {node["id"] for node in nodes if node.get("parent") is None}
        unreachable = sorted(main_ids - seen)
        if unreachable:
            errors.append(f"unreachable nodes: {', '.join(unreachable)}")

    for ns, sub in subgraphs.items():
        sub_nodes = sub.get("nodes") or []
        sub_ids = {node.get("id") for node in sub_nodes}
        if not sub_nodes:
            errors.append(f"subgraph {ns} is empty")
        if ns not in id_set:
            errors.append(f"subgraph {ns} has no parent node")
        for node in sub_nodes:
            if node.get("parent") != ns:
                errors.append(f"subgraph {ns} node {node.get('id')} has wrong parent")
        for edge in sub.get("edges") or []:
            if edge.get("source") not in sub_ids or edge.get("target") not in sub_ids:
                errors.append(f"subgraph {ns} edge references outside node: {edge}")

    return errors


def graph_hash(graph: dict[str, Any]) -> str:
    canonical = json.dumps(graph, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()

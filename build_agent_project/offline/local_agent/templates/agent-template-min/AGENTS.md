# AGENTS.md

> 这是这个 Agent 自己的说明书（会跟着 Agent 一起构建和交付）。
> Builder 的内部工作规则由平台注入，不要写进这里。

## 这个 Agent 做什么

<!-- 一句话说明业务目标，以及它解决什么问题。 -->

## 目录

```text
agent/graph.py    流程图入口，导出 graph / NODE_LABELS / EDGE_LABELS
agent/nodes.py    节点实现
agent/tools.py    工具列表（TOOLS）
agent/state.py    状态定义
design.json       业务设计契约（场景、流程、实现映射）
```

## 工具

<!-- 列出每个工具的业务用途、参数、返回；新增工具时同步更新。 -->

## 流程图与分支

<!-- 节点业务名称、条件边含义；新增分支时同步 NODE_LABELS / EDGE_LABELS。 -->

## 构建与验证

```bash
uv run python -c "from agent.graph import graph; print(len(graph.get_graph(xray=True).to_json()['nodes']))"
uv run python -c "from agent.tools import TOOLS; print([t.name for t in TOOLS])"
```

## 如何扩展

<!-- 新增能力时的步骤；保持 AGENTS.md 与实际代码一致。 -->

---
name: split-graph
description: 当主图节点过多、职责混杂或难以测试时使用；把一段连续节点重构为子图，并保持行为与图 JSON 可验证。
---

# split-graph

## 何时用

- 主图 > 8-12 节点，或单文件 `graph.py` 已经难以阅读。
- 一组节点是固定流程且可独立测试/复用。
- **用户明确要求拆分/拆分子模块时，直接执行拆分，不受节点数阈值限制**；即使只有 2-3 个节点也照做。
- 用户没有要求且只是 2-3 个节点、只调用一次时，不要为「看起来模块化」强拆。

## 前置条件

- 先记录拆分前基线：节点数、边数、xray id 列表、一次自检结果。
- 明确切分边界（哪些节点进子图、跨边界传哪些 state key）；用户指定边界时按用户指定，
  未指定时按节点职责选最合理边界并实施（不要因为节点少而拒绝拆分）。

## 步骤

1. 记录基线：

```bash
uv run python -c "from agent.graph import graph; j=graph.get_graph(xray=True).to_json(); print(len(j['nodes']), len(j['edges'])); print(sorted(n['id'] for n in j['nodes']))"
```

2. 新建 `agent/subgraphs/<name>.py`，把选中节点及内部边搬过去；状态只保留需要的字段，
   `messages` 继续用 `Annotated[list, add_messages]`。

3. 在 `agent/graph.py` 用 `builder.add_node("<name>", <name>_graph)` 替换原节点，
   保留跨边界边（如 `research → agent`）。

4. 若状态字段名变化，加一个适配节点或在子图入口做映射，不要静默丢字段。

## 验收

```bash
uv run python -c "from agent.graph import graph; j=graph.get_graph(xray=True).to_json(); print(len(j['nodes']), len(j['edges'])); print([i for i in sorted(n['id'] for n in j['nodes']) if ':' in i])"
# 期望：出现 '<name>:' 前缀；节点数 = 拆前 - 被移动节点数 + 子图内部节点数

uv run python -m agent.graph >/dev/null && echo graph_json_ok
# 期望：graph_json_ok
```

按 `test` skill 再跑一遍 import / 图 / 工具；用户要求真实运行时再跑 `self-test`。
`NODE_LABELS` 里记得给新的父节点补业务名。

## 常见错误

- 搬节点时丢了 `add_messages` reducer：历史消息被覆盖。
- 子图与父图 state 字段不兼容：运行时报缺少 key。
- 边仍指向已删除的旧节点：编译报 unknown node。
- 拆完没更新 `langgraph.json`（若新增了独立图）。
- 只验证 import，不跑一次真实 invoke：跨边界状态问题漏掉。

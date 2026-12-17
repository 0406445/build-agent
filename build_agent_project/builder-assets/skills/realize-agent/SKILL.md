---
name: realize-agent
description: 把 design.json 的业务场景/Stage 映射成节点、工具、子图、state，并回写 implementation_map。用于 Design 完成之后、写代码之前。
---

# realize-agent

## 输入

- 工作区 `design.json` 的 contract/scenarios/flows
- 现有 `agent/graph.py`、`nodes.py`、`tools.py`、`state.py`

## 决策顺序

1. **先定 state**：场景间要共享什么（如 `last_city`、`recent_cities`）；用明确字段，不靠消息文本猜。
2. **再定节点**：一个业务动作 = 一个节点；不要把检索+计算+格式化塞进一个节点。
3. **再定工具**：外部数据/计算放 `tools.py`，返回 dict；工具名用业务动词。
4. **再定分支**：每个 Stage 的失败/等待要落到条件边；条件写进 `EDGE_LABELS`。
5. **最后定子图/子 Agent**：固定流程可复用、主图 > 8-12 节点、或**用户明确要求拆分/新建子 Agent** 时拆；
   拆完在 `agent/subgraphs/<name>.py` 或 `agent/agents/<name>.py` 中导出编译图并在主图挂载，或包成 tool 供主 Agent 调用（见 `create-agent`）。

## 回写

在 `design.json` 里**更新** `implementation_map`（一个 stage 一行，不要重复 key）：

```json
"implementation_map": [
  {"stage": "识别城市", "owner": "agent 节点", "status": "done", "evidence": "smoke -> 12 passed"},
  {"stage": "查询天气", "owner": "tools.weather_lookup", "status": "done", "evidence": "smoke -> 北京天气返回 12℃"},
  {"stage": "历史天气", "owner": "-", "status": "out_of_scope"}
]
```

- 每个 active 场景的每个 Stage 必须有一行；
- `status` 只用：`done` / `needs_realization` / `out_of_scope`；
- 没实现的写 `needs_realization`，不要假装 done；
- `status="done"` 必须带 `evidence`（实际执行的命令 + 结果摘要）；
- 拆了子图的写 `subgraph:research` 这类 owner。

## 验收

```bash
uv run python -c "from agent.graph import graph; j=graph.get_graph(xray=True).to_json(); print(len(j['nodes']), len(j['edges']))"
uv run python -c "import json; d=json.load(open('design.json')); print([(r['stage'], r['status']) for r in d['implementation_map']])"
```

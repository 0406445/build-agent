# fixtures/graph

| 文件 | 来源 | 用途 |
|---|---|---|
| `agent_raw_xray.json` | `cd agent-template && uv run python -c "import json;from agent.graph import graph;print(json.dumps(graph.get_graph(xray=True).to_json(),indent=2))"` 的真实输出 | 后端归一化单测输入 |
| `agent_normalized.json` | 对上面的 raw 执行 `apps/api/app/services/graph_normalize.py::normalize_graph`（CONTRACTS §5） | 前端渲染 / E2E mock（即 `GraphResponse.graph_json`） |

要点：raw 的 type 全为 `runnable`，没有 `research` 容器节点，跨子图边是 `__start__ -> research:planner`、`research:summarizer -> agent`。
normalized 主图节点 `__start__/research/agent/tools/__end__`，`subgraphs.research` 含 planner/searcher/summarizer，`agent -> tools`、`agent -> __end__` 为条件边（`data` 为 null，因为 raw 边上没有 label）。

`agent-template` 的图变化后需重新生成这两份文件。

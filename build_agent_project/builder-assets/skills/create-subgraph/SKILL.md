---
name: create-subgraph
description: 当一段固定流程需要复用、独立测试或让前端下钻展示时使用；把节点放进 agent/subgraphs/<name>.py 并以 namespace 挂到主图。
---

# create-subgraph

## 何时用

- 主图节点 > 8-12，或一组节点职责独立（研究/写作/审核）。
- 需要复用、独立测试、独立权限/状态，或前端下钻。
- **用户明确要求拆分/新建子模块/新建子 Agent 时直接创建，不受 8-12 阈值限制**；
  如果新建的是有独立节点的子 Agent（多 Agent 协作），读 `create-agent` 获取主模块调用模式。

## 前置条件

- 用户未明确要求拆分时，先确认这段流程不是「单个能力」（那应该是 tool）。
- 子图状态字段与父图有明确映射；`messages` 用 `add_messages`。

## 步骤

1. 新建 `agent/subgraphs/<name>.py`：

```python
from typing import Annotated, TypedDict
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

class NameState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    result: str

def step_one(state): return {"result": "..."}

builder = StateGraph(NameState)
builder.add_node("step_one", step_one)
builder.add_edge(START, "step_one")
builder.add_edge("step_one", END)
name_graph = builder.compile()
```

2. 在 `agent/graph.py` 挂载（namespace 用变量名，不要复制内部节点），并在主图里把前后节点接好：

```python
from agent.subgraphs.name import name_graph

builder.add_node("name", name_graph)
builder.add_edge("agent", "name")   # 入口：按实际流程改
builder.add_edge("name", "agent")   # 出口：按实际流程改
```

3. 保证子图有入口边和出口边；在 `NODE_LABELS` 里给父节点 `name` 一个业务名（如 `"name": "资料检索"`）。

## 验收

```bash
uv run python -c "from agent.graph import graph; ids=[n['id'] for n in graph.get_graph(xray=True).to_json()['nodes']]; print([i for i in ids if i.startswith('name:')])"
# 期望：['name:step_one']

uv run python -c "from agent.graph import graph; j=graph.get_graph(xray=True).to_json(); print(len(j['nodes']), len(j['edges']))"
# 期望：与改动前不同属预期（子图节点以 name: 前缀展开）

uv run python -m agent.graph >/dev/null && echo graph_json_ok
# 期望：graph_json_ok
```

平台归一化后，`name` 会合成父节点并出现在 `subgraphs.name`（见 `docs/CONTRACTS.md` §5）。

## 常见错误

- 忘记 `compile()`：`add_node` 收到 builder 而不是图。
- 子图状态缺父图字段：跨边界传值时 KeyError/丢消息。
- namespace 重名：两个子图都叫 `research`，归一化后合并。
- 只挂节点不连边：子图不可达，xray 里孤立。
- 改名已有 namespace：图拓扑/hash 变化，前端快照对不上。

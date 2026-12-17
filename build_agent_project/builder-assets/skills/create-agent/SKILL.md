---
name: create-agent
description: 当用户要求新建子 Agent / 多 Agent 协作 / 让主模块调用新的 Agent 模块，或明确要求主动拆分出独立子模块时使用；在当前工作区内新建可独立运行的子 Agent，并接入主图。
---

# create-agent

## 何时用

- 用户明确说「新建一个子 Agent / 新建专家 Agent，让主 Agent 调用 / 拆成多个 Agent」；
- 用户明确要求拆分，且拆出的模块需要有独立节点、独立提示词或独立工具；
- 主流程存在明显独立的职责域（研究、审核、执行等），适合由主模块委派。

> 用户明确要求拆分时**直接执行**，不受主图 8-12 节点阈值限制，也不要因为只有 2-3 个节点而拒绝。
> 不要为此新建独立工作区或新平台 Agent 记录；新 Agent 模块放在当前工作区的 `agent/` 下，由主图调用。

## 选择接入方式

| 方式 | 适用场景 | 主模块怎么调用 |
|---|---|---|
| A. 子图节点挂载（推荐） | 主流程需要路由到子 Agent，并希望在流程图里看到 `subgraphs.<name>` | `builder.add_node("<name>", <name>_graph)` + 边/条件边 |
| B. 包装成工具 | 主 Agent 需要自主决定是否调用、把子 Agent 当能力使用 | 在 `agent/tools.py` 用 `@tool` 调子 Agent，加入 `TOOLS` |
| C. 独立图注册 | 用户还需要单独运行/验证该子 Agent | `langgraph.json` 的 `graphs` 新增条目；主模块仍用 A 或 B 调用 |

## 方式 A：子图节点挂载（推荐）

1. 新建 `agent/subgraphs/<name>.py`（也可放 `agent/agents/<name>.py`），导出编译后的 `<name>_graph`：

```python
from typing import Annotated, TypedDict
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

class ResearchState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    research_result: str

def plan(state: ResearchState) -> dict:
    return {"research_result": "..."}

def search(state: ResearchState) -> dict:
    # 外部调用/模型在函数内惰性创建，不要在 import 阶段读 key
    return {"research_result": "..."}

builder = StateGraph(ResearchState)
builder.add_node("plan", plan)
builder.add_node("search", search)
builder.add_edge(START, "plan")
builder.add_edge("plan", "search")
builder.add_edge("search", END)
research_graph = builder.compile()
```

2. 在主图 `agent/graph.py` 挂载并连接：

```python
from agent.subgraphs.research import research_graph

builder.add_node("research", research_graph)
builder.add_conditional_edges(
    "agent",
    route_after_agent,  # 返回 "research" / "tools" / END
    {"research": "research", "tools": "tools", END: END},
)
builder.add_edge("research", "agent")
```

3. 同步 `NODE_LABELS` / `NODE_DESCRIPTIONS` / `EDGE_LABELS`，给父子节点业务名称。
4. 若主图与子图 state 字段不一致，加适配节点做输入/输出映射，不要静默丢字段；
   `messages` 使用 `add_messages`，子图返回后主图可继续对话。

## 方式 B：包装成工具调用

1. 新建 `agent/agents/<name>.py`，导出子 Agent 图/调用函数；
2. 在 `agent/tools.py` 中包成 `@tool` 并加入 `TOOLS`：

```python
@tool
def ask_research_agent(query: str) -> dict:
    """把需要外部资料调研的问题交给研究子 Agent。"""
    from agent.agents.research import run_research_agent

    return run_research_agent(query)

TOOLS = [*TOOLS, ask_research_agent]
```

- 工具的 docstring 与 `Args:` 必须完整，返回 dict；
- 子 Agent 的模型、HTTP client 等在函数内部惰性创建，import 阶段不读密钥、不建连接；
- 子 Agent 出错/空结果要返回明确 `{"error": ...}`，不要抛异常拖垮主图。

## 方式 C：独立图注册（按需）

如果用户希望该子 Agent 也能作为独立图验证/调用，在 `langgraph.json` 的 `graphs` 增加条目：

```json
{
  "graphs": {
    "agent": "./agent/graph.py:graph",
    "research_agent": "./agent/agents/research.py:research_graph"
  }
}
```

- 保持 `dependencies: ["."]` 不变；
- 图对象必须是模块级变量（如 `research_graph`），模块 import 阶段不能需要 key；
- 平台 Run Chat 默认运行主图 `agent`，主模块调用子 Agent 仍按方式 A/B 接入。

## 验收

```bash
# 主图 import + 图结构
uv run python -c "import agent.graph, agent.tools; print('import_ok')"
uv run python -c "from agent.graph import graph; j=graph.get_graph(xray=True).to_json(); print(len(j['nodes']), len(j['edges'])); print([n['id'] for n in j['nodes'] if ':' in n['id']])"
# 方式 A 期望看到 '<name>:' 前缀子图节点；方式 B 期望工具枚举包含新工具
uv run python -c "from agent.tools import TOOLS; print([t.name for t in TOOLS])"
uv run python -m agent.graph >/dev/null && echo graph_json_ok
```

- 无 key 环境下 import / get_graph 必须成功；
- 更新 `design.json` 的 `implementation_map` 与工作区 `AGENTS.md`，给父节点补 `NODE_LABELS`；
- 用户要求真实运行时验证时用 `self-test`。

## 常见错误

- 只新建文件却没接到主图/TOOLS：子 Agent 不可达，xray 里看不到；
- `add_node` 传了 builder 而不是编译后的 graph（忘了 `.compile()`）；
- 两个子图使用同一 namespace，平台归一化后合并；
- 共享 messages 但忘了 `add_messages` reducer，历史消息被覆盖；
- 在 import 阶段创建模型/读 env/建连接，导致无 key 构建失败；
- 已发布过的 namespace 随意改名，导致图拓扑与快照不一致。

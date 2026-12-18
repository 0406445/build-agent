---
name: add-hitl
description: 当敏感操作（退款、转账、删除）需要在执行前暂停并等待人工批准时使用；用 langgraph interrupt/Command(resume) 和 checkpointer 实现。
---

# add-hitl

## 何时用

- 图要在某个节点暂停，等前端/用户批准后继续。
- 需要批准与拒绝两条明确分支，且恢复后不重复跑前面的节点。

## 前置条件

- 当前模板**没有** `agent/graph_hitl.py`：要新建这个文件（或在主图加审批节点），
  然后在 `langgraph.json` 的 `graphs` 里注册 `"agent_hitl": "./agent/graph_hitl.py:graph_hitl"`。
- 平台入口的图**不要**绑定 checkpointer：Aegra 会注入 Postgres checkpointer。
- 本地 smoke 可以另编一个带 `InMemorySaver` 的图，不要把它当作平台入口。

## 步骤

1. 状态加字段：

```python
class State(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    approved: bool | None
    pending_action: dict | None
```

2. 敏感动作节点写 `pending_action`；审批节点调用 `interrupt`：

```python
from langgraph.types import interrupt

def approval(state):
    action = state.get("pending_action") or {}
    decision = interrupt({"action": action.get("action"), "amount": action.get("amount")})
    approved = bool(decision.get("approved")) if isinstance(decision, dict) else bool(decision)
    return {"approved": approved}
```

3. 条件边分流；平台入口不绑定 saver（`builder` 保留为模块级变量，方便本地 smoke）：

```python
builder.add_conditional_edges(
    "approval",
    lambda s: "execute" if s.get("approved") else "rejected",
    {"execute": "execute", "rejected": "rejected"},
)
# 平台入口：不绑定 saver，由 Aegra 注入
graph_hitl = builder.compile()
```

4. 若新增独立图，在 `langgraph.json` 的 `graphs` 注册；不要改 `dependencies` 格式。

## 验收

```bash
uv run python -c "from agent.graph_hitl import graph_hitl; print(sorted(n['id'] for n in graph_hitl.get_graph(xray=True).to_json()['nodes']))"
# 期望：包含 approval / execute / rejected 之类的节点，且可 import

uv run python -c "
from langgraph.checkpoint.memory import InMemorySaver
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from agent.graph_hitl import builder
local = builder.compile(checkpointer=InMemorySaver())
c = {'configurable': {'thread_id': 't1'}}
r = local.invoke({'messages': [HumanMessage(content='退款 88 元')]}, config=c)
print('interrupt_ok=', '__interrupt__' in r)
r = local.invoke(Command(resume=True), config=c)
print('approved=', r.get('approved'))
"
# 期望：interrupt_ok=True，恢复后 approved=True
```

> 平台入口不绑 saver，所以本地 smoke 必须用上面的 `local`（带 `InMemorySaver`）；
> 单个功能/节点直接在本地测试；只有完整 Agent 真实运行时行为才在用户明确要求时用 `self-test` 验证。

## 常见错误

- 平台入口绑了 `InMemorySaver`：生产 thread 重启后丢中断状态（Aegra 已注入 Postgres checkpointer）。
- 在 `interrupt` 前做副作用（发消息、扣款）：恢复时可能重复执行。
- 恢复用了新 `thread_id`：从头发起，拿不到暂停点。
- payload 含不可序列化对象：SSE/checkpoint 序列化失败。
- 新建了 `graph_hitl.py` 却忘了在 `langgraph.json` 注册。

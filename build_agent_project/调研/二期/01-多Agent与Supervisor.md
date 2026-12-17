# 二期 01：多 Agent / Supervisor / Handoff

> 一期只做 Single Agent。二期再考虑多 Agent；仍用 LangGraph 原生原语，不依赖已归档的 `langgraph-supervisor`。

---

## 1. 目标

- 支持 Supervisor（主管 + Worker）；
- 支持 Handoff（专家直接和用户对话）；
- 支持 Hierarchical（团队/子图）；
- 支持 Parallel / Map-Reduce；
- 图仍然能通过 `get_graph(xray=True).to_json()` 展示；
- 运行态能高亮 Agent/Handoff/节点。

---

## 2. 模式

| 模式 | 做法 | 用途 |
|---|---|---|
| Supervisor（子 Agent 作为 Tool） | 主管 `create_agent` + Worker 包 `@tool` | 多领域分派、Worker 不直面用户 |
| Supervisor Graph | 主管节点 + Worker 节点 + `Command(goto=...)` | 需要显式可视化路由 |
| Handoff / Swarm | handoff tool 返回 `Command(goto=peer, graph=Command.PARENT)` + `active_agent` | 专家直接和用户对话/接力 |
| Hierarchical | 团队作为 subgraph，嵌套 supervisor | 团队多、按域分组 |
| Parallel | `Send` fan-out + join/reducer | 独立子任务/多文档 |
| Debate / Critic | 生成/批评节点 + 轮次 + 终止 | 高质量评审 |

---

## 3. 关键实现

### 3.1 Supervisor

```python
def make_worker_tool(name, worker_graph):
    @tool(name=f"delegate_to_{name}", description=...)
    async def delegate(task: str, config: RunnableConfig) -> str:
        result = await worker_graph.ainvoke(
            {"messages": [{"role": "user", "content": task}]},
            config=child_config(config),
        )
        return result["messages"][-1].text
    return delegate
```

- 主管只拿任务包/摘要，不拿整段历史；
- Worker 返回最终报告；
- 主管决定 END。

### 3.2 Handoff

```python
return Command(
    goto=peer,
    graph=Command.PARENT,
    update={
        "messages": [ToolMessage(..., tool_call_id=...)],
        "active_agent": peer,
        "handoff": {"from": current, "to": peer, "reason": reason},
    },
)
```

- 状态存 `active_agent`；
- 下一轮从 active agent 继续；
- handoff 矩阵限制谁能转给谁；
- 循环检测/最大轮次。

### 3.3 图展示

- `get_graph(xray=True).to_json()` 会展开子图；
- `Command` 动态路由可能画不全：用 `Command[Literal[...]]`/`destinations`/path_map；
- 运行时用 SSE `tasks`/`custom` 事件补全实际 handoff 路径；
- UI：Agent 卡片/Handoff 边/泳道时间线。

---

## 4. 上下文/终止

- Handoff Payload：from/to/reason/task/summary/artifacts/budget；
- 每个 Agent 有 max_tokens/max_turns；
- 团队有 max_turns/token budget/fallback；
- 循环检测（重复 handoff/无进展）；
- 人工接管。

---

## 5. 评估

- 路由准确率；
- Handoff 成功率/跨轮正确性；
- 任务成功率；
- 平均轮次/Token/成本；
- 死循环/fallback/人工接管率。

---

## 6. 里程碑

1. Supervisor + 2 Worker（最小）；
2. Handoff（2 Agent，active_agent）；
3. Hierarchical（2 层）；
4. Parallel/Map-Reduce；
5. 团队级图/时间线/评测；
6. Debate/Critic（可选）。

---

## 7. 风险

| 风险 | 缓解 |
|---|---|
| 路由错 | 结构化输出 + 目标校验 + fallback |
| 死循环 | max_turns + handoff 计数 + 禁止回传 |
| 上下文丢失 | payload/artifacts/history_ref |
| 成本爆炸 | 逐 Agent 预算 + 小模型路由 |
| 图不全 | path_map/`Command[Literal]` + 运行时补全 |

> 参考：LangGraph 多 Agent 文档、`Command` handoff、subagents pattern；`langgraph-supervisor` 已归档，不用。

---
name: review-graph
description: 每次实现完需求后，自审流程图的节点职责、条件分支隔离、子图拆分、状态耦合和失败路径；发现该拆未拆时本轮直接拆。
---

# review-graph

## 何时用

每轮 Builder 交付前（有实现变更时）；或用户问「结构合理吗 / 要不要拆子图」。

## 检查清单

1. 一个节点是否承担了多个业务动作？（检索 + 计算 + 格式化塞在一起）
2. 条件分支是否单一、可命名、有兜底？分支之间是否互相污染？
3. 主图节点是否 > 8-12，或存在可复用固定流程？
4. 节点之间是否靠明确的 state 字段传递？有没有靠消息文本猜状态？
5. 外部失败/超时/空结果是否有独立分支或降级？
6. `NODE_LABELS` / `EDGE_LABELS` 是否业务化？条件是否写清「什么情况下走这条线」？

## 命令

```bash
uv run python -c "from agent.graph import graph; j=graph.get_graph(xray=True).to_json(); print(len(j['nodes']), len(j['edges'])); print(sorted(n['id'] for n in j['nodes']))"
uv run python -c "from agent.graph import NODE_LABELS, EDGE_LABELS; print(NODE_LABELS); print(EDGE_LABELS)"
```

## 拆分阈值

- 主图 > 8-12 节点 → 拆；
- 一段固定流程可复用/可独立测试 → 拆；
- 用户明确要求「拆分 / 拆成子模块 / 新建子 Agent」→ **直接拆，不受阈值限制**，即使只有 2-3 个节点；
- 2-3 个节点、只被调用一次、且用户没有要求拆 → 不为拆而拆。

发现「该拆没拆」时，**本轮直接拆**（读 `split-graph`；需要新建子 Agent 时读 `create-agent`），不要留给下一次。

## 交付

在「本轮总结」的「自审」行写三段：

- **自审结论**：通过 / 建议拆分
- **拆分点（如有）**：哪个流程应该拆成子图，为什么
- **本轮已处理**：如果应该拆，本轮是否已经拆；如果没拆，说明收益/成本取舍

# 二期规划总览

> 二期 = **一期跑通之后**才做的事。  
> 一期见 [`../一期/README.md`](../一期/README.md)。  
> 二期内容独立放在本目录，避免污染一期范围。

---

## 1. 二期原则

1. **不反向影响一期**：Aegra 运行时、`get_graph()` 图 API、代码构建/版本保持稳定。
2. **Feature flag / 新分支**：二期功能默认关闭。
3. **先评估后开发**：每项先写“是否值得/工作量/风险”，再排期。
4. **不重复造轮子**：能复用 LangGraph/Aegra/Langfuse/React Flow 就不自研。

---

## 2. 二期主题

| # | 主题 | 文档 | 优先级 | 依赖 |
|---|---|---|---|---|
| 1 | 多 Agent / Supervisor / Handoff | [`01-多Agent与Supervisor.md`](./01-多Agent与Supervisor.md) | P1 | 一期 Single Agent 稳定 |
| 2 | Agent Ops Dashboard | [`02-AgentOps看板.md`](./02-AgentOps看板.md) | P1 | 一期 Run/Trace metadata 完整 |
| 3 | 高级 RAG / 数据清洗 | [`03-高级RAG与数据清洗.md`](./03-高级RAG与数据清洗.md) | P2 | 用户代码/知识库需求 |
| 4 | 代码沙箱 / 代码 Agent | [`04-代码沙箱与代码Agent.md`](./04-代码沙箱与代码Agent.md) | P2 | 容器/安全能力 |
| 5 | A2A / Marketplace / 多租户 | [`05-A2A与Marketplace.md`](./05-A2A与Marketplace.md) | P3 | 产品化/商业化 |
| 6 | Langflow / 可视化编辑评估 | [`06-Langflow评估.md`](./06-Langflow评估.md) | 观察 | 只有“可视化编辑”成为硬需求才做 |

---

## 3. 二期入口条件

- 一期 Single Agent 已稳定运行；
- 代码构建/版本/回滚可用；
- `get_graph(xray=True).to_json()` 图展示可用；
- Aegra run/stream/trace 稳定；
- 有真实使用反馈，明确二期优先级。

---

## 4. 二期出口标准（每项）

- 有独立文档/设计；
- 有 feature flag；
- 有测试/验收；
- 不影响一期核心路径；
- 有回滚方案。

---

## 5. 二期不要做

- 不要为了“多 Agent”而重写运行时；
- 不要为了 Dashboard 自研 BI；
- 不要为了 RAG 重写文档解析器；
- 不要为了可视化编辑 fork Langflow；
- 不要引入多租户/SSO，除非真的对外服务。

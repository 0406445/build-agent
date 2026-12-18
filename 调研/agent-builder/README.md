# Builder Chat + LangGraph + Aegra 平台调研（重新规划版）

> 更新时间：2026-12-13  
> 当前结论：**Builder Chat 用 coding agent 写 LangGraph 代码；Aegra 必须；平台只读展示流程图；一期只做 Single Agent。**  
> 单租户、自用、开源、Ollama Cloud 优先。

---

## 1. 新版结构

| 目录 | 内容 |
|---|---|
| [`一期/`](./一期/README.md) | **当前要做的**：Builder Chat 写代码 + Aegra 运行 + 只读流程图 + Run Chat/Trace + Ollama Cloud |
| [`二期/`](./二期/README.md) | **一期之后再做**：多 Agent/Supervisor、Dashboard、高级 RAG、代码沙箱、A2A/Marketplace、Langflow 评估 |
| [`历史/`](./历史/README.md) | **旧版文档，历史参考**；不再作为当前方案 |

---

## 2. 一期一句话

```text
Builder Chat（Chat + Code/Diff + Graph 预览）
  → OpenCode SDK / 沙箱 workspace / AGENTS.md + Skills
  → build / get_graph / run_test / publish

用户 LangGraph 代码
  → Docker 构建（代码 + 依赖 + Aegra）
  → Aegra（threads/runs/streaming/checkpoint/HITL）
  → get_graph(xray=True).to_json()
  → React Flow 只读流程图
  → Run Chat + SSE 节点高亮
  → Langfuse Trace
```

**两个核心：Builder Chat 写代码；Aegra 跑 Agent。**

---

## 3. 一期做什么

- **Builder Chat**：coding agent 写/改 LangGraph 代码；Skill 为主、知识库为辅；
- **Builder Runtime**：OpenCode SDK 优先；沙箱 workspace；AGENTS.md + Skills；
- **平台工具**：build / get_graph / run_test / publish / inspect；
- **工具系统**：`TOOLS` 约定、MCP、工具测试、工具卡；
- **图的拆分**：主图 + 子图；展开/下钻；运行时高亮；
- 代码项目/版本；Docker 构建；每版本一个 Aegra；
- React Flow 只读流程图；Run Chat + SSE + 节点高亮；
- Run 列表/详情；Langfuse Trace；版本/回滚；
- Ollama Cloud；单租户本地访问；可选 HITL。

## 4. 一期不做什么（都在二期）

- 多 Agent / Supervisor / Handoff；
- Dashboard；
- 高级 RAG/数据清洗；
- 任意代码工具/代码 Agent；
- A2A/Marketplace/多租户；
- Langflow / 可视化拖拽编辑 / GraphSpec。

---

## 5. 一期文档

- [`一期/README.md`](./一期/README.md) — 总览
- [`一期/01-范围与需求.md`](./一期/01-范围与需求.md) — 需求/验收/非目标
- [`一期/02-架构方案.md`](./一期/02-架构方案.md) — Builder Chat + Aegra、构建、图、UI、数据模型、部署
- [`一期/03-实施计划.md`](./一期/03-实施计划.md) — 7 天验证 + 6-10 周计划
- [`一期/04-选型与事实核查.md`](./一期/04-选型与事实核查.md) — 选型/许可证/API
- [`一期/05-决策记录.md`](./一期/05-决策记录.md) — ADR
- [`一期/06-前端页面规划.md`](./一期/06-前端页面规划.md) — 页面/路由/组件/图渲染/实施顺序
- [`一期/07-Chat实现方案.md`](./一期/07-Chat实现方案.md) — 运行 Chat 的 SSE/消息/工具/中断/图同步
- [`一期/08-BuilderChat设计.md`](./一期/08-BuilderChat设计.md) — Builder Chat：coding agent SDK、Skill/AGENTS.md、沙箱、工具
- [`一期/09-工具与图的拆分.md`](./一期/09-工具与图的拆分.md) — 工具约定/测试/MCP；子图拆分、嵌套图、下钻
- [`一期/10-运行验证环境.md`](./一期/10-运行验证环境.md) — Builder 的 build/run_test/sandbox、冒烟运行、日志/Trace
- [`一期/11-Builder流程与需求引导.md`](./一期/11-Builder流程与需求引导.md) — Builder 核心：需求引导/审核/闭环/设计/门禁
- [`一期/12-草稿与发布.md`](./一期/12-草稿与发布.md) — Build=草稿、Publish=发布、回滚、版本不可变
- [`一期/13-并行开发与分工.md`](./一期/13-并行开发与分工.md) — OpenCode 多 Agent + Kiro CLI、共享工作区、集成

## 6. 二期文档

- [`二期/README.md`](./二期/README.md) — 二期总览/入口条件
- [`二期/01-多Agent与Supervisor.md`](./二期/01-多Agent与Supervisor.md)
- [`二期/02-AgentOps看板.md`](./二期/02-AgentOps看板.md)
- [`二期/03-高级RAG与数据清洗.md`](./二期/03-高级RAG与数据清洗.md)
- [`二期/04-代码沙箱与代码Agent.md`](./二期/04-代码沙箱与代码Agent.md)
- [`二期/05-A2A与Marketplace.md`](./二期/05-A2A与Marketplace.md)
- [`二期/06-Langflow评估.md`](./二期/06-Langflow评估.md)

---

## 7. 历史文档（已归档）

旧版多轮讨论文档已移到 [`历史/`](./历史/README.md)：

- `历史/01-需求拆解与差距分析.md`
- `历史/02-开源框架与选型.md`
- `历史/03-架构方案与实施路线.md`
- `历史/04-参考链接与事实核查.md`
- `历史/05-关键决策ADR.md`
- `历史/06-LangSmith对标与Dashboard方案.md`
- `历史/07-Langflow-LangGraph-Aegra组合评估.md`
- `历史/08-代码优先LangGraph与流程图方案.md`

> 旧版内容与当前“Aegra 必须 + 代码优先 + 只读图”有冲突，**不要按旧版实施**；实施以 `一期/` 为准。

---

## 8. 下一步

先做 [`一期/03-实施计划.md`](./一期/03-实施计划.md) 的 **7 天验证**：

1. 手写一个 LangGraph Agent；
2. Docker 构建 + `import graph`；
3. Aegra 起服务 + thread/run/stream；
4. `get_graph(xray=True).to_json()`；
5. React Flow 只读渲染；
6. Chat + 节点高亮；
7. Langfuse Trace。

通过后再进入 4-6 周 MVP。

---

## 9. 仍需确认

1. 代码来源：本地目录、ZIP、Git？（MVP 先选一个）
2. Langfuse：Cloud 还是 Docker 自托管？
3. 首发只做 Ollama Cloud，还是也要本地 Ollama？
4. 是否需要 HITL（审批/恢复）？
5. 团队人数/期望时间？

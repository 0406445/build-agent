# 一期方案：Builder Chat + Aegra + 只读流程图

> 更新时间：2026-12-13  
> 一期目标：**用户通过 Builder Chat 让 coding agent 写 LangGraph 代码；平台构建后用 Aegra 跑起来；用户能看到流程图和运行状态。**  
> 约束：**单租户、自用、开源、Single Agent、Ollama Cloud 优先。**

---

## 1. 一期结论

**两个核心：Builder Chat 写代码；Aegra 跑 Agent。**

一期技术栈：

```text
Builder Chat（Chat + Code/Diff + Graph 预览）
  → Builder Runtime（OpenCode SDK 优先）
  → 沙箱 workspace + AGENTS.md + Skills
  → 平台工具：build / get_graph / run_test / publish

用户 LangGraph 代码
  → Docker 构建（代码 + 依赖 + Aegra）
  → Aegra（threads/runs/streaming/HITL/checkpoint/queue）
  → get_graph(xray=True).to_json() / Aegra graph API
  → React Flow 只读流程图
  → Run Chat + SSE 节点高亮
  → Langfuse Trace
```

- **Builder Chat**：coding agent 在工作区写/改 LangGraph 代码；Skill 为主，知识库为辅。
- **Aegra**：运行时，省掉 threads/runs/streaming/queue/checkpoint/HITL/Agent Protocol 的大量代码和坑。
- **LangGraph**：用户/Builder Chat 写；平台不生成 GraphSpec。
- **React Flow**：只读展示 `get_graph()` 的结果。
- **Langfuse**：Trace。
- **Ollama Cloud**：首发模型。
- **PostgreSQL + Redis**：Aegra 需要。
- **Docker Compose**：单机部署。

---

## 2. 一期范围

### 做

1. **Builder Chat**：Chat + Code/Diff + Graph 预览；coding agent 写/改代码；
2. **Builder Runtime**：OpenCode SDK 优先；沙箱 workspace；AGENTS.md + Skills；
3. **平台工具**：build / get_graph / run_test / publish / inspect；
4. 代码项目/版本（本地目录/ZIP/Git 三选一，MVP 先选一个）；
5. Docker 构建 + `import graph` 校验；
6. Aegra 运行实例（每个 Agent 版本一个容器）；
7. `get_graph(xray=True).to_json()` + Aegra graph API；
8. React Flow 只读流程图；
9. Run Chat + SSE + 运行态节点高亮；
10. Run 列表/详情/取消/重试；
11. Langfuse Trace 深链；
12. 版本/回滚；
13. 单租户本地账号或反向代理；
14. Ollama Cloud Provider + 模型能力；
15. 可选：HITL 审批。

### 不做（放到 `../二期/`）

- 多 Agent / Supervisor / Handoff / Hierarchical / Parallel；
- Agent Ops Dashboard；
- 高级 RAG/数据清洗平台；
- 任意代码工具/代码 Agent（Builder Chat 是写 LangGraph 代码，不是平台执行任意代码片段）；
- A2A / Marketplace / 多租户 / SSO / 计费；
- Langflow / 可视化拖拽编辑 / GraphSpec。

---

## 3. 一句话架构

```text
┌──────────────────────────────┐
│ Web                          │
│  Builder Chat + Code/Diff    │
│  Graph + Run Chat + Runs     │
└──────────────┬───────────────┘
               │
┌──────────────▼───────────────┐      ┌─────────────────────┐
│ Control Plane (FastAPI)      │─────▶│ Builder Runtime     │
│ build/version/graph/proxy    │◀─────│ OpenCode SDK        │
└──────────────┬───────────────┘      │ sandbox workspace   │
               │                      │ skills/AGENTS.md    │
               │                      └──────────┬──────────┘
               │                                 │ build/get_graph/test/publish
┌──────────────▼───────────────┐      ┌──────────▼──────────┐
│ Aegra (per version)          │◀─────│ 用户 LangGraph 代码 │
│ threads/runs/stream/checkpoint│      │ + langgraph.json    │
└──────────────────────────────┘      └─────────────────────┘
```

详细架构见 [`02-架构方案.md`](./02-架构方案.md)。

---

## 4. 文档索引

| 文件 | 内容 |
|---|---|
| [`01-范围与需求.md`](./01-范围与需求.md) | 一期需求、用户故事、P0/P1、验收标准、非目标 |
| [`02-架构方案.md`](./02-架构方案.md) | Aegra 必须、代码构建、图提取、React Flow、运行时、数据模型、安全、部署 |
| [`03-实施计划.md`](./03-实施计划.md) | 7 天验证、6-10 周计划、任务拆解、测试、风险、验收 |
| [`04-选型与事实核查.md`](./04-选型与事实核查.md) | Aegra/LangGraph/OpenCode/React Flow/Langfuse/Ollama 选型、许可证、事实链接 |
| [`05-决策记录.md`](./05-决策记录.md) | 一期 ADR：Builder Chat、Aegra 必须、代码优先、只读图、Skill 优先等 |
| [`06-前端页面规划.md`](./06-前端页面规划.md) | 路由、页面、组件、图渲染、Builder Chat/Run Chat/Trace、实施顺序 |
| [`07-Chat实现方案.md`](./07-Chat实现方案.md) | 运行 Chat：Aegra/SSE、消息/工具/中断、图同步、Threads、错误重试 |
| [`08-BuilderChat设计.md`](./08-BuilderChat设计.md) | Builder Chat：coding agent SDK、Skill/AGENTS.md/知识库、沙箱、工具、UI |
| [`09-工具与图的拆分.md`](./09-工具与图的拆分.md) | 工具约定/测试/MCP；子图拆分、嵌套图、下钻、运行时高亮 |
| [`10-运行验证环境.md`](./10-运行验证环境.md) | Builder 的 build/run_test/sandbox：启动 Aegra、冒烟运行、日志/Trace、清理 |
| [`11-Builder流程与需求引导.md`](./11-Builder流程与需求引导.md) | Builder 核心：需求引导/审核/闭环/设计/门禁；LangGraph 知识不是重点 |
| [`12-草稿与发布.md`](./12-草稿与发布.md) | Build=草稿、Publish=发布、回滚、版本不可变、Thread 绑定 |
| [`13-并行开发与分工.md`](./13-并行开发与分工.md) | OpenCode 多 Agent + Kiro CLI：契约、共享工作区、任务边界、集成 |

二期内容：见 [`../二期/README.md`](../二期/README.md)。

---

## 5. 一期最重要的 8 个决策

1. **Builder 的核心是需求引导/审核/闭环/流程控制**，不是记 LangGraph API。
2. **先需求/设计/确认，后写代码**；有阶段门禁。
3. **Builder Chat 是核心**：coding agent 写/改代码；OpenCode SDK 优先。
4. **Skill 为主、知识库为辅**：AGENTS.md + Skill + build/get_graph/test 工具。
5. **Aegra 必须**：不自研 threads/runs/streaming/queue/HITL。
6. **代码是源**：不生成 GraphSpec；`get_graph()` 展示代码拓扑。
7. **单 Agent / 单租户 / 每版本一个 Aegra 容器**：多 Agent 二期；版本 = image digest。
8. **Build 是草稿，Publish 才是发布**：发布版本不可变，可回滚；Run Chat 只用已发布版本。

---

## 6. 下一步

先做 [`03-实施计划.md`](./03-实施计划.md) 的 **7 天验证**：

1. OpenCode SDK 起一个 Builder session，改一个模板文件；
2. 平台工具 `build` + `get_graph` 跑通；
3. Docker 构建 + `import graph`；
4. Aegra 起服务 + run/stream；
5. React Flow 只读渲染；
6. Builder Chat + Run Chat + 节点高亮；
7. Langfuse Trace。

通过后再进入 6-10 周 MVP。

# 07 Langflow + LangGraph + Aegra 组合评估（已否决 / 历史参考）

> **2026-12-12 决策更新：Langflow 当前不需要。**  
> 用户要的是“自己写 LangGraph 代码，写完后在平台里看到流程图”，不是可视化拖拽编辑。  
> 当前一期方案见 `一期/README.md`；本文仅保留作为“以后真要做可视化编辑”的历史参考。
>
> 背景：单租户、自用、开源；MVP 只做 Single Agent；多 Agent 后期；构建者角色不用特别区分。  
> 核查日期：2026-12-12。以 Langflow 1.14.x、LangGraph 1.2.x、Aegra 当前文档为准。

---

## 1. 结论先行

### 1.1 一句话结论

**三者可以组合，但不是“天然互补”，而是“两层运行时 + 一个可视化层”的叠加。**

- **Langflow**：可视化构建 + 自有 **LFX 运行时** + Flow JSON + API/MCP；
- **LangGraph**：状态图编排运行时（checkpoint / interrupt / Command / Send / subgraph）；
- **Aegra**：围绕 LangGraph 的 **Agent Protocol 服务**（threads/runs/streaming/queue/HITL）。

> Langflow 不是“LangGraph 的可视化前端”；它有自己的组件模型和运行时。  
> 所以“Langflow + LangGraph + Aegra”不是简单拼积木，必须先决定：**谁是运行时，谁是作者工具。**

### 1.2 针对你当前约束的建议

| 你的情况 | 建议 |
|---|---|
| 单租户、自用、开源 | 不需要多租户/RLS/计费/SSO；架构可以大幅简化 |
| MVP 只做 Single Agent | **不要引入多 Agent / Supervisor / Handoff**；先做单 Agent 闭环 |
| 构建者角色不用特别区分 | 如果主要是开发者自己用，**Langflow 不是必需**；简单表单/JSON/React Flow 足够 |
| 想用 Langflow 的可视化 | 把 Langflow 当**可选的作者工具/Flow 工具**，不要让它成为生产运行时 |
| 想保留 LangGraph + Aegra | 用 **LangGraph + Aegra** 做核心；Langflow 通过 MCP/API 作为工具，或做 JSON 转换（后期） |

**最终建议（MVP）：**

> **LangGraph `create_agent` + Aegra + 简单 Web UI（Chat + Run 详情 + Trace 深链）**  
> **不接 Langflow**；把 Langflow 放到 Phase 2 作为“可选可视化/Flow 工具”再评估。

如果你**非常想要 Langflow 的画布**，推荐顺序：

1. **先试 Langflow 单独用**（最快，但它是自己的运行时，不是 LangGraph/Aegra）；
2. **再试 Langflow Flow 作为 MCP 工具，被 Aegra/LangGraph Agent 调用**（低耦合，两个运行时）；
3. **最后才考虑 Flow JSON → GraphSpec → LangGraph 转换**（统一运行时，但转换器是长期维护成本）；
4. **不要 fork Langflow 前端替换运行时**（成本最高）。

---

## 2. 三者到底各是什么

| 维度 | Langflow | LangGraph | Aegra |
|---|---|---|---|
| 定位 | 可视化 AI 应用/Flow 构建器 + 运行时 | 低层状态图编排库 | Agent Protocol 服务 |
| 许可证 | MIT | MIT | Apache-2.0 |
| 运行时 | **LFX**（Langflow Executor）/ Langflow server | LangGraph runtime | 包装 LangGraph 的 FastAPI 服务 |
| 图模型 | 组件 DAG（Component 类） | StateGraph（节点/边/状态/Command/Send） | 不定义图；加载/执行 LangGraph |
| 持久化 | 自有 DB/会话；Flow JSON | Checkpointer（Postgres 等） | Postgres checkpoint + Redis queue |
| HITL | 有交互/审批组件，但非 LangGraph interrupt 语义 | `interrupt()` + `Command(resume=)` | 通过 LangGraph 支持 HITL |
| 流式 | `/v1/run?stream=true`、SSE | `stream`/`stream_events` | Agent Protocol SSE v2 |
| 工具 | 组件即工具、MCP client/server | LangChain tools、MCP、ToolNode | 透传 LangGraph |
| 可视化 | **自带画布/Playground** | 需自建/Studio | 无 UI |
| 部署 | Langflow IDE / headless runtime / LFX | 任意 Python | Docker/K8s |
| 适合 | 快速可视化、原型、Flow API/MCP | 生产级状态化 Agent | 开源 Agent Protocol 运行时 |

### 2.1 Langflow 的关键事实

- Langflow 的 Flow 是 **组件 DAG**：每个节点是 Python `Component` 类；运行时按依赖顺序执行。
- Flow 是 **可序列化 JSON**，可导入/导出；有 `/api/v1/flows`、`/api/v1/run/{flow_id}`、`/api/v2/workflows`。
- Langflow 自带 **LFX**（Langflow Executor）：可以脱离 Langflow UI/DB，用 `lfx run` / `lfx serve` 执行 Flow JSON。
- Langflow 可以作为 **MCP Server**：每个项目的 Flow 暴露为 MCP tools（streamable HTTP/SSE）；也可以作为 MCP Client。
- 自定义组件是 Python 类；支持 Tool Mode；支持 Agent 组件、MCP Tools、A2A Agent 组件。
- Langflow **不是 LangGraph**：它没有 LangGraph 的 StateGraph/checkpoint/interrupt/Command/Send 语义；也没有官方的“无损导出 LangGraph 代码”。第三方文章说“可导出代码”，但官方文档主要是 Flow JSON + API/MCP；实际迁移需要重写/映射。

> 这意味着：**把 Langflow Flow 直接当 LangGraph 图运行，是不成立的；必须经过转换层或把 Flow 当外部工具。**

### 2.2 LangGraph 的关键事实

- StateGraph + checkpoint + interrupt + Command + Send + subgraph；
- 适合单 Agent、工具循环、HITL、长任务、可恢复；
- 不提供 HTTP API/队列/threads；需要 Aegra 或自研服务；
- Single Agent 用 `create_agent` 即可；多 Agent 后期再用 Supervisor/Handoff。

### 2.3 Aegra 的关键事实

- Apache-2.0；Agent Protocol API；Postgres checkpoint；Redis queue；SSE v2；HITL；cron/webhook；auth；OTel；graph factory；
- 适合“把 LangGraph 图变成服务”；
- 对单租户/自用也适用，但如果你只需要“一个本地 Agent + Chat”，Aegra 可能偏重；可以用简单 FastAPI 替代。

---

## 3. 兼容性矩阵

| 能力 | Langflow | LangGraph | 组合难度 | 说明 |
|---|---|---|---|---|
| 可视化画布 | ✅ 自带 | ❌ 需自建 | 低（直接用 Langflow） | 但 Langflow 画布绑定自己的组件/JSON |
| StateGraph 状态 | ❌ 组件 DAG | ✅ | **高** | Flow 的“状态”是组件输入/输出，不是 LangGraph channel |
| Checkpoint/恢复 | 部分（会话/记忆） | ✅ | **高** | 语义不同，不能直接复用 |
| HITL/中断 | 交互组件 | ✅ interrupt | 中/高 | Langflow 的交互不是 LangGraph interrupt |
| 流式 | ✅ SSE | ✅ | 中 | 两套流式协议，前端要适配 |
| 工具调用 | ✅ 组件/MCP | ✅ LangChain tools/MCP | 中 | 可以把 Langflow 组件/MCP 当工具 |
| RAG | ✅ 组件丰富 | ✅ 需自建/集成 | 低/中 | Langflow 的 RAG 组件可复用为 Flow 工具 |
| 多 Agent | ✅ 多 Agent 组件 | ✅ 原生原语 | 中 | 语义不同；Langflow 的 Agent 组件不等于 LangGraph Supervisor |
| Trace | Langflow/OTel | LangSmith/Langfuse/OTel | 中 | 两套 trace，需要统一 metadata |
| 版本化 | Flow JSON/项目 | 代码/GraphSpec | 中 | 两套版本模型 |
| 安全 | 自定义组件可执行代码 | 自己控制 | 中/高 | Langflow 自定义组件是代码执行面 |
| 部署 | Langflow/LFX | 任意 Python | 中 | 两个运行时 = 两套部署/升级 |

**结论：** 组合的难点不在“能不能调通”，而在 **状态、HITL、版本、Trace、部署** 这 5 个语义的统一。

---

## 4. 五种组合方式

### 方案 A：Langflow 单独用（最快可视化）

```text
Browser → Langflow UI / API / MCP → LFX runtime → Flow
```

- **做法**：用 Langflow 画 Flow，直接用 Langflow API / LFX serve / MCP 暴露；Chat 用 Langflow Playground 或自建前端调 API。
- **优点**：最快；MIT；可视化强；RAG/工具组件多；MCP 双向；可 headless 部署。
- **缺点**：不是 LangGraph；没有 LangGraph checkpoint/interrupt/Command/Send；Aegra 用不上；生产级鉴权/版本/观测要自己补。
- **适合**：单 Agent MVP、原型、内部工具、你自己用。
- **不适合**：你要的“LangGraph Agent 平台”作为长期底座。

### 方案 B：Langflow 作者 → GraphSpec → LangGraph → Aegra（统一运行时）

```text
Langflow Canvas
  → Flow JSON
  → FlowAdapter（只支持子集）
  → GraphSpec
  → LangGraph Compiler
  → Aegra Runtime
  → Chat/Run/Trace
```

- **做法**：Langflow 只负责画图；导出 Flow JSON；写一个转换器，把支持的组件映射到 GraphSpec 节点；编译成 LangGraph；Aegra 跑。
- **优点**：一个运行时（LangGraph/Aegra）；保留 Langflow 画布；可视化 + 持久化/HITL 统一。
- **缺点**：
  - 转换器是长期维护成本；
  - 只支持子集（Chat Input/Output、Prompt、LLM、Agent、Tool、Condition、RAG、Memory）；
  - Langflow 组件语义和 LangGraph 状态不一致；
  - 版本漂移：Langflow 升级可能破坏映射；
  - 不支持无损往返。
- **适合**：你**必须**用 Langflow 画布，且**必须**用 LangGraph/Aegra 跑。
- **建议**：Phase 2 再做；MVP 不做。

### 方案 C：Langflow 作为 Flow/MCP 工具，被 Aegra/LangGraph Agent 调用（低耦合）

```text
Aegra + LangGraph Agent
  → MCPAdapter / HTTP
  → Langflow (LFX or full server)
  → Flow
```

- **做法**：Langflow 独立跑；每个 Flow 暴露为 MCP tool/API；Aegra 里的 LangGraph Agent 把它当工具调用。
- **优点**：
  - 不需要转换器；
  - 复用 Langflow 的 RAG/组件/可视化；
  - Aegra 仍是主运行时；
  - 可以逐步替换某个 Flow。
- **缺点**：
  - 两个运行时（Langflow + Aegra）；
  - 两套 trace/日志/版本；
  - 嵌套流式/HITL 复杂；
  - 延迟/故障域增加；
  - Langflow 的 Flow 状态不在 Aegra checkpoint 里。
- **适合**：MVP 想快速用 Langflow 的某些 Flow（如文档解析/RAG/工具），但主 Agent 仍在 LangGraph。
- **建议**：如果一定要“结合”，这是**最低风险**的方式。

### 方案 D：在 Langflow 里放一个 LangGraph 自定义组件

```text
Langflow Canvas
  → Custom Component (wraps compiled LangGraph)
  → LFX runtime
```

- **做法**：写一个 Langflow `Component`，内部 `graph.invoke()`；Langflow 负责 UI/编排，LangGraph 只作为一个节点。
- **优点**：Langflow 画布 + LangGraph 逻辑；适合实验。
- **缺点**：
  - Langflow 仍是运行时；Aegra 不在链路里；
  - LangGraph 的 checkpoint/interrupt 不能自然暴露；
  - 自定义组件是代码执行面；
  - 状态/流式/trace 仍然分裂。
- **适合**：实验/单点能力，不是平台架构。
- **建议**：不作为主方案。

### 方案 E：Fork Langflow 前端/画布，替换运行时

```text
Langflow React Canvas (fork)
  → 自己的 GraphSpec API
  → LangGraph + Aegra
```

- **做法**：只复用 Langflow 的 React 画布/组件 UI，后端换成 GraphSpec/Aegra。
- **优点**：画布成熟；MIT。
- **缺点**：
  - fork 15 万星项目的前端，升级困难；
  - 组件模型/JSON 强绑定；
  - 需要重写节点/端口/检查器；
  - 长期维护成本最高。
- **适合**：有专门前端团队、愿意长期维护 fork。
- **建议**：不推荐。

---

## 5. 方案对比

| 方案 | 运行时 | 可视化 | 统一状态 | 统一 Trace | 工作量 | 风险 | 建议 |
|---|---|---|---|---|---|---|---|
| A. Langflow 单独 | LFX | ✅ 自带 | ❌ | 部分 | 低 | 不是 LangGraph | 只适合快速 MVP |
| B. Langflow → GraphSpec → LangGraph/Aegra | LangGraph/Aegra | ✅ Langflow | ✅（子集） | ✅ | **高** | 转换器维护 | Phase 2，若非必要不做 |
| C. Langflow 作为 MCP/Flow 工具 | Aegra + Langflow | ✅ Langflow | ❌（跨运行时） | 中 | 中 | 两个运行时 | **结合首选** |
| D. Langflow 内嵌 LangGraph 组件 | LFX | ✅ Langflow | ❌ | 中 | 中 | 语义/安全 | 实验可以，平台不行 |
| E. Fork Langflow 画布 | LangGraph/Aegra | ✅ fork | ✅ | ✅ | **最高** | 升级/维护 | 不推荐 |

---

## 6. 针对你的约束，推荐哪条路

### 6.1 如果“自己用 + 单 Agent + 快速跑通”

**推荐：方案 A 或“更简单的 LangGraph + Aegra”二选一。**

- 如果你更看重 **可视化/拖拽/RAG 组件**：直接 Langflow，别硬塞 LangGraph/Aegra；
- 如果你更看重 **LangGraph 的状态/checkpoint/HITL/可测试**：LangGraph `create_agent` + Aegra，UI 用简单表单/JSON/React Flow；
- **不要为了“技术栈齐全”同时上三套**。

### 6.2 如果“必须保留 LangGraph + Aegra，又想要 Langflow 画布”

**推荐：方案 C 先做；方案 B 后置。**

- Phase 1：Aegra + LangGraph 单 Agent；Langflow 只作为“Flow 工具”按需接；
- Phase 2：如果确实需要统一画布，再做 Flow JSON → GraphSpec 转换器；
- 不要 fork Langflow。

### 6.3 如果“MVP 只做 Single Agent”

**最简架构：**

```text
Next.js / 简单 Web
  → FastAPI BFF
  → Aegra (threads/runs/streaming)
  → LangGraph create_agent
  → Ollama Cloud + HTTP/MCP/KB tools
  → Langfuse Trace
```

- 不需要 Supervisor/Handoff；
- 不需要 Langflow；
- 不需要多租户/RLS/SSO/计费；
- 不需要 Dashboard（后期）。

### 6.4 如果“以后要做多 Agent”

- 仍然用 LangGraph 原生原语（`create_agent` + 子 Agent Tool + `Command` + `Send`）；
- Langflow 的多 Agent 组件不能直接变成 LangGraph Supervisor；
- 多 Agent 是 Phase 2/3，不要影响 Single Agent MVP。

---

## 7. 如果坚持“三者结合”，建议的薄架构

```text
┌─────────────────────────────────────────────────────────────┐
│ Web (Chat + Run 详情 + 可选 Flow 入口)                       │
└───────────────┬─────────────────────────────────────────────┘
                │
┌───────────────▼─────────────────────────────────────────────┐
│ Aegra (Agent Protocol)                                      │
│  - threads/runs/streaming/HITL                              │
│  - LangGraph Graph Factory                                  │
└───────────────┬─────────────────────────────────────────────┘
                │
┌───────────────▼─────────────────────────────────────────────┐
│ LangGraph Agent (Single Agent)                              │
│  - create_agent + tools                                     │
│  - tools: HTTP / MCP / KB / (optional) Langflow Flow tool   │
└───────────────┬─────────────────────────────────────────────┘
                │ MCP / HTTP（可选）
┌───────────────▼─────────────────────────────────────────────┐
│ Langflow (LFX / server)                                     │
│  - 可视化 Flow / RAG / 工具                                  │
│  - 作为外部工具，不进入 Aegra checkpoint                     │
└─────────────────────────────────────────────────────────────┘
```

**原则：**

1. **Aegra + LangGraph 是主运行时**；
2. **Langflow 是外部工具/作者层**；
3. 不把 Langflow 的 Flow 状态混进 Aegra thread；
4. 所有调用带 `trace_id`/`run_id`/`flow_id`，方便跨系统追踪；
5. 先接 1-2 个 Flow 工具，验证延迟/错误/计费；
6. 如果 Langflow Flow 需要 HITL，优先在 LangGraph 侧做审批，不要让两边都弹审批。

---

## 8. 7 天验证（如果要做结合）

| 天 | 验证 | 通过标准 |
|---|---|---|
| D1 | Langflow 本地起 + 一个 Simple Agent Flow | Playground 可跑；API 可调 |
| D2 | Langflow Flow 暴露 MCP/HTTP | Aegra/LangGraph 能通过 MCP/HTTP 调通 |
| D2-3 | Aegra 单 Agent + Langflow Flow tool | 工具调用成功；错误/超时可处理 |
| D3-4 | 流式/Trace | 两边都能看到 trace；能关联 run_id/flow_id |
| D4-5 | 版本/权限 | Flow 版本与 Agent 版本可对应；密钥不泄露 |
| D5-6 | 转换器 POC（可选） | 5 个简单 Flow 能映射到 GraphSpec；不支持组件有清晰报错 |
| D6-7 | 压测/决策 | 延迟/错误可接受；决定是否继续 |

**Go/No-Go：**
- 如果只是“想用 Langflow 画图”，但转换器覆盖率 < 60%，不要做方案 B；
- 如果两个运行时的 trace/版本无法统一，退回方案 A 或纯 LangGraph；
- 如果 MVP 单 Agent 用 Langflow 就够，不要为了 Aegra 而 Aegra。

---

## 9. 风险

| 风险 | 说明 | 缓解 |
|---|---|---|
| 语义错配 | Langflow 组件 DAG ≠ LangGraph StateGraph | 只支持子集；转换器 + 校验；不支持就报错 |
| 两套运行时 | 部署/升级/故障域翻倍 | 方案 C 限制 Langflow 为工具；或只选一个运行时 |
| 两套 Trace | run_id/trace_id 不一致 | 统一 metadata；网关注入；跨系统链接 |
| 版本漂移 | Langflow 升级破坏 Flow JSON/组件 | 固定版本；转换器回归测试 |
| 自定义组件安全 | Langflow 可执行 Python | 禁用/限制自定义组件；容器隔离 |
| 过度设计 | 单 Agent MVP 上三套 | 先 LangGraph+Aegra 或 Langflow 单用；后加 |
| 供应商/社区变化 | Langflow 被 IBM 收购、版本快 | MIT 可 fork；固定版本；抽象层 |

---

## 10. 最终建议（给当前项目）

1. **当前不需要 Langflow**：用户写 LangGraph，平台只读 `get_graph()` 展示流程图。
2. **MVP 推荐：用户代码 + `get_graph(xray=True).to_json()` + React Flow 只读图 + Chat + Trace**。
3. **Aegra 可选**：要 threads/runs/HITL 就用；只自用单 Agent 可以 FastAPI。
4. **多 Agent 后期再做**；Single Agent 阶段不要引入 Supervisor/Handoff。
5. **单租户/自用/开源**：Docker Compose + Postgres + Langfuse 即可；不需要多租户/RLS/SSO/计费。

> 一句话：**Langflow 适合“画”和“试”，LangGraph 适合“编排”，Aegra 适合“跑服务”。你现在的需求只是“代码写完后看图”，所以直接 LangGraph + `get_graph()` + React Flow 就够了。**

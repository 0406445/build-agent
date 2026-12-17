# 05 关键决策记录（ADR）

> 目的：把“为什么这么选”固化下来，避免团队反复争论；后续变更请新增 ADR，不要直接改历史。  
> 状态：Proposed（待团队确认）/ Accepted / Superseded。

---

## ADR-001：用 LangGraph 作为编排核心，不 fork Dify/Langflow

- **状态**：Accepted
- **背景**：需求是“用户自己写 LangGraph，平台展示流程图 + 运行”。Dify/Langflow 是完整平台，但运行时/图模型不是 LangGraph。
- **决策**：以 **LangGraph + LangChain** 为编排核心；用户代码就是图；Dify/Langflow 不作为底座。
- **理由**：
  - 可直接使用 StateGraph、checkpoint、interrupt、subgraph、Command、Send；
  - `get_graph(xray=True).to_json()` 直接给图结构；
  - 不被 Dify/Langflow 的运行时时绑定。
- **后果**：
  - 需要自研构建/版本/运行 UI；
  - 需要做图抽取/React Flow 只读渲染；
  - 用户代码需要容器隔离。
- **替代**：Dify（最快，但非 LangGraph）；Langflow（不需要）；LangSmith Studio（闭源/商业）。

---

## ADR-002：用 Aegra 作为开源 Agent Protocol 运行时

- **状态**：Proposed
- **背景**：官方 `langgraph-api` 是 Elastic-2.0，生产自托管需 Enterprise license；自研 threads/runs/streaming/queue/HITL 成本高。
- **决策**：**如果**需要 threads/runs/streaming/HITL/恢复，使用 **Aegra（Apache-2.0）**；只自用单 Agent 也可以直接用 FastAPI Runner。通过 `RuntimeClient` 抽象隔离，固定版本 + 合同测试。
- **理由**：
  - Agent Protocol + Postgres checkpoint + Redis queue + SSE v2 + HITL + cron/webhook + auth + OTel；
  - Graph factory 支持按请求动态构图；
  - Assistant 版本/图检查/schema 接口；
  - 与 `useStream` 兼容。
- **后果**：
  - 依赖一个年轻项目（约 1.3k stars）；需要 spike/监控上游；
  - 业务数据与运行时数据分离；
  - 不能直接依赖 Aegra 内部表。
- **替代**：官方 Agent Server（体验最好，但 Enterprise）；自研 FastAPI 子集（可控但 2-3 个月）；langhost（仍跑 ELv2，不建议）；skein-js（TS）。

---

## ADR-003：GraphSpec 为源（已废弃；改为代码优先）

- **状态**：Superseded by ADR-017
- **背景**：早期想做“可视化/自然语言生成 GraphSpec”；当前需求是“用户自己写 LangGraph 代码，平台只读展示图”。
- **决策**：**不再以 GraphSpec 为源**；用户代码是源，`get_graph(xray=True).to_json()` 是图结构来源。
- **保留**：GraphSpec 只作为“以后做可视化编辑/代码生成”的历史参考，不进入 MVP。
- **后果**：
  - 不需要写编译器/节点白名单/迁移；
  - 需要做代码构建、图抽取、只读渲染；
  - 用户代码不可信，需要容器/沙箱。
- **替代**：代码优先（当前）；纯可视化 DSL（当前不做）。

---

## ADR-004：Ollama Cloud 通过 OpenAI 兼容端点接入

- **状态**：Proposed
- **背景**：首发只支持 Ollama Cloud；需要工具/JSON/流式；Cloud 有结构化输出限制。
- **决策**：主路径用 **`https://ollama.com/v1` + `ChatOpenAI`**；本地用 `ChatOllama`；结构化用 **JSON mode + Schema 校验 + 修复**；`tool_choice` 不作为依赖；建模型能力表 + 降级。
- **理由**：
  - 与 LangChain/OpenAI 生态兼容；
  - 统一多 Provider；
  - 避免绑定 Ollama 原生 API 的细节。
- **后果**：
  - Cloud 不支持 Structured Outputs，需要额外校验/修复；
  - 工具调用成功率依模型，需要 fallback/提示工程；
  - 需要跟踪模型/价格/配额。
- **替代**：原生 `/api` + `ChatOllama`（更贴近 Ollama，但生态兼容弱）；等 Cloud 支持结构化输出再简化。

---

## ADR-005：Trace 用 Langfuse，不自研

- **状态**：Proposed
- **背景**：需要 Trace 分析、Token/成本/延迟、后续评测；自研存储/UI 成本高。
- **决策**：Aegra/ LangGraph 通过 **OTel / LangChain Callback** 发到 **Langfuse**；Run 上存 `trace_id` + 深链；MVP 不自研 Trace UI；后续按需嵌入/评测。
- **理由**：
  - MIT core；OTLP；LangChain/LangGraph 集成成熟；
  - 数据集/评测/Prompt 管理可复用；
  - 避免自研 ClickHouse/查询/UI。
- **后果**：
  - 自托管 v3 需 Postgres/ClickHouse/Redis/S3；运维重；
  - 需要 PII 脱敏/采样/保留策略；
  - 深度定制受 Langfuse 限制。
- **替代**：Opik（Apache-2.0，评测强）；Phoenix（ELv2）；LangSmith（商业，集成最好）。

---

## ADR-006：RAG 先最小闭环 + 可插拔 Provider

- **状态**：Proposed
- **背景**：需求要“预留数据清洗、RAG”，但 MVP 不应做完整 RAG 平台。
- **决策**：MVP 用 **Docling + Chonkie + Ollama Embedding + pgvector**；定义 Parser/Cleaner/Chunker/Embedder/Index/Retriever/Reranker 接口；RAGFlow 作为外部 KB Provider（Phase 2），不 fork。
- **理由**：
  - 快速满足“上传文档 → 检索 → 引用”；
  - 复用成熟库；
  - 保留升级路径。
- **后果**：
  - 复杂 PDF/表格/OCR 能力有限；
  - 需要自研 ingestion 编排/权限/评测；
  - 向量库/Embedding 选型后续可能调整。
- **替代**：直接集成 RAGFlow（强解析，但重）；自研解析（不划算）；Dify KB（运行时绑定）。

---

## ADR-007：多 Agent 后期再做；仍用 LangGraph 原生原语，不依赖 `langgraph-supervisor`

- **状态**：Deferred（Phase 2/3）
- **背景**：`langgraph-supervisor` 已归档；`langgraph-swarm` 低维护；官方推荐 subagents pattern + `Command`。当前 MVP 只做 Single Agent。
- **决策**：
  - **MVP 不做多 Agent**；先用 `create_agent` + tools 做 Single Agent；
  - 后期 Supervisor：`create_agent` + 每个 Worker 包成 `@tool`（agents-as-tools）；
  - 后期 Handoff：handoff tool 返回 `Command(goto=peer, graph=Command.PARENT)` + `active_agent`；
  - 后期 Hierarchical：团队作为 subgraph；
  - 后期 Parallel：`Send` + join/reducer；
  - 不把 `langgraph-supervisor` 放入依赖；`langgraph-swarm` 只参考。
- **理由**：
  - 官方原语稳定、可控、可可视化；
  - 避免归档/低维护包的风险；
  - 可以按产品需要做 Team Pattern，而不是被库的 API 限制。
- **后果**：
  - 需要自研 Team Pattern 编译器/模板/校验；
  - 需要更多测试（路由、handoff、终止）；
  - 但获得长期可控性。
- **替代**：`langgraph-supervisor`（归档，不可）；`langgraph-swarm`（低维护）；CrewAI/OpenAI Agents SDK/ADK（非 LangGraph）。

---

## ADR-008：用 `team` 节点 + Team Pattern 抽象多 Agent（后期）

- **状态**：Deferred（Phase 2/3）
- **背景**：后期需要 Supervisor/Handoff/Hierarchical/Parallel 等；如果每种都做成不同顶层结构，画布/版本/编译器会分叉。
- **决策**：GraphSpec 用 **`team` 节点**封装团队；`team.config.pattern` 选择模式；`agents[]` 定义可复用角色；团队可嵌套为 subgraph。
- **理由**：
  - 单一 Spec 结构支持多种模式；
  - 画布可展开/折叠；
  - 版本/发布/权限/预算统一；
  - 未来加模式不改顶层 Schema。
- **后果**：
  - 编译器需要处理多种 pattern；
  - 校验规则更复杂；
  - UI 需要“团队容器”节点。
- **替代**：每种模式独立节点类型（清晰但碎片化）；纯代码（灵活但不可视化）。

---

## ADR-009：明确区分 Agent-as-Tool 与 Handoff（后期）

- **状态**：Deferred（Phase 2/3）
- **背景**：两者都常被叫“多 Agent”，但控制权/用户体验完全不同；当前 Single Agent 不涉及。
- **决策**：
  - **Agent-as-Tool**：调用后回到主管；适合分派/汇总；Supervisor 默认。
  - **Handoff**：控制权转移给同伴；`active_agent` 持久化；适合专家直面用户/接力。
  - 产品上做成两种 Team Pattern，UI 明确解释。
- **理由**：
  - 避免用户用错模式；
  - 影响状态、上下文、终止、可视化；
  - 影响测试/评测指标。
- **后果**：
  - 需要两套模板/校验/可视化；
  - Handoff 需要 handoff 矩阵/循环检测；
  - 文档/培训成本。
- **替代**：只做 Supervisor（简单，但不支持专家直面用户）；只做 Handoff（灵活，但难汇总/控制）。

---

## ADR-010：多 Agent 必须做上下文工程 + 终止/预算（后期）

- **状态**：Deferred（Phase 2/3）
- **背景**：多 Agent 常见失败是上下文爆炸、串扰、死循环、成本失控；Single Agent 也需要终止/预算，但不需要 handoff 上下文。
- **决策**：
  - 默认传 **任务包/摘要/artifacts**，不传完整 transcript；
  - 定义 **HandoffPayload** 契约；
  - 每个 Agent/团队有 `max_turns`、`token_budget`、超时、fallback；
  - 循环检测（重复 handoff/无进展）；
  - 支持人工接管。
- **理由**：
  - 控制 Token/成本；
  - 提高路由/回答质量；
  - 避免生产事故。
- **后果**：
  - 需要更多状态字段/编译器支持；
  - 需要 UI 展示预算/终止原因；
  - 需要测试多轮/异常。
- **替代**：全量历史传递（简单但贵/乱）；只靠 max_tokens（不够）。

---

## ADR-011：控制面 + BFF + 短时 JWT，Aegra 不直接暴露公网

- **状态**：Proposed
- **背景**：多租户、API Key、配额、审计、SSE 代理需要一个统一入口。
- **决策**：
  - 浏览器 → Next.js BFF → Control Plane/Aegra；
  - 控制面签发短时 JWT（workspace/project/roles）；
  - Aegra 自定义 auth 验签 + thread 归属；
  - 外部 API 走控制面 API Key；
  - Aegra 不直接暴露公网；
  - **单租户/自用可简化**：本地账号或内网访问即可，不需要完整 JWT/OIDC/RBAC。
- **理由**：
  - 统一鉴权/限流/审计；
  - 隐藏内部服务；
  - 方便多租户/计费。
- **后果**：
  - BFF 需要正确代理 SSE（不缓冲）；
  - 增加一跳延迟；
  - 需要服务间认证。
- **替代**：浏览器直连 Aegra + CORS + 短时 token（少一跳，但暴露面大）。

---

## ADR-012：前端用 `useStream` + `HttpAgentServerAdapter` + React Flow + assistant-ui

- **状态**：Proposed
- **背景**：Agent Chat UI 已归档；LangGraph Builder 已归档；需要自建 Chat/画布。
- **决策**：
  - Chat：`@langchain/react` `useStream` + `HttpAgentServerAdapter`；渲染用 assistant-ui 或 AI Elements；
  - 画布：React Flow (`@xyflow/react`) + dagre/elkjs，**只读**（用户写代码，不画图）；
  - 运行态：订阅 `tasks/updates/messages/custom`；
  - 不依赖归档的 Agent Chat UI；
  - **MVP 可先只做 Chat + Run 详情 + 只读图；完整 React Flow 画布后期**。
- **理由**：
  - 官方 hook 处理消息/工具/中断/子 Agent；
  - React Flow 成熟；
  - assistant-ui/AI Elements 可定制；
  - 避免归档项目风险。
- **后果**：
  - 需要自研 Builder/运行态 UI；
  - 需要处理 SSE 重连/事件映射；
  - 需要前端性能优化。
- **替代**：fork Agent Chat UI（归档）；CopilotKit（生成式 UI，较重）；自研 Chat（成本高）。

---

## ADR-013：用户 LangGraph 代码在容器中构建/运行，不在 API 进程 import

- **状态**：Accepted
- **背景**：代码优先意味着用户代码就是 Agent；代码不可信，不能在生产 API 进程直接 import。
- **决策**：
  - 构建：Docker（推荐）或隔离 venv；`import graph` 校验；
  - 运行：Aegra/FastAPI Runner 在容器中跑；资源/网络限制；
  - 密钥运行时注入，不写镜像；
  - 不做“可视化代码节点”；代码就是源。
- **理由**：
  - 安全隔离；
  - 版本/回滚用 image digest；
  - 符合代码优先。
- **后果**：
  - 构建慢/镜像大；
  - 需要容器运维；
  - 需要安全评审。
- **替代**：直接 API 进程 import（危险）；Pyodide/WASM（能力有限）。

---

## ADR-014：可观测性从 MVP 开始；评测后期再做

- **状态**：Proposed
- **背景**：多 Agent/长任务/工具调用出错难定位；没有 Trace/评测无法持续优化。
- **决策**：
  - 每个 Run 有 `trace_id`；
  - 每个 Agent/节点/工具/检索有 span；
  - Handoff 是显式事件；
  - 记录 Token/成本/延迟/错误；
  - Phase 2 建数据集/评测/发布门禁；
  - 告警：错误率/成本/队列/模型。
- **理由**：
  - 调试/优化/合规都需要；
  - 多 Agent 的责任链依赖 Trace；
  - 评测是版本发布的护栏。
- **后果**：
  - 需要 OTel/Langfuse 集成；
  - 需要 PII 脱敏/采样；
  - 需要前端 Trace 深链/聚合。
- **替代**：只打日志（不够）；只靠 LangSmith（商业/锁定）。

---

## ADR-015：Dashboard 后置；未来用“L1 自研首页 + L2 Langfuse”，不自研 BI

- **状态**：Deferred（当前不做）
- **背景**：用户希望有 LangSmith Custom Dashboards 那种运营看板；但当前决定先聚焦 Agent 构建/运行。
- **决策**：
  - **MVP 不做看板**；只做 Run 详情 + 统一 metadata/usage 记录；
  - 未来若做：L1 自研固定 Agent Ops 首页；L2 复用 Langfuse Custom Dashboards；L3 再考虑自研可配置看板/白标；
  - 统一 metadata 契约；不做任意 SQL/BI 引擎。
- **理由**：
  - 看板是“读数据”，不阻塞核心运行时；
  - 先做构建/运行/工具/RAG/多 Agent，价值更高；
  - 只要 metadata 记全，后期加看板不需要重构；
  - 避免过早投入 BI。
- **后果**：
  - 短期没有运营看板；
  - metadata/usage 必须从第一天记；
  - 未来两套数据源需要对账。
- **替代**：直接买 LangSmith（商业/不可白标）；只自研 BI（贵）；只用 Langfuse（业务层级弱）。

---

## ADR-016：Langflow 不需要

- **状态**：Rejected / Not Needed
- **背景**：当前需求是“用户写 LangGraph 代码，平台展示流程图”；不是可视化拖拽编辑。
- **决策**：
  - **不引入 Langflow**；
  - 不做 Flow JSON → GraphSpec；
  - 不做 Langflow 作为 MCP/Flow 工具（除非未来明确需要）。
- **理由**：
  - Langflow 是自有 LFX 运行时/组件 DAG，不是 LangGraph StateGraph；
  - 会增加两套运行时/两套 trace/版本分裂；
  - 当前只需 `get_graph()` + React Flow 只读图。
- **后果**：
  - 没有 Langflow 画布；
  - 用户需要写代码（符合当前需求）；
  - `07` 仅作为历史参考保留。

---

## ADR-017：代码优先；`get_graph(xray=True).to_json()` 是图结构来源

- **状态**：Accepted
- **背景**：用户要的是“LangGraph 写完之后，能看到流程图”，不是可视化拖拽编辑。
- **决策**：
  - 用户代码是唯一源；平台不生成/编辑图；
  - 构建时 `compiled.get_graph(xray=True).to_json()` 抽图，存快照；
  - UI 用 React Flow **只读**渲染 nodes/edges/conditional/子图；
  - 运行时用 SSE `tasks/updates` 叠加节点高亮；
  - Mermaid/PNG 只做导出/降级；
  - 运行时 Aegra 可选；单 Agent 自用可 FastAPI。
- **理由**：
  - 最简单、最符合 LangGraph；
  - 不需要 GraphSpec/编译器/可视化编辑器；
  - 图与代码一致；运行时路径可叠加。
- **后果**：
  - 用户必须写代码；
  - 动态 `Command` 路由可能画不全，需要 path_map/类型注解/运行时补全；
  - 用户代码需要容器/沙箱构建/运行。
- **替代**：GraphSpec（旧方案，已废弃）；Langflow（不需要）；LangSmith Studio（闭源/商业）。

---

## 决策汇总表

| ADR | 决策 | 状态 | 关键风险 |
|---|---|---|---|
| 001 | LangGraph 为核心，代码优先，不 fork Dify/Langflow | Accepted | 构建/代码安全 |
| 002 | Aegra 作为运行时（可选） | Proposed | 项目年轻；单 Agent 可 FastAPI |
| 003 | GraphSpec 为源（已废弃） | Superseded | 改为代码优先 |
| 004 | Ollama Cloud 走 OpenAI 兼容 | Proposed | 结构化/工具限制 |
| 005 | Langfuse Trace | Proposed | 自托管运维 |
| 006 | RAG 最小闭环 + Provider | Proposed | 解析能力有限 |
| 007 | 多 Agent 后期；原生原语，不用归档 supervisor | Deferred | 自研 Team Pattern |
| 008 | `team` 节点 + Team Pattern（后期） | Deferred | 编译器/校验复杂 |
| 009 | Agent-as-Tool vs Handoff（后期） | Deferred | UI/文档成本 |
| 010 | 上下文工程 + 终止/预算（后期） | Deferred | 需要状态/测试 |
| 011 | 控制面 + BFF + 短时 JWT | Proposed | SSE 代理/延迟 |
| 012 | useStream + React Flow + assistant-ui | Proposed | 自研 UI |
| 013 | 用户代码容器构建/运行，不在 API 进程 import | Accepted | 构建/安全 |
| 014 | 可观测性/评测一等公民 | Proposed | 集成/脱敏 |
| 015 | Dashboard 后置；未来 L1 自研 + L2 Langfuse，不自研 BI | Deferred | 先记 metadata/usage |
| 016 | Langflow 不需要 | Rejected | 当前只读图 |
| 017 | 代码优先；`get_graph().to_json()` 做只读图 | Accepted | 动态路由/代码安全 |

> 团队确认后把状态改为 Accepted；变更请新增 ADR 并标注 Supersedes。

# 08 代码优先 LangGraph 与流程图方案

> **旧版文档（历史参考）。当前实施以 `一期/README.md` 为准。**  
> 一期已确定：**Aegra 必须**（不再说“可选”）；用户写 LangGraph；平台用 `get_graph()` 只读展示图。  
>
> 需求更新：**Langflow 先不需要。**  
> 真正要的是：**用户自己写 LangGraph 代码，写完之后能在平台里看到这张流程图**；最好运行时还能看到当前走到哪个节点。  
> 本文是代码优先思路的起点；完整一期方案见 `一期/02-架构方案.md`。

---

## 1. 结论

### 1.1 一句话

**不要让用户画图；让用户写 LangGraph 代码，平台通过 `compiled.get_graph()` 把图抽出来，用 React Flow 只读渲染。**

- 图的**结构**来自 LangGraph：`get_graph(xray=True)`；
- 图的**JSON**：`Graph.to_json()`（nodes/edges/conditional/data）；
- 图的**Mermaid/PNG**：`draw_mermaid()` / `draw_mermaid_png()`；
- 运行时**高亮**：Aegra 的 `tasks/updates` 流事件，按节点名映射；
- UI 用 **React Flow 只读画布**；
- **不需要 Langflow，不需要 GraphSpec 可视化编辑器，不需要 NL 构建 Copilot。**

### 1.2 为什么这个方案更简单

| 旧方案（可视化/GraphSpec） | 新方案（代码优先） |
|---|---|
| 自己定义 GraphSpec、节点/边/状态 | 用户直接写 LangGraph，平台只读 |
| 自己写编译器 | LangGraph 自己编译 |
| 自己维护节点语义 | LangGraph 自己维护 |
| 画布可编辑，复杂度高 | 画布只读，复杂度低 |
| 自然语言生成图，可靠性难 | 用户代码就是源，图是结果 |
| Langflow 可选，但要转换 | 不需要 Langflow |

> 你现在的诉求本质是 **“LangGraph 图的可视化/可观测”**，不是“低代码画布”。这跟 LangSmith Studio 的 Graph 视图更像，而不是 Langflow。

---

## 2. 目标与非目标

### 2.1 目标

1. 用户提供 LangGraph 代码（Python，含 `langgraph.json` 或入口文件）；
2. 平台构建/加载代码，拿到 `CompiledGraph`；
3. 自动提取图结构并渲染流程图；
4. 用户可以在平台里 Chat 运行这个 Agent；
5. 运行时能看到当前节点/边、状态、工具调用、Trace；
6. 单租户、自用、开源、MVP 单 Agent。

### 2.2 非目标（MVP）

- 不做可视化拖拽编辑；
- 不做 Langflow；
- 不做 GraphSpec → 代码生成；
- 不做 NL 生成 Agent；
- 不做多 Agent 编排；
- 不做 Dashboard；
- 不做多租户/RLS/SSO。

---

## 3. 总体架构

```text
┌─────────────────────────────────────────────────────────────┐
│ Web（Next.js / React）                                      │
│  - Agent 列表/版本                                          │
│  - 只读流程图（React Flow）                                 │
│  - Chat 运行                                                │
│  - Run 详情/时间线/Trace 深链                               │
└───────────────┬─────────────────────────────────────────────┘
                │ HTTP / SSE
┌───────────────▼─────────────────────────────────────────────┐
│ Control Plane（FastAPI）                                    │
│  - Project/Agent/Version                                    │
│  - Build（Docker image / venv）                             │
│  - Graph Introspector（get_graph().to_json()）              │
│  - 存储 graph_json / mermaid / build logs                   │
│  - RuntimeClient                                            │
└───────────────┬─────────────────────────────────────────────┘
                │
     ┌──────────┼───────────────────────┐
     ▼          ▼                       ▼
 Build       Aegra                    Langfuse
 (Docker)    (threads/runs/stream)    (OTel trace)
     │          │
     └────► LangGraph 用户代码（image）
```

**核心：** 代码是源，图是构建产物；运行时用同一份代码/镜像。

---

## 4. 用户代码与构建

### 4.1 推荐的项目结构

```text
my-agent/
  langgraph.json
  pyproject.toml / requirements.txt
  agent/
    __init__.py
    graph.py          # 导出 graph 或 make_graph
    tools.py
    prompts.py
  .env.example
```

`langgraph.json`：

```json
{
  "dependencies": ["."],
  "graphs": {
    "agent": "./agent/graph.py:graph"
  },
  "env": ".env"
}
```

`agent/graph.py`：

```python
from langgraph.graph import StateGraph, START, END
from typing import TypedDict

class State(TypedDict):
    messages: list

def model_node(state: State):
    ...

def tool_node(state: State):
    ...

builder = StateGraph(State)
builder.add_node("model", model_node)
builder.add_node("tools", tool_node)
builder.add_edge(START, "model")
builder.add_conditional_edges("model", route_after_model, ["tools", END])
builder.add_edge("tools", "model")
graph = builder.compile()
```

> 也支持工厂函数 `def make_graph(config): ...`；Aegra 的 graph factory 可调用。

### 4.2 构建方式

| 方式 | 说明 | 建议 |
|---|---|---|
| **Docker 镜像/版本** | 把代码 + 依赖打进镜像；镜像 digest = 版本 | **MVP 推荐**；隔离好、可回滚 |
| venv/虚拟环境 | 控制面创建 venv，安装依赖 | 轻量，但依赖冲突/隔离差 |
| 本地目录 + 热加载 | 直接挂载代码目录 | 开发方便，不适合版本化 |

**MVP 推荐：**

- 每个 Agent 版本一个 Docker 镜像；
- 构建时执行 `pip install`/`uv sync`，跑 `python -c "import agent.graph"` 校验；
- 构建日志/状态存 DB；
- 运行时启动 Aegra（挂载/使用该镜像）；
- 单租户/自用可以手动触发构建，不需要 CI。

### 4.3 安全

- 用户代码是**不可信代码**：构建和运行都要在容器/沙箱；
- 限制 CPU/内存/时间/网络；
- 不把密钥写进镜像；运行时注入；
- 构建时禁止 `--privileged`、宿主机挂载；
- 代码审查/审计（自用也要防手滑）。

---

## 5. 图结构提取（核心）

### 5.1 Python API

```python
from agent.graph import graph

drawable = graph.get_graph(xray=True)   # 展开子图；也支持 xray=1/2 控制深度
data = drawable.to_json(with_schemas=False)
mermaid = drawable.draw_mermaid()
```

`Graph.to_json()` 的大致结构：

```json
{
  "nodes": [
    {"id": "__start__", "name": "__start__"},
    {"id": "model", "name": "model"},
    {"id": "tools", "name": "tools"},
    {"id": "__end__", "name": "__end__"}
  ],
  "edges": [
    {"source": "__start__", "target": "model"},
    {"source": "model", "target": "tools", "conditional": true, "data": "route_after_model"},
    {"source": "model", "target": "__end__", "conditional": true, "data": "route_after_model"},
    {"source": "tools", "target": "model"}
  ]
}
```

- `conditional: true` → UI 画虚线；
- `data` → 条件标签（路由函数名/路径名）；
- `xray=True` → 子图展开；`xray=1/2` 控制深度；
- `draw_mermaid()` → 直接生成 Mermaid；
- `draw_mermaid_png()` 默认走 Mermaid.ink（外部服务）；自用可接受，离线环境改用本地渲染/Puppeteer。

### 5.2 远程 API

- Aegra 提供 `GET /assistants/{assistant_id}/graph`，返回图的 JSON；
- LangGraph `RemoteGraph.get_graph()` 也是调这个端点；
- 所以控制面既可以：
  - **构建时**在自己的 sandbox 里 `get_graph().to_json()` 存快照；
  - **运行时**调 Aegra 的 graph 端点刷新；
  - 推荐两者都做：构建时快照用于快速展示，运行时端点用于校验。

### 5.3 重要限制：动态路由不一定能画出来

- `add_conditional_edges("model", router)` 不给 path_map 时，图里可能只有“条件边”但没有明确目标；
- `Command(goto=...)` 是运行时跳转，静态图可能看不到目标；
- 解决办法：
  - 尽量给 `add_conditional_edges` 提供 path_map（如 `{"tools": "tools", "end": END}`）；
  - 用 `Command[Literal["tools", "end"]]` 类型注解/`destinations`，帮助图渲染；
  - UI 对未知目标显示“动态路由”，运行时用 `tasks` 事件补全实际路径。
- **产品上要明确：静态图 = 代码里的拓扑；运行时图 = 实际走过的路径。两者要分开显示。**

---

## 6. UI：只读流程图 + 运行态

### 6.1 设计态/静态图

- React Flow 只读；
- 自动布局：dagre/elkjs；
- 节点：
  - start/end 特殊样式；
  - 普通节点卡片：名称、类型（如果能推断）、工具数/模型名（可选）；
  - 子图：可折叠/展开（xray）。
- 边：
  - 实线 = 无条件；
  - 虚线 = conditional；
  - 标签 = `data`（路由函数/路径名）。
- 交互：
  - 缩放/拖拽/框选（只读拖拽位置可以允许）；
  - 点击节点 → 右侧详情：名称、schema、源码位置（可选）、最近运行状态；
  - 导出 Mermaid/PNG/JSON；
  - 分享只读链接。

### 6.2 运行态叠加

- 订阅 Aegra SSE：
  - `tasks`：节点开始/结束；
  - `updates`：节点输出；
  - `values`：状态快照/中断；
  - `messages`：Token；
  - `custom`：工具/自定义事件。
- 映射：
  - 事件里的节点名 → graph node id；
  - 子图 namespace → 展开对应子图；
  - 当前节点高亮；已完成绿色/失败红色；条件边高亮实际走的那条。
- 时间线：
  - 每个节点一个 span；显示耗时、Token、工具调用、错误；
  - 点击节点 → 输入/输出/状态 diff；
  - 点击 Trace → Langfuse。

### 6.3 代码 ↔ 图

- 左侧代码（Monaco）/右侧图，或图上方“查看源码”；
- 点击节点 → 高亮 `graph.py` 对应函数（需要简单 AST/行号映射，后期）；
- MVP 可以只显示节点名 + 文件/函数名，不做精确跳转。

### 6.4 为什么不用 Mermaid 直接渲染

- Mermaid 适合文档/导出，不适合交互（节点点击、运行态高亮、缩放、状态面板）；
- React Flow 更适合产品 UI；
- Mermaid 作为“导出/降级”保留。

---

## 7. 运行时：Aegra 怎么接代码

### 7.1 方案 A：一个 Agent 版本 = 一个 Aegra 容器（推荐 MVP）

```text
Control Plane
  -> build image (user code + deps + aegra)
  -> run container: aegra serve (langgraph.json)
  -> graph endpoint / runs / stream
```

- 每个版本独立镜像/容器；
- 版本 = image digest；回滚 = 启动旧镜像；
- 隔离好；不需要动态 reload；
- 单租户/自用可以接受“一个 Agent 一个容器”；
- 缺点：多 Agent 时容器多；MVP 单 Agent 不是问题。

### 7.2 方案 B：一个 Aegra 实例 + 多个 graph（共享）

- `langgraph.json` 里注册多个 graph；
- 新增/修改 Agent 后需要重启/重新加载；
- 适合 Agent 数量少、版本不频繁；
- 动态加载用户代码有安全/稳定性风险。

### 7.3 方案 C：不用 Aegra，自己写 FastAPI Runner

- 如果你的 MVP 只需要“一个 Agent + Chat + 图”，可以直接 FastAPI：
  - 导入 `graph`；
  - `/graph` 返回 `get_graph().to_json()`；
  - `/run` 调 `graph.astream(...)`；
  - 不需要 Agent Protocol/队列/多租户。
- 缺点：threads/runs/恢复/HITL/队列要自己补。
- **建议：** 如果你确定只自用、单 Agent，方案 C 最简；如果你要 Run 管理/流式/HITL，方案 A 更省事。

> 之前推荐 Aegra 是因为“平台化”；现在代码优先 + 单 Agent，Aegra 变成**可选**。不要为了 Aegra 而 Aegra。

### 7.4 Aegra 到底做了什么（边界）

> Aegra 不是 Agent 框架，也不是画布；它是**把 LangGraph 图变成 HTTP 服务**的运行时。

| 它做的 | 具体内容 | 你不用自己写 |
|---|---|---|
| **Assistants** | 图 + 配置的实例；支持版本、metadata、schema/graph 检查 | assistant 注册/版本管理 |
| **Threads** | 会话/线程；一个 thread 多次 run | thread 存储/归属 |
| **Runs** | 一次执行；queued/running/interrupted/success/error/cancelled | run 生命周期/状态机 |
| **持久化** | Postgres checkpoints（每步状态、历史、恢复） | checkpoint 读写/恢复 |
| **队列/Worker** | Redis job queue、worker、lease 恢复、并发、水平扩展 | 后台任务/重试/恢复 |
| **Streaming** | SSE；values/messages/updates/tasks/custom；v2 thread-scoped；断线重连/回放 | SSE 协议/重连 |
| **HITL** | `interrupt()` 暂停、状态保存、`Command(resume=...)` 恢复 | 中断/恢复编排 |
| **Graph 检查** | `GET /assistants/{id}/graph`、`/schemas`、`/subgraphs` | 图/状态的 introspection API |
| **Auth** | 自定义 JWT/OAuth/Firebase；thread 归属 | 鉴权/线程隔离 |
| **Store** | KV + pgvector 语义存储 | 长期记忆存储 |
| **Cron/Webhook** | 定时 Run、完成回调 | 调度/回调 |
| **OTel** | 导出到 Langfuse/Phoenix 等 | Trace 接入 |
| **Custom routes** | 在 Aegra 里加 FastAPI 路由 | 扩展 API |

**它不做：**

- 不写你的 LangGraph 图；
- 不做 React Flow 画布；
- 不做代码构建（Docker/venv）；
- 不做模型/工具/RAG/知识库；
- 不做 Prompt 管理/评测/看板；
- 不做多租户组织/计费；
- 不替代你的产品 UI。

**对你的 MVP：**

- 用 Aegra → 你省掉 “threads/runs/streaming/checkpoint/队列/HITL/图检查” 这一层；
- 你仍然要做：代码构建/版本、流程图 UI、Chat UI、Run 详情 UI、Trace 链接、模型/密钥、RAG/工具（用户代码）。
- 如果只自用单 Agent、不需要 HITL/队列/恢复 → **FastAPI Runner 更简单**，Aegra 可以不上。

### 7.5 运行配置

```python
run = await runtime.create_run(
    graph_id="agent",
    input={"messages": [{"role": "user", "content": text}]},
    config={"configurable": {"thread_id": thread_id}},
    stream_mode=["values", "messages", "updates", "tasks", "custom"],
)
```

- 运行前确保镜像/代码版本与 graph_json 一致；
- `trace_id` 写入 run metadata；
- 运行结束存 graph/版本/耗时/Token。

---

## 8. 数据模型（简化）

| 实体 | 字段 | 说明 |
|---|---|---|
| `project` | id, name | 单租户 |
| `agent` | id, project_id, name, slug | 一个代码项目 |
| `agent_version` | id, agent_id, git_commit, image_digest, entrypoint, deps_lock, status | 版本 |
| `graph_snapshot` | id, agent_version_id, graph_json, mermaid, hash, created_at | 构建时抽取 |
| `build` | id, agent_version_id, status, logs, started_at, finished_at | 构建 |
| `run_map` | id, agent_version_id, runtime_run_id, status, input, output, trace_id, tokens, latency | 运行 |
| `runtime_instance` | id, agent_version_id, container_id, base_url, status | 方案 A |
| `api_key` | id, project_id, hash | 本地 |
| `usage_record` | id, run_id, model, tokens, cost | 可选 |

> 不再需要 `graph_spec`/`graph_nodes`/`graph_edges` 作为编辑数据；`graph_json` 只是快照，源是代码。

---

## 9. 版本/构建/回滚

- 版本 = `git_commit` + `image_digest` + `entrypoint` + `deps_lock`；
- 构建成功后才能发布；
- graph_json 快照与版本绑定；
- 回滚 = 切回旧 image/版本；
- 运行中的 Run 不受影响；
- 构建失败保留日志；
- 可选：构建时跑 `python -m compileall` + `import` + `get_graph()` 快速校验。

---

## 10. 安全（代码优先必须做）

- 用户代码在容器中构建/运行；不要在主 API 进程 import；
- 限制网络/CPU/内存/时间；
- 非 root、只读 FS、临时目录；
- 密钥运行时注入，不写镜像；
- 禁用/限制 `eval`、文件系统、子进程（按需）；
- 代码审计/构建日志；
- 单租户也要防“手滑删库/调用内网”。

---

## 11. MVP 范围

### 11.1 做

1. 创建一个 Agent（名称/描述/代码目录或 Git 仓库）；
2. 上传/挂载代码 + `langgraph.json`；
3. 构建镜像（Docker）；
4. 构建时抽取 graph_json + Mermaid；
5. 只读流程图（React Flow）；
6. Chat 运行 + SSE 流式；
7. 运行态节点高亮；
8. Run 详情 + Trace 深链；
9. 版本/回滚；
10. 单租户本地部署。

### 11.2 不做

- 可视化编辑；
- Langflow；
- GraphSpec/代码生成；
- NL 构建 Agent；
- 多 Agent；
- Dashboard；
- 多租户/SSO/计费；
- 代码在线编辑（可以后续加 Monaco）。

---

## 12. 7 天技术验证

| 天 | 验证 | 通过标准 |
|---|---|---|
| D1 | 手写一个 LangGraph Agent（model/tools/conditional） | 本地能跑 |
| D1-2 | Docker 构建 + import 校验 | 镜像可启动；`get_graph()` 成功 |
| D2 | `get_graph(xray=True).to_json()` | nodes/edges/conditional 正确 |
| D2-3 | React Flow 只读渲染 | 节点/边/条件标签/布局正确 |
| D3-4 | Aegra（或 FastAPI）跑起来 + SSE | Chat 流式；节点事件可见 |
| D4-5 | 运行态高亮 | 当前节点/路径/完成状态正确 |
| D5-6 | Run 详情 + Trace 深链 | 输入/输出/Token/延迟/Trace 可看 |
| D6-7 | 版本/回滚 + 压测 | 旧版本可切回；5-20 并发可用 |

**Go/No-Go：**
- `get_graph().to_json()` 是否能覆盖你的图（conditional/Command/子图）？
- 运行态事件能否稳定映射到节点？
- Docker 构建/启动时间是否可接受？

---

## 13. 风险

| 风险 | 说明 | 缓解 |
|---|---|---|
| 动态路由画不全 | `Command`/无 path_map 的条件边 | 代码规范 + path_map + `Command[Literal]`；运行时补全 |
| 代码构建慢 | Docker/依赖安装 | 缓存 layer；预构建；单 Agent 可接受 |
| 代码安全 | 用户代码不可信 | 容器/沙箱；资源/网络限制 |
| 版本漂移 | 代码/依赖/镜像不一致 | image digest + lockfile + 构建快照 |
| 图太大 | 几十个节点/子图 | xray 深度、折叠、自动布局 |
| Aegra 过重 | 单 Agent 不需要 Agent Protocol | 方案 C：FastAPI Runner |
| 运行时事件映射 | 子图/namespace 复杂 | 先支持主图；子图后期 |

---

## 14. 结论

1. **用户写代码，平台只读图**——这是最简单、最符合 LangGraph 的路线。
2. **图结构用 `get_graph(xray=True).to_json()`**；Mermaid 只做导出。
3. **React Flow 只读渲染**；运行时用 SSE 事件叠加高亮。
4. **Langflow 不需要**；GraphSpec/可视化编辑器也不需要。
5. **Aegra 可选**：要 Run 管理/流式/HITL 就用；只自用单 Agent 也可以 FastAPI 直接跑。
6. **MVP 先做**：代码 → 构建 → 图 → Chat → 运行态 → Trace → 版本；其他全部后置。

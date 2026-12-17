# 一期 07：Chat 实现方案

> 先说明：本文的 “Chat” 指 **Agent 构建完成后的 Run Chat**。  
> “用对话构建 Agent”的 Builder Chat 是一期核心，见 [`08-BuilderChat设计.md`](./08-BuilderChat设计.md)。

---

## 1. 定位

Chat 不是“再调一次 LLM”，而是 **Aegra 运行时的前端控制台**：

```text
Web Chat
  → FastAPI /api/threads/:id/runs/stream
  → Aegra（threads/runs/streaming/checkpoint/HITL）
  → 用户 LangGraph 代码
  → Ollama Cloud / tools
  → SSE 回到 Web
  → 同时更新：消息、工具卡、节点高亮、Run 状态、Trace 链接
```

Chat 自己不保存业务状态；状态在 Aegra/Postgres。前端只做：

- 发消息；
- 收 SSE；
- 渲染消息/工具/中断；
- 映射图节点；
- 跳 Run/Trace。

---

## 2. 页面结构

```text
┌─────────────────────────────────────────────────────────────┐
│ Agent ▾ | Version ▾ | Thread ▾ | + New Thread | 图开关       │
├──────────────────────────────────────────┬──────────────────┤
│ Message List                             │ Graph Panel      │
│                                          │                  │
│  user: ...                               │  [start]         │
│  assistant: ...                          │    ↓             │
│  ┌ Tool Call: order_lookup ─────────┐   │  [model] 高亮    │
│  │ args / result / latency          │   │    ⇢ [tools]     │
│  └──────────────────────────────────┘   │    ⇢ [end]       │
│  ┌ Interrupt: 是否退款？ ───────────┐   │                  │
│  │ [批准] [拒绝] [编辑参数]         │   │ 当前节点/耗时    │
│  └──────────────────────────────────┘   │                  │
│                                          │                  │
├──────────────────────────────────────────┴──────────────────┤
│ Composer: [输入...] [发送] [停止]   Run: running   Trace ↗   │
└─────────────────────────────────────────────────────────────┘
```

- 图面板可折叠；窄屏默认收起；
- 点击图节点 → 打开完整 Graph 页/定位节点；
- 顶部版本切换：切换后新 Thread 使用该版本；
- 旧 Thread 绑定它创建时的版本。

---

## 3. 端到端流程

```text
1. 进入 /agents/:id/chat
2. 如果没有 threadId：
   POST /api/agents/:id/threads
   → thread_id
3. 用户输入：
   POST /api/threads/:threadId/runs/stream
   body: { input: { messages: [{ role: "user", content }] } }
4. FastAPI 代理到 Aegra，返回 SSE
5. 前端消费：
   metadata → run_id
   messages → token
   updates → 节点输出
   tasks → 节点开始/结束
   values → 状态/中断
   custom → 工具/自定义
6. 结束：
   values/status → success/error/interrupted
7. 用户可：
   - 停止 → POST /runs/:runId/cancel
   - 重试 → 新 run
   - 中断 → POST /runs/:runId/resume
```

---

## 4. API

| 方法 | 路径 | 用途 |
|---|---|---|
| `POST` | `/api/agents/:agentId/threads` | 新建 thread |
| `GET` | `/api/agents/:agentId/threads` | thread 列表 |
| `GET` | `/api/threads/:threadId` | thread 详情/历史 |
| `POST` | `/api/threads/:threadId/runs/stream` | 发起 run + SSE |
| `POST` | `/api/runs/:runId/cancel` | 停止 |
| `POST` | `/api/runs/:runId/resume` | HITL 恢复 |
| `GET` | `/api/runs/:runId` | Run 详情 |
| `GET` | `/api/runs/:runId/trace` | Trace 链接/ID |

> 具体字段以 Aegra 当前 API 为准；FastAPI 只做代理/鉴权/映射。

---

## 5. SSE 事件映射

| 事件 | 数据 | UI |
|---|---|---|
| `metadata` | run_id | 记录当前 Run |
| `messages` | `[chunk, metadata]` | 追加/流式消息 |
| `updates` | `{node: update}` | 节点输出/状态 |
| `tasks` | 节点开始/结束 | 节点高亮/时间线 |
| `values` | 状态快照 | 状态面板/中断 |
| `custom` | 自定义 | 工具/事件 |
| `error` | 错误 | 错误卡/重试 |

---

## 6. 前端状态

```ts
type ChatState = {
  threadId: string | null;
  runId: string | null;
  status: "idle" | "running" | "interrupted" | "success" | "error";
  messages: ChatMessage[];
  toolCalls: Record<string, ToolCall>;
  interrupts: Interrupt[];
  values: Record<string, unknown>;
  nodeStatus: Record<string, "idle" | "running" | "success" | "error" | "skipped">;
  activeNode: string | null;
  error: string | null;
};
```

- 服务端状态（threads/runs/versions）：TanStack Query；
- 流式瞬态（当前 token、当前节点）：Zustand/局部 state；
- URL：`?thread=...&run=...`，可分享/刷新恢复；
- 断线：保留已收消息，重连补事件。

---

## 7. 消息渲染

### 7.1 消息类型

- `human`：用户；
- `assistant`：文本/推理/工具调用；
- `tool`：工具结果（按 `tool_call_id` 关联）；
- `system`：可选，不展示或折叠；
- `error`：错误卡。

### 7.2 流式

- 按 message id 聚合 chunk；
- 工具参数可能是**部分 JSON**：先显示“正在调用…”，完成后解析；
- 工具结果到达后，把对应 ToolCall 卡从 running → success/error；
- 不要每个 token 都重排整个列表；
- Markdown 增量渲染，代码块/表格延迟到稳定后高亮。

### 7.3 工具卡

```text
┌ Tool: order_lookup ────────────────────────────┐
│ 参数: { order_id: "123" }                       │
│ 状态: running / success / error                 │
│ 结果: ...（可折叠）                             │
│ 耗时: 320ms   [查看 Trace]                      │
└─────────────────────────────────────────────────┘
```

### 7.4 中断卡

```text
┌ 需要确认：是否执行退款？ ──────────────────────┐
│ 工具: refund  金额: ¥299  订单: 123              │
│ [批准] [拒绝] [编辑参数]                         │
└─────────────────────────────────────────────────┘
```

- 提交后调用 resume；
- 同一 thread；
- 显示 pending；
- 不要重复提交。

---

## 8. 图同步

### 8.1 数据

- 静态图：`graph_snapshot`（`get_graph(xray=True).to_json()`）；
- 运行时：SSE `tasks/updates`。

### 8.2 映射

- `tasks` 的节点名 → graph node id；
- 子图 namespace → 展开对应子图；
- 当前节点：running；
- 完成：success；
- 错误：error；
- 实际路径：按 updates 顺序高亮边；
- `Command` 动态路由：静态图没有的边，运行时补一个“动态跳转”提示。

### 8.3 性能

- Token 流只更新 Chat，不触发 Graph 重渲染；
- 节点组件 `React.memo`；
- 节点状态批量更新（requestAnimationFrame/50ms 节流）；
- 大图折叠/虚拟化。

---

## 9. Threads

- 新建；
- 列表（标题/时间/版本/最近状态）；
- 切换：加载 thread 历史 + 状态；
- 重命名/删除；
- URL 同步；
- 二期：fork/replay/编辑历史消息。

---

## 10. 错误/重试

| 场景 | 处理 |
|---|---|
| SSE 断开 | 显示“重连中”；自动重连；保留已收消息 |
| Run error | 错误卡 + Trace + 重试（新 run） |
| Aegra 不可用 | 顶部状态红；禁用发送；重试 |
| 超时 | 停止/重试 |
| 中断未处理 | 发送禁用/提示先处理中断 |
| 工具错误 | ToolCall 卡 error；模型决定是否重试 |

---

## 11. Composer

- Enter 发送；Shift+Enter 换行；
- 运行中显示“停止”；
- 中断时显示“请先处理审批”；
- 版本选择器（新 thread 生效）；
- 新建 thread；
- 附件/图片：二期；
- 发送前校验空内容。

---

## 12. 性能/UX

- 消息列表虚拟化；
- 自动滚动到底部，但用户上滚时暂停；
- 复制消息/代码；
- 代码高亮；
- 错误可读；
- 空状态：引导发第一条消息；
- 移动端：图面板折叠；
- 可访问性：键盘/焦点/aria。

---

## 13. 一期验收

| # | 场景 | 通过标准 |
|---|---|---|
| 1 | 新建 thread | 成功；URL 带 thread |
| 2 | 发消息 | SSE 流式；消息完整 |
| 3 | 工具调用 | ToolCall 卡状态/结果正确 |
| 4 | 节点高亮 | 当前/完成/失败正确 |
| 5 | 停止 | 取消成功；UI 状态正确 |
| 6 | 错误 | 错误卡 + Trace + 重试 |
| 7 | 中断（可选） | 审批/恢复正确 |
| 8 | Thread 切换 | 历史/状态正确 |
| 9 | 断线 | 重连后不丢消息 |
| 10 | 性能 | Token 流不卡；图不重渲染 |

---

## 14. Builder Chat（用对话构建 Agent）

Builder Chat 是一期核心，但与运行 Chat 分离：

- 运行 Chat：Aegra + 已构建版本；
- Builder Chat：coding agent 在 sandbox workspace 写/改代码；
- Builder 工具：`write_file`、`build`、`get_graph`、`run_test`、`publish`；
- Builder 运行验证：sandbox Aegra + 冒烟；
- UI：Chat + Code/Diff + Graph 三栏。

详见：

- [`08-BuilderChat设计.md`](./08-BuilderChat设计.md)
- [`10-运行验证环境.md`](./10-运行验证环境.md)

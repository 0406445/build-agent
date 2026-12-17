# Build Agent（R371-R377）

> 目标：让非技术用户从「提交文件」一路走到「可对外问答的 Agent」，卡住时知道原因，下一步有按钮；同时给技术用户一个能对话、能调试的 Build Chat。

## 1. 定位

Build Agent 不是通用聊天机器人，也不是写代码的 coding agent。它是 **RAG 构建/调试助手**：

- 知道一个知识库从 0 到可问答要经过哪些步骤；
- 能从真实数据判断当前卡点，而不是靠模型猜；
- 能通过受控工具执行安全动作（处理、标注、建索引、召回、评测）；
- 关键动作（删除、发布、生成 Key）必须人工确认；
- 对话只是解释器和执行器，**状态机是主**。

## 2. 架构

```text
Web /kbs/:id/build
  ├─ 左：步骤条 + 状态/阻塞
  ├─ 中：当前步骤卡片 + 执行按钮
  └─ 右：Build Chat（SSE）
        │
FastAPI（7201）
  ├─ Build session / status / step run / skip / reset
  ├─ Build Chat SSE 代理
  ├─ build_event 审计
  └─ 复用 jobs / labels / engines / retrieval / eval / agents
        │
Build Agent sidecar（7202，OpenCode）
  └─ opencode run --format json --auto
       workspace = AGENTS.md + skills + ragctl
        │
ragctl（Python stdlib）
  └─ 平台 API：kb / docs / jobs / labels / engines /
     retrieval / eval / agent / step / diag
```

## 3. 步骤与门禁

| # | key | 标题 | 前置 | 可选 | 完成条件 |
|---|---|---|---|---|---|
| 1 | `upload` | 提交文件 | — | 否 | 至少 1 个最新文档 |
| 2 | `process` | 解析、清洗、切片 | upload | 否 | 所有最新文档 `ready` |
| 3 | `chunks` | 检查切片 | process | 否 | 有 chunk，且 ready 文档都有切片 |
| 4 | `labels` | 自动标注与人工审核 | chunks | 是 | 无 pending，且 ready 文档都有标注 |
| 5 | `engines` | 配置检索引擎 | chunks | 否 | 至少 1 个 enabled 引擎 |
| 6 | `retrieval` | 召回测试 | engines | 否 | 至少 1 次 `retrieval_run` |
| 7 | `eval` | 评测 | retrieval | 是 | 有用例 + 至少 1 次成功评测 |
| 8 | `agent` | 发布 Agent | retrieval | 否 | Agent 有 API Key |
| 9 | `acceptance` | 验收问答 | agent | 否 | 至少 1 条 assistant 消息 |

状态：`done / running / pending / blocked / failed / skipped`。

- 状态优先从现有表实时推导（Document / Chunk / Label / EngineConfig / RetrievalRun / EvalSet / EvalCase / EvalRun / Agent / Conversation / Message / Job）；
- `build_step` 只保存人工覆盖：`skip`、手工确认（chunks）、执行失败；
- 前置未满足时当前步骤 `blocked`，并给出 `PREREQUISITE` 阻塞原因。

## 4. API

```text
POST /api/kbs/:id/build-sessions          {goal?, reuse?}
GET  /api/kbs/:id/build-sessions
GET  /api/build-sessions/:id
GET  /api/build-sessions/:id/status?check_health=false
GET  /api/build-sessions/:id/events?limit=100
GET  /api/build-sessions/:id/messages
POST /api/build-sessions/:id/steps/:key/run    {confirm?, params?}
POST /api/build-sessions/:id/steps/:key/skip
POST /api/build-sessions/:id/steps/:key/reset
POST /api/build-sessions/:id/chat               SSE
```

### 步骤动作

| key | 动作 | 参数 |
|---|---|---|
| `upload` | 人工上传；API 返回提示 | — |
| `process` | 为所有非 ready 最新文档排队 `process_document` | — |
| `chunks` | 人工确认切片 | — |
| `labels` | 对未标注 ready 文档跑 `auto_label_document` | `max_docs`、`document_ids` |
| `engines` | 启用默认引擎并建索引 | `engines[]` |
| `retrieval` | 跑召回并保存 `retrieval_run` | `query`、`top_k`、`rewrite` 等 |
| `eval` | 自动建评测集/用例并跑分 | `max_cases`、`name` |
| `agent` | 设置 Agent + 生成 API Key（需 confirm） | `prompt`、`quota`、`memory_window`、`rotate` |
| `acceptance` | 人工问答验收；返回聊天入口 | `questions[]` |

`CONFIRM_REQUIRED`（HTTP 409）表示动作未确认；`--confirm` / `{confirm:true}` 后重试。

## 5. ragctl

```bash
ragctl --json status
ragctl --json diag
ragctl --kb <id> docs upload --file ./a.md --process --wait
ragctl --kb <id> docs upload --dir ./docs --process --wait
ragctl --kb <id> docs upload --file ./bundle.zip --process --wait
ragctl --kb <id> step run --key process
ragctl --kb <id> step run --key retrieval --params '{"query":"退款多久到账"}'
ragctl --kb <id> step skip --key labels
ragctl --kb <id> agent publish --confirm
ragctl --kb <id> --key <api_key> agent chat --question "退款多久到账？"
```

- 全局参数可放在子命令前或后；`step --key` 与全局 `--key` 已做区分。
- 破坏性动作：`kb delete`、`docs delete`、`agent publish`、`agent key` 必须 `--confirm`，否则退出码 2。
- 默认人类可读；`--json` 给 Build Agent / 脚本。

## 6. Build Chat（OpenCode sidecar）

- `services/build_agent`：Node HTTP 服务，`POST /chat/stream` 代理 `opencode run --format json --auto`。
- 每个 Build 会话一个隔离 workspace：`data/build-workspaces/<session_id>/`，包含：
  - `AGENTS.md`（角色、施工顺序、调试顺序、输出格式、安全边界）
  - `skills/<name>/SKILL.md`（build-assets 10 个技能 + offline 2 个技能）
  - `scripts/ragctl`
  - `offline/local_kb`、`offline/cli`（保证 `ragctl local/catalog/plan` 在 workspace 内可用）
  - `opencode.json`（instructions 指向 AGENTS.md）
  - workspace 跨轮保留（如 `build-plan.json`），仅刷新资产文件
- SSE 事件：`text / tool / usage / error / done`；前端显示文本、工具卡（命令/输出/耗时）。
- 环境变量：`RAG_API_URL`、`RAG_API_KEY`、`RAG_KB_ID`、`RAG_BUILD_SESSION_ID`、`RAGCTL_JSON=1`。
- 模型：`BUILD_AGENT_MODEL` 为空时使用 OpenCode 当前默认模型。

### 启动（本地）

```bash
cd build_rag_project/services/build_agent
npm install
RAG_API_URL=http://localhost:7201/api npm run dev
# 或
BUILD_AGENT_PORT=7202 npx tsx src/index.ts
```

API 侧：

```bash
BUILD_AGENT_ENABLED=true
BUILD_AGENT_URL=http://127.0.0.1:7202
BUILD_AGENT_MODEL=           # 空 = OpenCode 默认
BUILD_AGENT_TOKEN=           # 可选，sidecar 与 API 共享
```

## 7. 安全

- 删除 KB/文档、发布 Agent、生成/轮换 Key：必须确认；API 与 CLI 双重校验。
- `ragctl` 不发任意 HTTP，只封装已注册平台命令；不执行 `rm -rf` / `git` / DB 直连。
- `AGENTS.md` 明确禁止读取/输出 `.env`、Key、密码；Key 只提示用户保存。
- 所有步骤执行、跳过、失败、Build Chat 消息写 `build_event`，可回放。
- 单租户自用；workspace 隔离但非强沙箱，生产建议独立容器 + 只读资产挂载。

## 8. 测试

```bash
# 全量集成（需要 API 运行）
cd apps/api && uv run pytest -q

# Build 全流程
uv run pytest ../../tests/test_build_flow.py -q
```

覆盖：建库 → 上传 → 处理 → 确认切片 → 跳标注 → 引擎 → 召回 → 评测 → 确认门禁 → 发布 → Agent 问答 → 审计。

## 9. 上传

- 支持单文件、文件夹（浏览器目录选择）、`zip` 批量；
- 单文件上限 `MAX_UPLOAD_MB`（默认 1GB，含 zip 包本身）；文件夹/批次总量不截断；
- zip 解压单文件同样受单文件上限约束，并有 `MAX_ARCHIVE_MB` / `MAX_ARCHIVE_ENTRIES` 防 zip bomb；
- 路径穿越、隐藏文件、`__MACOSX`、非文档类型会被跳过并出现在结果的 `failed` 列表。

## 10. 已知限制

- OpenCode 需要本机已登录的模型 provider；容器部署需挂载 auth/config。
- 自动标注/召回改写会调用 LLM，可能慢/产生费用；评测合成用例只是冒烟，生产要用真实问题。
- Build Chat 每次仍是独立 `opencode run`，不保留 OpenCode 会话；API 会把最近 12 条 Build 消息作为上下文传给 sidecar，workspace 跨轮保留。
- 配额暂无按月重置；webhook 无重试/去重。
- 前端向导目前聚焦主流程；chunk 在线编辑仍跳转文档页。

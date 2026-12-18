# CONTRACTS v0.1

> 状态：**Day 1 冻结版（Wave 0）**。所有前后端/模板按此实现。
> 改动只能由 Contract / Integration 做，改完必须广播。
> 单一契约文件（暂不拆 `docs/contracts/`，等 Week 2 出现真实冲突再拆）。
> 共享类型：`packages/shared/types.ts`、`packages/shared/types.py`（与本文件同步）。

---

## 0. 已冻结的决策

| # | 决策 | 说明 |
|---|---|---|
| D1 | ID 用 UUIDv4（字符串） | 前端不做自增假设 |
| D2 | 时间为 RFC3339 UTC（`2026-12-14T09:00:00Z`） | DB 用 `timestamptz` |
| D3 | JSON 字段统一 `snake_case` | 不混 camelCase |
| D4 | API 前缀 `/api` | 另保留 `GET /health` 供探活 |
| D5 | 认证：单租户可选 `X-API-Key` | 配置 `CONTROL_PLANE_TOKEN` 后强制；为空则放行（仅本机自用） |
| D6 | 分页：cursor，`?limit=20&cursor=...` | 响应 `{items, next_cursor}`，`next_cursor=null` 表示结束 |
| D7 | **代码来源 MVP 只支持 `local`** | `POST /agents/:id/code` 传本机绝对路径，服务端复制进 workspace；`zip/git` 预留字段不实现 |
| D8 | Draft = 可变工作区指针，每个 Agent 一个 | Agent 创建时自动建 draft + version#1（status=`draft`） |
| D9 | Version = 不可变快照 | 每次 Build 产出一个不可变 version：当前最新 version 仍是 `draft`（从未构建）时复用它，否则新建；`draft_built` 之后 workspace 变更不影响它 |
| D10 | **Validate 由 Build 收尾自动触发** | 构建成功 → `import graph` + `get_graph(xray=True)` + 图校验 → 通过 `draft_validated`，失败留在 `draft_built` 并记录 `validation_error`；也可手动 `POST .../graph/validate` 重跑 |
| D11 | Publish 只接受 `draft_validated` | 否则 `PUBLISH_REQUIRES_VALIDATION` |
| D12 | 同一 Agent 只有一个 active release | DB 部分唯一索引保证 |
| D13 | Run Chat 只连 published 版本 | Thread 创建时绑定当时的 active version，之后不随发布/回滚改变 |
| D14 | 图在构建期提取（容器内 `import graph`） | Aegra graph 端点作为二次校验，不作为主来源 |
| D15 | 每个 Agent 版本一个 Aegra 容器 | 草稿容器用独立 database `aegra_draft_<short8>`；生产用 `aegra` |
| D16 | Build 不切流量 | 构建/验证都只写 draft 版本，不动 active release |

---

## 1. 通用约定

- 请求/响应 `Content-Type: application/json`（SSE、日志、下载除外）。
- 成功：2xx + 资源 JSON；创建返回 `201`；异步受理返回 `202`。
- 失败：统一错误结构（§9），HTTP 状态码语义化（400/401/404/409/422/502）。
- 请求头 `X-Request-ID` 可选；服务端总是回写该头。
- 时间字段只由服务端生成，客户端传的一律忽略。

---

## 2. API

### 2.1 Agent（顶层实体）

> 单租户、单层：**Agent 是顶层实体**，没有 Project 层。每个 Agent 独立拥有 draft / versions / releases / threads。

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/agents` | `?limit&cursor` | `Paginated<Agent>` |
| POST | `/api/agents` | `{name, slug?}` | `201 Agent` |
| GET | `/api/agents/:id` | — | `Agent` |
| DELETE | `/api/agents/:id` | — | `204`（级联删除版本/会话/验收，并清理镜像/容器/草稿库/工作区） |
| PATCH | `/api/agents/:id` | `{name?}` | `Agent` |
| GET | `/api/agents/:id/versions` | `?status&limit&cursor` | `Paginated<AgentVersion>` |
| GET | `/api/versions/:id` | — | `AgentVersion` |

创建 Agent 的副作用（同一事务）：

1. 插入 `agent`（`slug` 全局唯一）；
2. 插入 `draft`（`workspace = workspaces/<agent_id>`，从 `agent-template-min` 自动初始化，只含 `agent/` 与配置文件）；
3. 插入 `agent_version` #1，`status=draft`，`source=local`。

`slug` 缺省由 `name` 生成；冲突返回 `409 CONFLICT`。

### 2.2 代码来源

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| POST | `/api/agents/:id/code` | `{kind:"local", path}` | `202 {draft, files_count, snapshot_id}` |
| POST | `/api/agents/:id/code/archive` | `multipart: file=agent.zip` | `202 {draft, files_count, snapshot_id}` |
| GET | `/api/agents/:id/draft` | — | `Draft` |

规则：

- `path` 必须是绝对路径，且位于 `ALLOWED_CODE_ROOTS` 白名单内，否则 `VALIDATION_ERROR`；
- archive 只接受 zip（≤20MB、≤500 个文件、解压 ≤100MB），必须含运行时代码；拒绝绝对路径、`..`、symlink，忽略 `__MACOSX`/`.DS_Store`/`.env*`/缓存目录；允许整个项目打在一个顶层目录里；
- 两种方式都只保留运行时白名单：`agent/`、`langgraph.json`、`pyproject.toml`、`uv.lock`、`.gitignore`、`AGENTS.md`、`design.json`；复制到 `draft.workspace`，覆盖旧内容（保留 `.git` 除外）；
- 同时写一条 `workspace_snapshot`（`git_commit` 可为空字符串，`diff` 为变更摘要）。

### 2.2.1 需求确认（Builder 门禁）

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/agents/:id/requirement` | — | `Requirement` |
| PUT | `/api/agents/:id/requirement` | `RequirementInput` | `Requirement` |
| POST | `/api/agents/:id/requirement/confirm` | — | `Requirement` |

```json
{
  "goal": "订单查询助手",
  "constraints": ["只读", "中文回答"],
  "open_questions": [{"text": "是否需要退款能力", "resolved": false}],
  "assumptions": ["订单号格式 A####"],
  "acceptance": ["能按订单号返回状态与物流"],
  "confirmed_at": "2026-12-14T10:00:00Z"
}
```

`POST /builds` 前置：`confirmed_at` 非空，否则 `409 REQUIREMENT_NOT_CONFIRMED`。

### 2.2.2 设计契约（design.json）

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/agents/:id/design` | — | `DesignPayload` |
| PUT | `/api/agents/:id/design` | `DesignPayload` | `DesignPayload` |

```json
{
  "contract": {"outcome": "...", "sources_of_truth": [], "authority": "", "side_effects": [], "global_completion": "", "out_of_scope": []},
  "scenarios": [{"name": "...", "disposition": "active", "trigger": "", "input": "", "result": "", "boundary": "", "acceptance": "", "evidence": "",
    "tests": [{"input": "用户输入", "expect": {"tools": [], "contains": [], "status": "success"}, "source": "user"}]}],
  "flows": [{"scenario": "...", "stages": [{"stage": "", "input_state": "", "action": "", "accepted_output": "", "failure_wait": "", "next": ""}]}],
  "implementation_map": [{"stage": "", "owner": "", "status": "done"}]
}
```

- 来源：Builder 写入工作区 `design.json`，构建时平台读取并落到 `draft.design`；
- `active/merged/out_of_scope` 三选一；每个 active 场景必须有 flow 与 implementation_map 行；
- `tests[].source`: `user`（验收依据）或 `proposed`（仅建议，不能作为通过标准）；
- 测试用例最多 10 条/场景组；没有 `expect` 时只展示实际结果，不判定通过；
- 前端设计卡读取 GET；用户也可 PUT 修正。

### 2.2.3 运行资源

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/agents/:id/runtime-config` | — | `RuntimeConfig` |
| PUT | `/api/agents/:id/runtime-config` | `RuntimeConfig` | `RuntimeConfig` |

```json
{"memory_mb": 1024, "cpu": 2, "max_concurrency": 2, "idle_minutes": 30}
```

- 资源跟 Agent 绑定，不跟版本绑定；保存后下次启动运行时生效；
- 启动容器映射：`--memory/--memory-swap`、`--cpus`、`--pids-limit`；
- 并发映射：`WORKER_COUNT=1`、`N_JOBS_PER_WORKER=max_concurrency`；
- 旧版本 prod/draft 超过 `idle_minutes` 无访问 → `make gc-runtime` 回收；
- 旧 thread 来消息时按镜像懒启动。

### 2.3 Build

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| POST | `/api/agents/:id/builds` | `{agent_version_id?}` | `202 Build` |
| GET | `/api/builds/:id` | — | `Build` |
| GET | `/api/builds/:id/logs` | `?follow=false` | `text/plain`；`follow=true` 为 SSE，事件名 `log`，结束 `done` |
| GET | `/api/versions/:id/builds` | `?limit&cursor` | `Paginated<Build>` |

`POST /builds` 语义：

1. 未传 `agent_version_id` 时，快照当前 draft 生成新 version（`number` 递增）；
2. 新建 `build(status=queued)`，异步执行；
3. 构建成功 → `image_digest` 落库、`status=draft_built`、提取图；
4. 图校验通过 → `status=draft_validated` + `validated_at`；
5. `import graph` 失败 → `status=build_failed`，`build.error.code=BUILD_FAILED`；
6. 图结构非法 → 保持 `draft_built`，`agent_version.validation_error` 记录详情。

### 2.4 Graph

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/agents/:id/versions/:versionId/graph` | — | `GraphResponse` |
| GET | `/api/agents/:id/draft/graph` | — | `GraphResponse`（取 draft 的最近一次构建） |
| POST | `/api/agents/:id/versions/:versionId/graph/validate` | — | `202 {status, errors[]}` |

### 2.5 Draft / Publish / Rollback

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| POST | `/api/agents/:id/publish` | `{agent_version_id, note?}` | `201 Release` |
| POST | `/api/agents/:id/rollback` | `{release_id}` | `200 Release` |
| GET | `/api/agents/:id/releases` | `?limit&cursor` | `Paginated<Release>` |
| GET | `/api/agents/:id/releases/active` | — | `Release`（无则 404） |

发布事务：

```
lock agent
assert version.status == draft_validated
old = active release (if any)
insert release(active=true)
old.active = false; old_version.status = archived
version.status = published
```

回滚事务：目标 release 必须属于该 agent 且存在；同样切换 active，当前 published 版本转 `archived`，目标版本转 `published`。**不重建、不重启**。

### 2.6 Thread / Run

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| POST | `/api/agents/:id/threads` | `{title?}` | `201 ThreadMap` |
| GET | `/api/agents/:id/threads` | `?limit&cursor` | `Paginated<ThreadMap>` |
| GET | `/api/threads/:id` | — | `{thread, runs[]}` |
| POST | `/api/threads/:id/runs/stream` | `RunStreamRequest` | `text/event-stream`（§6） |
| POST | `/api/runs/:id/cancel` | — | `RunMap` |
| POST | `/api/runs/:id/retry` | — | `text/event-stream`（重发最后一条 user 消息，同 thread） |
| POST | `/api/runs/:id/resume` | `{resume}` | `text/event-stream` |
| GET | `/api/runs` | `?agent_id&status&limit&cursor` | `Paginated<RunMap>` |
| GET | `/api/runs/:id` | — | `RunMap` |
| GET | `/api/runs/:id/trace` | — | `RunTraceResponse` |

创建 thread 时必须存在 active release，否则 `409 CONFLICT`（错误码 `RUNTIME_UNAVAILABLE` 用于容器起不来）。

**HITL 约定**：模板图 `agent_hitl` 在 `approval` 节点调用
`interrupt({"action": ..., "amount": ..., "question": ...})`，中断值随 `values`
事件里的 `__interrupt__` 下发给前端。`POST /api/runs/:id/resume` 的
`{resume}` 原样透传为 LangGraph `Command(resume=...)`：`true/false` 表示批准/拒绝，
也接受 `{"approved": bool}` 形式。恢复必须使用同一个 thread_id。

### 2.7 Tools

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/agents/:id/tools` | — | `ToolInfo[]` |
| POST | `/api/agents/:id/tools/test` | `{tool, args}` | `ToolTestResult` |

工具来源：已发布版本镜像内 `agent/tools.py` 的 `TOOLS` 列表；平台只读取 `name/description/args_schema`，不执行任意用户代码。`tools/test` 在 Aegra 容器内以受限子进程执行，超时 30s。

### 2.8 Settings

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/settings/models` | — | `{provider, base_url, model, has_key}` |
| POST | `/api/settings/models` | `{base_url, model, api_key?}` | 同 GET（`api_key` 不回显） |
| POST | `/api/settings/models/test` | `{base_url, model, api_key?}` | `{ok, latency_ms, error?}` |
| GET | `/api/settings/models/available` | — | `{provider, models: [{id, name?}]}` |
| GET | `/api/settings/secrets` | — | `[{name, masked, updated_at}]` |
| POST | `/api/settings/secrets` | `{name, value}` | `201 {name, masked}` |
| DELETE | `/api/settings/secrets/:name` | — | `204` |

### 2.8.5 对话附件

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| POST | `/api/agents/:id/attachments` | `multipart: files[] + paths(JSON)` | `AttachmentOut` |

```json
{
  "id": "c7a1cd43a1a0480d",
  "agent_id": "uuid",
  "created_at": "...",
  "files": [{"path": "docs/a.md", "size": 120, "text": true, "content_type": "text/markdown"}]
}
```

- 文件夹用 `webkitdirectory` 选择，`paths` 保留相对路径；
- 限制：单文件 10MB、总计 50MB、一次 300 个；
- 文本文件内容会注入消息（单文件 2 万字符、总计 6 万字符），二进制只给路径；
- Builder Chat：附件复制到工作区 `.attachments/<id>/`，`.attachments/` 不参与构建、不回写工作区；
- Run Chat：运行时每次开跑前把附件复制到容器 `/tmp/agent-attachments/<id>/`；
- 消息请求增加 `attachment_ids: string[]`（Builder Chat 与 `/threads/:id/runs/stream` 都支持）。

### 2.9 Builder Chat（OpenCode 会话）

| Method | Path | 请求 | 响应 |
|---|---|---|---|
| POST | `/api/agents/:id/builder/sessions` | `{title?}` | `201 BuilderSession` |
| GET | `/api/agents/:id/builder/sessions` | `?limit` | `Paginated<BuilderSession>` |
| GET | `/api/builder/sessions/:id` | — | `{session, messages[]}` |
| POST | `/api/builder/sessions/:id/messages/stream` | `{content}` | `text/event-stream`（§6.1） |
| POST | `/api/builder/sessions/:id/cancel` | — | `{cancelled: bool}`（终止当前 OpenCode 子进程） |
| POST | `/api/agents/:id/debug/runs/stream` | `{input, thread_id?, version_id?}` | SSE（同 §6；用最近一次 Build 的 draft 运行时，不发布） |
| POST | `/api/agents/:id/debug/threads/:thread_id/resume/stream` | `{resume, version_id?}` | SSE：HITL 审批后恢复同一 thread |
| POST | `/api/agents/:id/verify/stream` | `{version_id?, cases[]}` | SSE：verify_started / case_started / case_event / case_done / verify_done |
| GET | `/api/agents/:id/verifications` | `?limit` | 历史验收运行 |
| GET | `/api/verifications/:run_id` | — | 验收详情（含每个用例） |
| GET | `/api/agents/:id/draft/diff` | — | `{patch, files[]}` |
| GET | `/api/agents/:id/draft/files` | — | `[{path, size}]` |
| GET | `/api/agents/:id/draft/file` | `?path=` | `{path, content}`（≤256KB） |

- Builder 会话绑定 draft workspace，由 Node sidecar 调 `opencode run --format json`；
- 需求卡未确认时，sidecar 每轮注入平台门禁：只允许在正文里追问、或用
  `scripts/platform_requirement.mjs` 写需求卡；代码/`design.json` 改动不落盘，禁止 Build/自测；
- 需求卡内容（goal/constraints/assumptions/acceptance/open_questions/confirmed_at）由 sidecar
  注入到每轮消息前缀（`[平台上下文]` 已确认 / `[平台门禁]` 未确认），Builder 无需也无法直接读库；
- 需求确认 `confirmed_at` 之后才允许改代码；确认只能由用户在 UI 点击，Builder 不得调 `/confirm`；
- 纯澄清轮不写能力盘点/自审/施工日志，避免把「提问」当成「交付」；
- 前端 Chat 状态按 Agent 缓存在模块级 store；生成中的 SSE 流在切换页面后继续消费，
  返回 Builder 时直接恢复进度，不用后端历史覆盖实时消息；
- `builder_session.external_session_id` 保存 OpenCode session id，用于多轮；
- `builder_session.progress` 保存施工日志：`{phase, last_handoff, next, updated_at, source}`；
  Builder 有变更时输出「交付摘要」段（含 阶段/上次交接/下一步，兼容旧「施工日志」段），平台解析后落库；
  缺失时按本轮 diff 兜底；
- 每轮结束把 `git diff` 写入 `workspace_snapshot.diff`；
- 草稿调试使用 `runtime_instance.kind=draft`，数据库 `aegra_draft_<short>`，不写 release；
- Builder 执行 `scripts/platform_selftest.mjs` 时，sidecar 额外发 `self_test` SSE 事件
  `{status, input, output}`，前端自动打开调试抽屉展示真实运行结果；
- 自测脚本先把 Builder 写作目录同步到草稿工作区，再 Build，避免测到上一轮代码；
- 草稿调试复用同一 thread；`values.__interrupt__` 表示 HITL 暂停，前端展示审批选项，
  用户选择后调用 resume 接口，`resume` 原样透传给 LangGraph `Command(resume=...)`；
- Aegra 会把平台的 Postgres checkpointer 注入图，容器被回收后重建，thread 与中断状态仍可恢复；
- 验收按用户用例逐条跑独立 thread；判定只用 `expect`，没有期望时 `passed=null`；
- 验收结果落 `verification_run` / `verification_case`；
- 平台不把用户代码 import 进 API 进程。

### 2.10 Health

`GET /health` 与 `GET /api/health` 等价：

```json
{"status":"ok","service":"builder-api","version":"0.1.0","env":"local","db":"ok"}
```

DB 不可达时返回 `200` + `status=degraded`、`db=unavailable`（探活不因依赖挂掉而失败）。

---

## 3. 状态机

### 3.1 AgentVersion

```
draft ──build 开始──▶ building ──成功──▶ draft_built ──图校验通过──▶ draft_validated
                         │                    │
                         └──失败──▶ build_failed
                                              │
                              draft_validated ──publish──▶ published ──被新版本替代──▶ archived
                                                                        ▲
                                                   rollback ────────────┘
```

转移表：

| from | event | to | 触发者 |
|---|---|---|---|
| draft | build 开始 | building | `POST /builds` |
| building | 镜像构建 + import 成功 | draft_built | build worker |
| building | 构建/import 失败 | build_failed | build worker |
| draft_built | 图校验通过 | draft_validated | build worker / manual validate |
| draft_built | 图校验失败 | draft_built | 记录 `validation_error`，不转移 |
| draft_validated | publish | published | `POST /publish` |
| published | 新版本发布 / 回滚 | archived | publish/rollback |
| archived | rollback 命中 | published | `POST /rollback` |

不变量：

- `published` / `archived` 的版本不可再构建、不可改 workspace；
- 一个 Agent 同时最多一个 `published`；
- `draft_built` 且 `validation_error != null` 不可 publish；
- Build 永不修改 active release。

### 3.2 Release

```
publish:  (none) → release#1(active) → release#2(active), release#1(inactive)
rollback: release#2(inactive) ──▶ release#1(active), release#2(inactive)
```

不变量：`(agent_id) WHERE active` 唯一；release 记录本身不可变（只改 `active`）。

### 3.3 Thread / Run

- Thread 绑定 `agent_version_id`（创建时的 active release 版本）；
- Run 属于 Thread，状态：`pending → running → success|error|cancelled|interrupted`；
- `interrupted` 只能由 `POST /runs/:id/resume` 继续；
- 回滚不影响已有 Thread/Run，旧版本容器在有活跃 Thread 时保留。

---

## 4. DB（PostgreSQL）

Aegra 用独立 database `aegra`；业务表在 `builder`。

```text
agent(id pk uuid, name text nn, slug text nn, runtime_config jsonb null, created_at timestamptz nn, updated_at timestamptz nn,
      unique(slug))

draft(id pk uuid, agent_id fk→agent unique, workspace text nn,
      base_version_id uuid null, requirement jsonb null,
      requirement_confirmed_at timestamptz null, design jsonb null,
      created_at, updated_at)

agent_version(id pk uuid, agent_id fk→agent, number int nn,
      status text nn, source text nn, image_digest text null,
      validation_error jsonb null, created_at, built_at null, validated_at null,
      unique(agent_id, number))

build(id pk uuid, agent_version_id fk→agent_version, status text nn,
      logs text null, error jsonb null, created_at nn, finished_at null,
      duration_ms int null)

graph_snapshot(id pk uuid, agent_version_id fk unique, graph_json jsonb nn,
      mermaid text nn, hash text nn, created_at nn)

release(id pk uuid, agent_id fk→agent, agent_version_id fk→agent_version,
      active bool nn default false, note text null, published_at timestamptz nn)

runtime_instance(id pk uuid, agent_version_id fk→agent_version, kind text nn,
      container_id text nn, base_url text nn, status text nn,
      created_at nn, updated_at nn)

builder_session(id pk uuid, agent_id fk→agent, title text nn, status text nn,
      external_session_id text null, progress jsonb null,
      created_at nn, updated_at nn)

builder_message(id pk uuid, session_id fk→builder_session, role text nn,
      content text nn, tool_calls jsonb null, created_at nn)

verification_run(id pk uuid, agent_id fk→agent, agent_version_id fk→agent_version null,
      total int, passed int, failed int, unknown int, summary jsonb, created_at)

verification_case(id pk uuid, run_id fk→verification_run cascade, scenario text,
      input text, expect jsonb, actual jsonb, passed bool null, reasons jsonb, created_at)

workspace_snapshot(id pk uuid, session_id fk→builder_session null,
      draft_id fk→draft null, git_commit text null, diff text null, created_at nn)

thread_map(id pk uuid, agent_id fk→agent, agent_version_id fk→agent_version,
      aegra_thread_id text nn unique, title text nn, created_at nn, updated_at nn)

run_map(id pk uuid, thread_map_id fk→thread_map, aegra_run_id text nn unique,
      status text nn, trace_id text null, input_tokens int null, output_tokens int null,
      tokens int null, cost numeric(12,6) null, latency_ms int null,
      created_at nn, updated_at nn)

usage_record(id pk uuid, run_id fk→run_map, model text nn,
      input_tokens int nn, output_tokens int nn, cost numeric(12,6) nn)

secret(id pk uuid, name text nn, ciphertext text nn,
      created_at nn, updated_at nn, unique(name))

api_key(id pk uuid, project_id fk→project, name text nn, hash text nn, created_at nn)

audit_log(id pk uuid, actor text nn, action text nn, resource text nn,
      details jsonb null, created_at nn)
```

索引：

```text
ix_agent_version_agent_number(agent_id, number desc)
ix_build_version_created(agent_version_id, created_at desc)
uq_release_active_agent(agent_id) WHERE active
ix_thread_map_agent(agent_id, created_at desc)
ix_run_map_thread(thread_map_id, created_at desc)
ix_run_map_status(status, created_at desc)
ix_builder_message_session(session_id, created_at)
ix_audit_log_created(created_at desc)
```

枚举落库为 text + CHECK（不用 PG enum，迁移更省事）：

```text
agent_version.status ∈ {draft,building,draft_built,draft_validated,published,archived,build_failed}
build.status         ∈ {queued,running,succeeded,failed,cancelled}
release.active       ∈ {true,false}
runtime_instance.kind∈ {draft,prod}
runtime_instance.status ∈ {starting,ready,unhealthy,stopped,failed}
run_map.status       ∈ {pending,running,success,error,cancelled,interrupted}
```

---

## 5. Graph JSON

来源：构建期在版本镜像内执行

```python
j = graph.get_graph(xray=True).to_json()
mermaid = graph.get_graph(xray=True).draw_mermaid()
```

业务可读名称：`agent/graph.py` 可导出两个可选字典，构建期一起提取：

```python
NODE_LABELS = {
    "agent": "理解需求并生成回答",
    "calc": "识别算式并计算",
    "tools": "调用计算器求值",
    "research:planner": "制定检索计划",
}
NODE_DESCRIPTIONS = {
    "calc": "用户只发算式时直接计算，不经过模型",
}
```

- key 用节点 id（子图用完整 id）；平台写入 `GraphNode.label/description`；
- 缺失时用平台兜底表（`agent`→理解需求并生成回答、`tools`→调用业务工具、`start/end`→开始/结束等）；
- **前端只展示 label，技术 id 只用于内部映射**。

条件边同理，可导出 `EDGE_LABELS` / `EDGE_DESCRIPTIONS`：

```python
EDGE_LABELS = {
    "agent->tools": "模型判断需要算数时",
    "agent->__end__": "可以直接回答时",
    "start->calc": "用户只发来纯算式时",
}
```

- key 为 `"source->target"`；`__start__/__end__` 可用 `start/end` 别名；
- 非条件边也可以写 label（会显示在连线上）；
- **优先级：代码显式 `NODE_LABELS/EDGE_LABELS` > 构建期自动标注 > 平台兜底**；
- 构建期自动标注是 Builder 内置能力：读取需求卡 + 图拓扑 + 关键代码，自动生成业务名称与条件，
  不需要用户额外对话；
- 缺失时平台按拓扑兜底（如 `→tools` = 需要调用工具时，`→end` = 可直接回答时）。

输出结构（与 `packages/shared/types.ts::GraphJSON` 一致）：

```json
{
  "nodes": [{"id": "agent", "name": "agent", "type": "node", "parent": null}],
  "edges": [
    {"source": "research:summarizer", "target": "agent", "conditional": false, "data": null},
    {"source": "agent", "target": "tools", "conditional": true, "data": "route_after_chat"}
  ],
  "subgraphs": {
    "research": {"nodes": [], "edges": []}
  }
}
```

**实测重要事实（2026-12-14，agent-template 冒烟）**：`xray=True` 的输出里**没有子图容器节点本身**，只有子图内部节点（`research:planner` 等）；且 raw `type` 是 `runnable`，不是 `node`。所以后端必须做归一化，不能直接透传。

归一化规则（B6 必须按此实现）：

1. `id` 保留原始值（子图节点形如 `research:planner`）；
2. `parent` = `id` 中第一个 `:` 之前的部分，主图为 `null`；
3. `name` = `:` 之后的最后一段；无命名空间时等于 `id`；
4. **为每个出现过的命名空间合成一个父节点**：`{id: ns, name: ns, type: "subgraph", parent: null}`（xray 不会给）；
5. `subgraphs[ns]` 收录 `parent == ns` 的节点与**两端都在该命名空间内**的边；
6. 跨命名空间的边（`research:* → agent`）在主图里**重写为 `research → agent`**，原始边保留在 `subgraphs[ns]` 详情中；
7. `type` 映射：`runnable → node`；`__start__ → start`；`__end__ → end`；合成的父节点 `subgraph`；
8. `conditional`：`to_json()` 边上的 `conditional` 字段优先；缺省时 `data != null` 视为条件边；
9. `data` 取边上的 `data`/label，没有则 `null`；
10. `START` / `END` 保留为节点（前端按 `type` 区分渲染）；
11. `hash = sha256(canonical_json(graph_json))`，用于比较两次构建是否同一拓扑。

空图/单节点图必须返回合法结构，不返回 `null`。

对 `agent-template` 的期望结果（可作为 B6 的 fixture）：主图节点
`__start__ / research / agent / tools / __end__`，`subgraphs.research` 含
`research:planner / research:searcher / research:summarizer` 三个节点。

---

## 6. SSE

端点：`POST /api/threads/:id/runs/stream`，`Content-Type: text/event-stream`。

帧格式：

```
event: updates
data: {"agent":{"messages":[...]}}

```

事件顺序：

```
metadata → (messages | updates | tasks | values | custom)* → (done | error)
```

| 事件 | data | 说明 |
|---|---|---|
| `metadata` | `{run_id, thread_id}` | 必发第一条 |
| `messages` | `[chunk, metadata]` | 透传 Aegra/Agent Protocol 消息块；请求用 `stream_mode=messages-tuple`，但 Aegra 发出的事件名实测为 `messages`（后端两种都兼容） |
| `updates` | `{<node_id>: <update>}` | 节点级状态更新；节点完成的权威信号；前端按 node_id 高亮 |
| `tasks` | `{id, name, ...}` | 节点开始/结束两类帧：开始含 `input`/`triggers`，结束含 `error`/`result`/`interrupts`（`error` 为 null 表示成功）；同一 `id` 出现两次 |
| `values` | 状态快照 / `__interrupt__` | HITL 中断 |
| `custom` | 工具/自定义事件 | 工具卡渲染 |
| `error` | `{code, message}` | 终止流 |
| `done` | `{run_id, status}` | 正常结束（v0.1 新增；替代靠连接关闭判断） |

### 6.1 Builder Chat SSE

`POST /api/builder/sessions/:id/messages/stream`：

| 事件 | data | 说明 |
|---|---|---|
| `metadata` | `{message_id, session_id}` | 第一条 |
| `text` | `{delta}` | 助手文本增量 |
| `tool` | `{name, status, input, output, title}` | OpenCode 工具调用（read/edit/shell…） |
| `usage` | `{cost, tokens}` | 单步 token/cost 累计 |
| `error` | `{code, message}` | 终止 |
| `done` | `{message_id, session_id, external_session_id, diff, files}` | 结束并回传本轮 diff |

`diff` 与 `GET /draft/diff` 结构一致：`{patch, files:[{path,status,additions,deletions}]}`。

约定：

- 心跳：空闲 > 15s 发 `: ping\n\n`；
- 断线重连：客户端带 `Last-Event-ID`，服务端回放同 run 未消费事件（Redis 开启时）；
- 节点高亮映射：`updates` 的 key 先精确匹配 `graph.nodes[].id`，不中则匹配 `id` 后缀（`research:planner` → `planner`），再不就按主图节点名匹配；
- 前端按 message id 聚合 `messages` 分片，不按到达顺序拼字符串。

---

## 7. 工具契约

`agent/tools.py` 必须导出：

```python
TOOLS = [order_lookup, logistics_query]
```

每个工具是 LangChain `@tool`，平台只读：

```python
{"name": t.name, "description": t.description, "args_schema": t.args_schema.model_json_schema()}
```

`POST /tools/test`：

```json
{"tool":"order_lookup","args":{"order_id":"123"}}
```

```json
{"ok":true,"result":{"order_id":"123","status":"shipped"},"latency_ms":320}
```

工具执行失败（参数不合法、工具抛错）返回 **200** + `{"ok":false,"error":"...","latency_ms":12}`；
只有镜像/容器/超时等基础设施失败才返回 `422 TOOL_ERROR` 错误信封。
工具在一次性容器里执行，不 import 进 API 进程。

---

## 8. 运行时（Aegra）

- Builder Runtime：Node sidecar（`services/builder`），通过 `opencode run --format json`
  操作 draft workspace；容器化时与 Control Plane 同网络、只挂载 workspace；
- 每个 `agent_version` 一个容器：`image = agent-builder/agent:<version_id>`，入口 `aegra serve`；
  （旧镜像 tag `builder-agent:<id>` 由 GC 迁移/清理，运行时不再新建旧命名）；
- `kind=draft`：独立 database `aegra_draft_<version_id[:8]>`，随版本销毁；
- `kind=prod`：`DATABASE_URL` 指向 `aegra`；
- 容器 env：`DATABASE_URL`、`REDIS_URL`、`PORT=2026`、`OTEL_TARGETS`、`LANGFUSE_*`；
- 模型 env：`LLM_PROVIDER`（ollama/deepseek/openai）、`LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY`；
  为兼容旧模板同时注入 `OLLAMA_*` 三个变量（值相同）；
- 健康检查：`GET /health`，就绪后 `runtime_instance.status=ready`；
- Control Plane 通过 `base_url` 调 Agent Protocol：`/assistants`、`/threads`、`/runs/stream`、`/runs/:id/cancel`；
- 图来源：构建期 `graph_snapshot` 为主；`GET /assistants/<id>/graph` 仅作一致性校验；
- 容器网络：Control Plane 能访问，**Builder 侧车不给 docker socket**，构建由独立 runner 执行；
- 空闲回收：prod 容器无活跃 Thread 时可停；draft 容器在版本被替代或超过 24h 后销毁；
- `make gc-runtime` 只保留「active release 且正在运行」的 prod 容器，其余删除并标记 stopped；
- 容器被删除后，下次 Run/Debug 会按镜像自动重建（checkpoint 在数据库里，不丢）。

### 8.1 Docker 资源命名与分组

Docker Desktop 只有一个层级的 Compose 分组，因此用「一个顶层项目 + 名称前缀」表达两层结构：

```text
agent-builder                     # com.docker.compose.project
├── project-running               # com.agent-builder.group=project-running
│   ├── agent-builder-project-postgres
│   ├── agent-builder-project-redis
│   └── ...（full profile: api / web / builder）
└── agents                        # com.agent-builder.group=agents
    ├── agent-builder-agents-prod-<version_id[:8]>
    └── agent-builder-agents-draft-<version_id[:8]>
```

| 资源 | 命名 | 分组 label |
|---|---|---|
| 平台服务 | `agent-builder-project-<component>` | `top=agent-builder`、`group=project-running`、`stack=infra` |
| Agent 版本镜像 | `agent-builder/agent:<version_id>` | `top=agent-builder`、`group=agents`、`stack=agent-image` |
| Agent 运行时容器 | `agent-builder-agents-{prod,draft}-<version_id[:8]>` | `top=agent-builder`、`group=agents`、`stack=agent` |

运行时容器额外 label：`component=aegra`、`managed-by=control-plane`、`agent-id`、`version-id`、`kind`；
并带 `com.docker.compose.project=agent-builder`，使 Docker Desktop 把它们并入顶层 `agent-builder` 分组。
Docker Desktop 本身只支持一层 Compose 分组，`project-running` / `agents` 用名称前缀表达；
`make ps` 负责展示两层树。旧命名（`builder-agent:*`、`builder-aegra-*`、`agent-builder-aegra-*`）由 GC 兼容清理。

查看：

镜像保留策略：

- `release` 引用的镜像全部保留（active + archived，回滚依赖镜像，不重建）；
- 每个 Agent 保留最新 `--keep-drafts` 个 draft 镜像（默认 1）；
- `thread_map` / `runtime_instance` 仍引用的镜像保留；
- 其余旧 draft 镜像由 `make images-gc` 清理。

```bash
make ps             # 树形：agent-builder > project-running / agents
make images         # Agent 版本镜像（一个版本一个 tag，用于回滚）
make images-gc-dry  # 预览
make images-gc      # 按策略清理旧 draft 镜像
```

---

## 9. 错误结构

```json
{"error":{"code":"BUILD_FAILED","message":"import graph failed","details":{},"request_id":"..."}}
```

| code | HTTP | 场景 |
|---|---|---|
| `VALIDATION_ERROR` | 400/422 | 参数、路径白名单、JSON 解析 |
| `UNAUTHORIZED` | 401 | token 缺失/错误 |
| `NOT_FOUND` | 404 | 资源不存在 |
| `CONFLICT` | 409 | slug 重复、无 active release、并发发布 |
| `PUBLISH_REQUIRES_VALIDATION` | 409 | 版本不是 `draft_validated` |
| `REQUIREMENT_NOT_CONFIRMED` | 409 | 需求未确认就 Build |
| `VERSION_IMMUTABLE` | 409 | 修改已构建/已发布版本 |
| `GRAPH_INVALID` | 422 | 图结构校验失败 |
| `BUILD_FAILED` | 422 | 构建/import 失败 |
| `RUNTIME_UNAVAILABLE` | 502 | Aegra 容器不可用 |
| `TOOL_ERROR` | 422 | 工具执行失败 |

---

## 10. 尚未冻结（不阻塞 Day 1）

- [ ] `zip` / `git` 代码来源的上传格式与鉴权；
- [ ] 分页 cursor 编码（当前建议 base64(created_at,id)）；
- [ ] 多用户 / 项目级权限（本期单租户）；
- [ ] 模型列表来源（写死枚举 vs 调 Ollama `/api/tags`）；
- [ ] SSE 断线回放的最小实现（Redis 开启后才完整）；
- [ ] 构建缓存与并发构建上限；
- [ ] 运行时容器资源限制（CPU/内存/PID）的具体数值；
- [ ] cost：按 `MODEL_INPUT_PRICE_PER_MTOK` / `MODEL_OUTPUT_PRICE_PER_MTOK` 估算，价格变动需手动改 env。

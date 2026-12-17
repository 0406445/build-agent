# TASKS

> 任务板。每个 agent 只做自己 ID 的任务；完成后勾选并写备注。  
> 契约：`docs/CONTRACTS.md`。规则：`AGENTS.md`。

---

## 0. 任务状态

| 状态 | 含义 |
|---|---|
| `todo` | 未开始 |
| `doing` | 进行中 |
| `blocked` | 等契约/依赖 |
| `review` | 待 Integration 验收 |
| `done` | 完成 |

> 同一文件同一时间只能一个 agent 改。

---

## 0.1 远程任务（my-work-space）

- UI：`http://117.72.31.12:6851/projects/agent-builder`
- CLI API：`http://117.72.31.12:6850`
- Project：`62` / `agent-builder`
- 任务状态：`待办 → 调研中 → 进行中 → 测试中 → 已完成 → 待验收 → 验收完成`

| 本地 ID | 远程 ID | 任务 |
|---|---|---|
| C1 | `agent-builder-308` | 契约总纲 |
| C2 | `agent-builder-309` | Graph/SSE/工具/运行时契约 |
| C3 | `agent-builder-310` | 草稿/发布/回滚状态机 |
| C4 | `agent-builder-311` | shared types |
| B1 | `agent-builder-312` | FastAPI/Postgres 骨架 |
| B2 | `agent-builder-313` | Project/Agent/Version CRUD |
| B3 | `agent-builder-314` | 代码来源 + 构建 + get_graph |
| B4 | `agent-builder-315` | Aegra 运行时 + thread/run/stream |
| B5 | `agent-builder-316` | 草稿/发布/回滚 |
| B6 | `agent-builder-317` | 工具/图校验 |
| B7 | `agent-builder-318` | Ollama/Secrets/Langfuse |
| B8 | `agent-builder-319` | Run 管理 + 后端测试 |
| F1 | `agent-builder-320` | Vite/React/AppShell |
| F2 | `agent-builder-321` | 项目/Agent 页面 |
| F3 | `agent-builder-322` | Builder Chat 三栏 |
| F4 | `agent-builder-323` | Builder 流式/构建状态/Diff |
| F5 | `agent-builder-324` | Graph/子图下钻 |
| F6 | `agent-builder-325` | 工具页 |
| F7 | `agent-builder-326` | Run Chat/SSE/高亮 |
| F8 | `agent-builder-327` | Versions/发布/回滚 |
| F9 | `agent-builder-328` | Runs/Trace/Settings |
| F10 | `agent-builder-329` | 空/错态/构建测试 |
| A1 | `agent-builder-330` | 模板结构 |
| A2 | `agent-builder-331` | 示例 Agent/tools |
| A3 | `agent-builder-332` | 子图/HITL |
| A4 | `agent-builder-333` | AGENTS.md + Skills |
| A5 | `agent-builder-334` | tests/smoke |
| I1 | `agent-builder-335` | 仓库骨架/compose |
| I2 | `agent-builder-336` | 第一条垂直切片 |
| I3 | `agent-builder-337` | CI/E2E/安全/验收 |
| K1 | `agent-builder-338` | 后端 CRUD 测试 |
| K2 | `agent-builder-339` | 草稿/发布/回滚测试 |
| K3 | `agent-builder-340` | 前端/E2E |
| K4 | `agent-builder-341` | fixtures/文档/回归 |

### 0.2 进展（2026-12-14）

**34 个任务全部到「待验收」**（308-341），无进行中/待办。

| 模块 | 远程 ID | 交付 |
|---|---|---|
| 契约 | 308-311 | CONTRACTS v0.1（D1-D16）、shared types |
| 后端 | 312-319 | 骨架、Agent 顶层 CRUD、构建+图、Aegra+SSE、发布回滚、工具、设置/密钥、runs、需求门禁、重试/cost |
| 前端 | 320-329 | 骨架、Agent 顶层列表、Builder（真实 OpenCode）、Graph、Tools、Run Chat、Versions、Runs/Settings |
| 模板 | 330-334 | 结构、示例、子图+HITL、AGENTS.md+Skills、cases+smoke |
| 集成 | 335-337 | 骨架/compose、垂直切片 E2E、CI/安全/验收 |
| Kiro | 338-341 | 31+8 个 pytest、fixtures/回归、Playwright E2E |

**最终回归**：

```bash
bash tests/scripts/regression.sh          # pytest 39 + web build + graph
cd tests/e2e && npx playwright test       # 3 passed
cd apps/api && uv run python ../../scripts/e2e_smoke.py   # PASSED
```

**已知缺口（不阻塞验收）**：

- 需求卡已持久化并有服务端 Build 门禁；但需求内容仍由用户手填，没有自动生成/AI 引导。
- Run 重试=同 thread 重发最后一条 user 消息（复用 message id）；没有 checkpoint 级 fork。
- cost 为按 env 价目估算，不随模型价目自动更新。
- 鉴权只有单租户可选 token，没有多用户/RBAC。
- CI workflow 已写但未在 GitHub 远端执行。
- HITL interrupt 只在 `agent_hitl` 图；真实 `agent` 图没有审批节点。
- Aegra 容器在 compose 网络下的路径已支持（`AEGRA_DOCKER_NETWORK`），但未在纯容器环境完整回归。

> 本机端口：API 7101、Web 7100、Builder 7102、Postgres 7103、Redis 7104、Aegra 7105。

### 领取规则

1. `MWS_PROJECT_ID=62 mws candidates --json`
2. 选一个 **与自己角色匹配、依赖已满足** 的任务；
3. `mws show <id> --json` 看范围；
4. `mws status <id> 调研中`；
5. 开始前 `workpad upsert` 写计划/验收；
6. `进行中 → 测试中 → 已完成 → 待验收`；
7. **一次只做一个任务，不超出任务范围**；
8. 不抢别人正在做的任务。

---

## 1. Contract Agent

| ID | 任务 | 依赖 | 验收 |
|---|---|---|---|
| C1 | `docs/CONTRACTS.md`：API endpoint/请求/响应 | — | 所有页面/后端能按它写 |
| C2 | DB 表：project/agent/draft/agent_version/build/release/runtime_instance/thread/run | C1 | 字段/状态/索引明确 |
| C3 | 共享类型 `packages/shared/types.ts` | C1/C2 | 前端 TS 类型可编译 |
| C4 | Graph JSON 结构（nodes/edges/conditional/subgraphs） | C1 | 前端能渲染 |
| C5 | 草稿/发布/回滚状态机 | C2 | 状态/不变量明确 |
| C6 | 运行时契约：Aegra thread/run/stream/graph | C1 | 后端/前端能对接 |
| C7 | 工具契约：`TOOLS`/MCP/tool_test | C1 | 工具页/后端能对接 |
| C8 | 错误码/状态码 | C1 | 统一错误结构 |

**Day 1 必须完成：C1-C5。**

---

## 2. Backend Agent

| ID | 任务 | 依赖 | 验收 |
|---|---|---|---|
| B1 | FastAPI 骨架：config/db/logging/health | C1 | `/health` 可用 |
| B2 | SQLAlchemy models + Alembic | C2 | migrate 成功 |
| B3 | Project/Agent/Version CRUD | B2 | API 测试通过 |
| B4 | 代码来源（本地/ZIP 选一）+ 存储 | C1 | 能上传/读取代码 |
| B5 | Docker 构建服务：build/logs/image_digest | B4 | 构建成功/失败可见 |
| B6 | `import graph` + `get_graph(xray=True).to_json()` | B5 | graph_snapshot 正确 |
| B7 | Aegra runtime manager：start/stop/health/base_url | B5 | 容器启停/健康检查 |
| B8 | assistant/thread/run/stream 对接 | B7/C6 | 能跑一条消息 |
| B9 | FastAPI SSE 代理 | B8 | 前端能收流 |
| B10 | 草稿/发布/回滚（draft/release/active） | B3/B7 | Build 不影响 Run Chat |
| B11 | 工具 `list_tools` / `tool_test` | C7 | 工具列表/测试 |
| B12 | `graph_validate`（子图/schema/边） | C4 | 非法图报错 |
| B13 | Ollama Provider/模型/Key/测试 | C1 | 模型列表/测试连接 |
| B14 | Langfuse OTel + trace_id | B8 | 深链 |
| B15 | Run 列表/详情/取消/重试 | B8 | API 完整 |
| B16 | 后端测试（pytest） | B1-B15 | 覆盖核心路径 |

**第一条垂直切片必须：B1-B10。**

---

## 3. Frontend Agent

| ID | 任务 | 依赖 | 验收 |
|---|---|---|---|
| F1 | Vite/React/TS/Router/Tailwind/shadcn 骨架 | C3 | 能启动/路由 |
| F2 | AppShell/Sidebar/Topbar | F1 | 页面切换 |
| F3 | 项目/Agent 列表/新建 Agent | C1/F2 | 创建/列表 |
| F4 | Builder Chat 三栏：Chat/需求卡/设计卡/验证卡 | C1/F3 | 能展示/交互 |
| F5 | Builder Chat 流式 + 工具调用 + diff | F4/C6 | SSE 可用 |
| F6 | Build 状态/日志/验证状态条 | F5/B5 | Build/Graph/Runtime/Smoke |
| F7 | Graph 静态图（React Flow） | C4/B6 | 节点/边/条件/布局 |
| F8 | 子图下钻/面包屑/展开全部 | F7 | 主图/子图 |
| F9 | 运行态节点/子图高亮 + 时间线 | F7/B9 | 当前/完成/失败 |
| F10 | Tools 页：列表/schema/测试 | C7/B11 | 工具测试 |
| F11 | Run Chat：SSE/工具卡/停止/重试 | F7/B9 | 流式/高亮 |
| F12 | Versions：Drafts/Published/发布/回滚 | C5/B10 | 草稿/发布区分 |
| F13 | Runs/Run 详情/Trace 深链 | B15/B14 | 列表/详情 |
| F14 | Settings：模型/密钥 | B13 | 测试连接/掩码 |
| F15 | 空/错/加载/断线 | F1-F14 | 状态完整 |
| F16 | 前端测试/构建 | F1-F15 | `npm run build` 通过 |

**Day 1 必须完成：F1-F3 骨架。**

---

## 4. Agent Template Agent

| ID | 任务 | 依赖 | 验收 |
|---|---|---|---|
| A1 | `agent-template/` 结构 + `langgraph.json` | C4 | 可 import |
| A2 | 示例 Agent：订单/物流 + tools | A1 | 能跑 |
| A3 | 子图示例（research/writer 或 order/logistics） | A2 | `xray` 可见 |
| A4 | HITL 示例（可选） | A2 | interrupt/resume |
| A5 | `tools.py:TOOLS` 约定 + schema | C7 | `list_tools` 可用 |
| A6 | `AGENTS.md`（模板内） | A1 | 规则清楚 |
| A7 | Skills：create/add-tool/add-mcp/add-rag/add-hitl/create-subgraph/split-graph/debug/test/publish | A6 | 每个可执行 |
| A8 | `tests/cases.json` + smoke | A2 | build/get_graph/run_test |
| A9 | 示例图快照/Mermaid | A2 | 前端可渲染 |
| A10 | 模板文档 | A1-A9 | 新 Agent 可用 |

**第一条垂直切片必须：A1-A3、A5、A6、A8。**

---

## 5. Integration Agent（主）

| ID | 任务 | 依赖 | 验收 |
|---|---|---|---|
| I1 | 仓库骨架/目录/`infra/compose` | — | 能启动空服务 |
| I2 | 契约评审 | C1-C8 | 无歧义 |
| I3 | 分派/协调/提交 | 全体 | 每日 commit |
| I4 | 第一条垂直切片 | B/F/A | 创建→Build→图→Run→Publish→Rollback |
| I5 | CI：lint/type/unit/build/e2e | I1 | 全绿 |
| I6 | 安全：secrets/容器/网络 | B/F | 无明文密钥 |
| I7 | 草稿/发布/回滚验收 | B10/F12 | 不影响 Run Chat |
| I8 | 最终验收/发布说明 | 全体 | README 更新 |

---

## 6. Kiro（另一台电脑）

> 独立 clone；只改 `tests/`、`fixtures/`、`docs/`；不改业务目录。

| ID | 任务 | 依赖 | 验收 |
|---|---|---|---|
| K1 | 后端 CRUD pytest | C1/B3 | `pytest` 通过 |
| K2 | 草稿/发布/回滚状态机测试 | C5/B10 | 状态正确 |
| K3 | Graph JSON fixtures | C4 | 前端可用 |
| K4 | 前端组件测试 | F1-F10 | `npm test` |
| K5 | Playwright 垂直切片 E2E | F/B | 创建→Build→图→Run→Publish→Rollback |
| K6 | SSE mock/重连测试 | C6 | 断线恢复 |
| K7 | 文档/README/示例 | — | 可读 |
| K8 | 回归/冒烟脚本 | K1-K7 | 可重复 |

任务格式：

```text
ID: K1
范围: tests/api/test_projects.py
禁止: apps/api, apps/web, services
验收: pytest tests/api/test_projects.py
```

---

## 7. Day 计划

### Day 1（12-14）

- Contract：C1-C5
- Backend：B1-B2
- Frontend：F1-F2
- Agent Template：A1-A2
- Integration：I1
- Kiro：读 README/AGENTS，等契约后接 K3

### Day 2

- Backend：B3-B6
- Frontend：F3-F4
- Agent Template：A3/A5/A6
- Integration：I2/I3

### Day 3

- Backend：B7-B10
- Frontend：F5-F7
- Agent Template：A8
- Integration：I4 第一条切片

### Day 4-5

- Backend：B11-B15
- Frontend：F8-F13
- Agent Template：A7/A9/A10
- Kiro：K1/K2/K4/K5
- Integration：I5-I7

### Week 2+

- 需求引导/门禁；
- 运行验证；
- 工具/子图；
- 安全/性能；
- 验收。

---

## 8. 每日同步

- 早上：Integration 确认今日任务/契约；
- 中午：检查 blocked；
- 晚上：勾任务/commit/测试；
- 契约变更：广播；
- 不改别人目录。

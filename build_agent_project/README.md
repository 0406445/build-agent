# Agent Builder

> 状态：规划完成，**2026-12-14 开工**。  
> 目标：**Builder Chat 写 LangGraph 代码 → Aegra 运行 → 只读流程图 → Run Chat → Trace → 草稿/发布/回滚。**  
> 约束：单租户、自用、开源、Single Agent、Ollama Cloud 优先。

---

## 0. 明天开工先读这里

阅读顺序：

1. `README.md`（本文）
2. `AGENTS.md`（所有 agent 的工作规则）
3. `docs/CONTRACTS.md`（接口/DB/类型/状态机）
4. `docs/TASKS.md`（每个 agent 的任务清单）

**重要：不使用 worktree。**  
所有本机 agent 共用当前工作目录，靠 **目录/文件所有权** 避免冲突；同一文件同一时间只能一个 agent 改。

> 另一台电脑（Kiro）：独立 clone，只改 `tests/`、`fixtures/`、`docs/`，不要改业务目录。

### 0.1 当前进度（2026-12-14）

| 项 | 状态 | 证据 |
|---|---|---|
| 契约 v0.1 | ✅ | `docs/CONTRACTS.md` D1-D16 + shared types；Agent 为顶层实体 |
| 后端（312-319） | ✅ | CRUD / 构建+图 / Aegra+SSE / 发布回滚 / 工具 / 设置 / runs |
| 前端（320-329） | ✅ | 项目、Builder、Graph、Tools、Run Chat、Versions、Runs、Settings |
| 模板（330-334） | ✅ | agent + agent_hitl、10 Skills、cases + smoke |
| 集成 / CI | ✅ | `e2e_smoke.py`、GitHub Actions、`docs/SECURITY.md` |
| 测试 | ✅ | pytest 39、Playwright 3、模板 smoke 3+2skip |
| 信息架构 | ✅ | Agent 是顶层实体；Project 层已移除 |
| Agent 工作区 | ✅ | 新建时自动初始化：`agent/` + 配置 + `AGENTS.md` + `design.json`；删除 Agent 会释放镜像/容器/草稿库/工作区 |
| 设计卡 | ✅ | 场景/流程/实现映射从 `GET /design` 展示；问题可展开全部 |
| Builder Chat | ✅ | 需求未确认先追问、不改代码；生成中切换页面不丢进度；工具调用默认折叠为「工具调用 N 次」 |
| 草稿调试 | ✅ | Builder 顶栏「调试」：直接试跑最近一次 Build，不发布，显示节点顺序；支持 HITL 审批与恢复 |
| Builder 自测 | ✅ | 用户说「你自己测一下」→ Builder 同步草稿、Build、真实跑一条消息，调试抽屉自动打开 |
| 文件/文件夹对话 | ✅ | Builder Chat 和 Run Chat 都可附加文件或整个文件夹；文本内容注入对话，文件路径提供给 Agent |
| 验收测试 | ✅ | 用户填用例 → 逐条跑 → 按用户 expect 判定 → 报告回写 Chat |
| 运行资源 | ✅ | Agent 级内存/CPU/并发/空闲回收，页面可配，下次启动生效 |
| 施工日志 | ✅ | 每轮记录阶段/上次交接/下一步，显示在 Chat 顶部 |
| 全量回归 | ✅ | pytest 38 + Playwright 3 + E2E + compose build |

**容器生命周期**：Build 只产镜像；Run/Debug 才会按「版本 + kind」起容器；
`make gc-runtime` 只保留 active release 的 prod 容器，其余删除，下次运行自动重建。

**Docker 资源分组**：Docker Desktop 里统一收在顶层 `agent-builder` 下，用名称前缀分成两组：

```text
agent-builder
├── project-running                  # 平台自己的服务
│   ├── agent-builder-project-postgres
│   ├── agent-builder-project-redis
│   └── ...（full profile: api / web / builder）
└── agents                           # Builder 产出的所有 Agent
    ├── agent-builder-agents-prod-<version[:8]>
    └── agent-builder-agents-draft-<version[:8]>
```

- labels：`com.agent-builder.top=agent-builder`、`com.agent-builder.group=project-running|agents`，
  运行时另有 `agent-id`、`version-id`、`kind`。
- 运行时容器带 `com.docker.compose.project=agent-builder`，因此 Docker Desktop 会把它们
  并进同一个 `agent-builder` 分组；组内再用 `project-running-*` / `agents-*` 前缀区分。
- 镜像：`agent-builder/agent:<version_id>`，所有 Agent 版本都在同一个镜像组里，便于回滚。
- 旧命名（`builder-*`、`agent-builder-aegra-*`）由 GC 兼容清理。
- Docker Desktop 只支持一层 Compose 分组（`agent-builder`），所以 `project-running` 与
  `agents` 用容器名前缀区分；`make ps` 会按两层树展示。

**镜像保留策略**（`make images-gc`）：

- 保留所有 release 引用的镜像（active + archived，保证回滚）；
- 每个 Agent 只保留最新 1 个 draft 镜像（Builder 调试）；
- 仍被 thread / runtime 引用的镜像一律保留；
- 其余旧 draft 镜像删除。

```bash
make ps             # 树形查看 agent-builder > project-running / agents
make images         # Agent 版本镜像
make images-gc-dry  # 预览要清理的旧 draft 镜像
make images-gc      # 按保留策略清理
make gc             # 清理无主镜像/容器
make gc-runtime
```

**本机端口约定**（默认，均可用环境变量覆盖）：

| 服务 | 端口 | 说明 |
|---|---|---|
| Web (Vite) | 7100 | `make web-dev` |
| API | 7101 | `make api-dev` |
| Postgres | 7103 | 容器内 5432；避开本机自带 Postgres |
| Redis | 7104 | |
| Builder | 7102 | `make builder-dev` |
| Aegra (dev) | 7105 | `services/runtime`；运行容器内部仍 2026 |

---

## 1. 一句话架构

```text
Builder Chat（需求/设计/验证 + Chat）
  → Builder Runtime（OpenCode SDK + sandbox workspace + Skills）
  → 平台工具：build / get_graph / run_test / publish
  → 草稿版本（draft）

用户 LangGraph 代码
  → Docker 构建（代码 + 依赖 + Aegra）
  → Aegra（threads/runs/streaming/checkpoint/HITL）
  → get_graph(xray=True).to_json()
  → React Flow 只读图（主图/子图下钻）
  → Run Chat + SSE 节点高亮
  → Langfuse Trace

Build = 草稿；Publish = 发布；发布版本不可变；可回滚。
```

---

## 2. 技术栈

| 层 | 选型 |
|---|---|
| 前端 | Vite + React + TypeScript + React Router |
| UI | Tailwind + shadcn/ui |
| 图 | React Flow + dagre/elkjs |
| Chat | assistant-ui / AI Elements |
| 后端 | FastAPI + SQLAlchemy + Alembic |
| 运行时 | Aegra（必须） |
| Builder Runtime | Node sidecar + OpenCode SDK |
| 模型 | Ollama Cloud |
| Trace | Langfuse |
| DB | PostgreSQL |
| 队列 | Redis |
| 部署 | Docker Compose |

**不用 Next.js、不用 Langflow、不用 GraphSpec、不做可视化拖拽编辑。**

---

## 3. 目标目录

> 开工第一天由 Backend/Contract Agent 创建骨架。

```text
build_agent_project/
  README.md
  AGENTS.md
  docs/
    CONTRACTS.md
    TASKS.md
  apps/
    web/                 # Vite + React
    api/                 # FastAPI
  services/
    builder/             # Node sidecar + OpenCode SDK
    runtime/             # Aegra config / runner
  agent-template-min/    # 新建 Agent 的最小运行时模板
  builder-assets/        # Builder 的 AGENTS.md + Skills（不进 Agent 工作区）
  offline/               # 本地 CLI + Skill：init/check/pack/push（见 offline/README.md）
  agent-template/        # 完整示例模板（展示用）
  packages/
    shared/              # 共享类型
  tests/                 # 测试/fixtures（Kiro 主要区域）
  infra/
    compose/
```

---

## 4. Agent 分工

| Agent | 负责目录 | 核心任务 |
|---|---|---|
| **Contract Agent** | `docs/contracts/`、`packages/shared/` | API/DB/类型/Graph/草稿发布状态机 |
| **Backend Agent** | `apps/api/`、`services/` | FastAPI、Aegra、构建、草稿/发布/回滚、SSE |
| **Frontend Agent** | `apps/web/` | Builder Chat、Graph、Run Chat、Tools、Versions、Runs |
| **Agent Template Agent** | `agent-template/`、`skills/`、`AGENTS.md` | LangGraph 模板、工具、子图、Skills |
| **Integration Agent（主）** | 全仓库 | 契约、集成、提交、CI、验收 |
| **Kiro（另一台电脑）** | `tests/`、`fixtures/`、`docs/` | 单元/E2E/fixtures/简单任务 |

详细任务见 `docs/TASKS.md`。

---

## 4.1 任务平台（明天开工用）

- UI：`http://117.72.31.12:6851/projects/agent-builder`
- CLI API：`http://117.72.31.12:6850`
- Project：`62` / `agent-builder`
- 任务已发布：`agent-builder-308` ~ `agent-builder-341`（34 个）

### Agent 领取任务

```bash
export MWS_BASE_URL=http://117.72.31.12:6850
export MWS_PROJECT_ID=62
mws doctor
mws candidates --json
mws show agent-builder-308 --json
mws status agent-builder-308 "调研中"
```

规则：

1. **一次只领取一个任务**；
2. 只做该任务描述的范围；
3. 开始前写 `workpad`；
4. 完成/测试后流转状态；
5. **不能做超出任务的功能**；
6. 不抢别人正在做的任务；
7. 阻塞时在 workpad 写清楚，等 Integration。

状态：

```text
待办 → 调研中 → 进行中 → 测试中 → 已完成 → 待验收 → 验收完成
```

---

## 5. 执行顺序

### Day 1（2026-12-14）：契约 + 骨架

1. Contract Agent：写 `docs/CONTRACTS.md`、shared types；
2. Backend Agent：FastAPI/Postgres/Alembic 骨架；
3. Frontend Agent：Vite/React/Router/AppShell 骨架；
4. Agent Template Agent：`agent-template/` 最小可运行；
5. Integration：建 `docker-compose` 骨架、跑通空服务。

**Day 1 结束标准：**

- 三个目录能启动/构建；
- 契约文件有第一版；
- `docs/TASKS.md` 的 Day 1 任务勾掉。

### Day 2-3：第一条垂直切片

1. 创建一个 Agent；
2. 用模板构建草稿；
3. `get_graph()` 出图；
4. Builder sandbox 冒烟；
5. 发布（Publish）；
6. Run Chat 跑一条消息；
7. 回滚。

**目标：** 一条真实链路端到端跑通。

### Day 4-5：页面/工具/图

- Builder Chat 三栏；
- Graph 主图/子图下钻；
- Tools 页；
- Run Chat SSE + 节点高亮；
- Versions Drafts/Published；
- Runs/Run 详情/Trace。

### Week 2-6：补全/加固

- 需求引导/审核/闭环门禁；
- 草稿/发布/回滚完善；
- 运行验证环境；
- 工具/MCP/子图；
- 安全/资源限制；
- E2E/回归；
- 发布验收。

---

## 6. 共享工作区规则（不用 worktree）

1. 所有人/agent 共用当前目录；
2. **不创建 worktree、不切分支**（统一当前分支）；
3. 只改自己负责的目录；
4. 同一文件不能两个 agent 同时改；
5. 契约变更只由 Contract/Integration 做；
6. Integration 每阶段 commit；
7. 每天至少一次构建/测试；
8. 跨目录改动先说明。

> 需要改别人文件时：先发消息/任务，等对方完成或由 Integration 串行安排。

---

## 7. Kiro（另一台电脑）

独立 clone 本仓库，只做：

- pytest / 单元测试；
- Playwright E2E；
- fixtures / mock / seed；
- API client 类型生成（按契约）；
- 文档/注释；
- lint/format；
- 构建/清理脚本。

不改：

- `apps/api/` 业务；
- `apps/web/` 业务；
- `services/`；
- `agent-template/` 核心；
- `docs/contracts/`。

任务格式：

```text
分支/任务：test/...
范围：只改 tests/ 或 docs/
目标：...
验收命令：...
禁止：...
```

---

## 8. 草稿 / 发布 / 回滚

- **Build = 草稿**，不影响 Run Chat；
- 草稿在 sandbox Aegra 验证；
- **Publish = 发布**，人工确认后切生产；
- 发布版本不可变；
- **Rollback = 切回旧 release**，不重建；
- Run Chat 只用 published 版本；
- Thread/Run 绑定创建时版本。

详见 `docs/CONTRACTS.md` 和 [`../调研/agent-builder/一期/12-草稿与发布.md`](../调研/agent-builder/一期/12-草稿与发布.md)。

---

## 9. 第一个里程碑验收

| # | 验收 | 状态 | 证据 |
|---|---|---|---|
| 1 | 创建 Agent | ✅ | `POST /agents`（顶层，无 Project 层）事务建 draft + version#1 |
| 2 | Builder Chat | ✅ | 真实 OpenCode 会话：流式文本 + 工具卡 + Code/Diff + 多轮历史 |
| 3 | Build | ✅ | Docker 构建 + `image_digest` + 图提取，不影响 active release |
| 4 | Graph | ✅ | 构建期自动生成业务节点名/分支条件（代码显式 > 自动 > 兜底） |
| 5 | 运行验证 | ✅ | Aegra 容器按需启动；HITL 图流式通过（真实 agent 需 `OLLAMA_API_KEY`） |
| 6 | Publish | ✅ | 仅 `draft_validated` 可发布，active 唯一 |
| 7 | Run Chat | ✅ | SSE 流式 + 消息聚合 + 节点高亮 + interrupt/resume + 停止 |
| 8 | Rollback | ✅ | 只切 active release，不重建 |
| 9 | Trace | ✅ | `GET /runs/:id/trace`；配置 `LANGFUSE_BASE_URL` 后生成深链 |

一键回归：

```bash
cd apps/api && uv run python ../../scripts/e2e_smoke.py
```

---

## 10. 快速开始（骨架建好后）

```bash
# 一键启动本机开发环境（推荐）
cd build_agent_project
./dev.sh           # 前台常驻：启动全部服务并实时输出 [api]/[builder]/[web] 日志，Ctrl+C 停止
./dev.sh up -d     # 后台启动（日志写入 .dev/*.log）
./dev.sh status    # 查看状态
./dev.sh logs api  # 跟踪日志（api / builder / web）
./dev.sh down      # 停止应用（数据库保留）

# 工作区存储：
#   ~/.agent-builder/workspaces（默认，可用 AGENT_WORKSPACES_DIR 改）
#   Docker volume agent-builder_workspaces 通过 bind driver 映射到同一目录，
#   因此本机 dev.sh 与 Docker Compose 容器模式共用同一份 Agent 工作区数据，
#   工作区也不会再出现在源码目录里。

# 或者手动
# 0. 一键准备（根目录）
make env          # cp .env.example .env
make db-up        # postgres(5433) + redis(6379)

# 1. 后端（8010）
make api-install
make api-migrate
make api-dev      # http://localhost:7101/health

# 2. 前端（5173）
make web-install
make web-dev

# 3. 模板自检（不需要 key）
make template-check

# 4. 最小检查
make check
```

```bash
# 手动等价命令
cd apps/api && uv sync && uv run alembic upgrade head
cd apps/api && uv run uvicorn app.main:app --reload --port 7101
cd apps/web && npm install && npm run dev
```

> 具体命令以 Day 1 骨架为准；不要等所有东西齐了才跑。

---

## 11. 研究文档

> 调研文档已统一归档到仓库根目录 `调研/agent-builder/`，不再放在本项目内。

- [`../调研/agent-builder/README.md`](../调研/agent-builder/README.md) — 调研总纲
- [`../调研/agent-builder/一期/README.md`](../调研/agent-builder/一期/README.md) — 一期总览
- `../调研/agent-builder/一期/02-架构方案.md`
- `../调研/agent-builder/一期/03-实施计划.md`
- `../调研/agent-builder/一期/06-前端页面规划.md`
- `../调研/agent-builder/一期/08-BuilderChat设计.md`
- `../调研/agent-builder/一期/09-工具与图的拆分.md`
- `../调研/agent-builder/一期/10-运行验证环境.md`
- `../调研/agent-builder/一期/11-Builder流程与需求引导.md`
- `../调研/agent-builder/一期/12-草稿与发布.md`
- `../调研/agent-builder/一期/13-并行开发与分工.md`

---

## 12. 明天第一件事

> 打开 `docs/CONTRACTS.md`，由 Contract/Integration 先写第一版契约；  
> 其他 agent 先建目录骨架，**不要写业务代码**，等契约确认后再并行。

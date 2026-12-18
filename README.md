# build-agent

> 自用 / 开源的 **Agent 构建 + RAG 工作台** monorepo。
>
> 包含两个核心项目：**Agent Builder**（可视化构建、调试、发布 LangGraph Agent）与 **RAG Studio**（文档 → 知识库 → 检索 / 评测 → RAG Agent）。

## 项目一览

| 目录                                                      | 项目 | 作用 | 技术栈 | 默认端口 |
|---------------------------------------------------------|---|---|---|---|
| [`build_agent_project/`](build_agent_project/README.md) | **Agent Builder** | Builder Chat 写 LangGraph 代码 → Docker 构建 → Aegra 运行 → 只读流程图 → Run Chat / Trace → 草稿 / 发布 / 回滚 | FastAPI · PostgreSQL · Redis · Aegra · Vite/React · OpenCode SDK | Web 7100 / API 7101 / Builder 7102 |
| [`build_rag_project/`](build_rag_project/README.md)     | **RAG Studio** | 上传 → 清洗 → 切片 → 标注 → 多引擎索引 → 召回测试 → 评测 → 发布 RAG Agent | FastAPI · PostgreSQL(pgvector) · Redis · Vite/React · OpenCode SDK | Web 7200 / API 7201 / Build Agent 7202 |
| [`调研/`](调研/)                                          | 统一调研归档 | Agent Builder 一期/二期/历史设计决策 + 生产级 Agent 架构推文图解 | Markdown · JPEG | — |
| [`resume/`](resume/黄友霖-简历.md)                         | 作者求职简历 | 公开版简历（PDF / HTML / Markdown，联系方式已脱敏） | — | — |

两个核心项目端口段互不冲突：Agent Builder 使用 `71xx`，RAG Studio 使用 `72xx`，可以同时启动。

## 界面预览

> 截图更新于 2026-12-18，均为主机浏览器 1440×900 @2x（2880×1800）暗色主题实际运行画面。Agent Builder 的 Builder 页为改版后的「左侧 Chat + 右侧多面板（流程图 / 工具 / 版本）」布局。

### Agent Builder

| Agents | Builder Chat |
|---|---|
| ![Agent Builder · Agents](docs/screenshots/agent-builder-agents.png) | ![Agent Builder · Builder Chat](docs/screenshots/agent-builder-builder.png) |

| 只读流程图 | 工具与运行 |
|---|---|
| ![Agent Builder · Graph](docs/screenshots/agent-builder-graph.png) | ![Agent Builder · Tools](docs/screenshots/agent-builder-tools.png) |

| 版本 / 发布 / 回滚 | 运行记录 |
|---|---|
| ![Agent Builder · Versions](docs/screenshots/agent-builder-versions.png) | ![Agent Builder · Runs](docs/screenshots/agent-builder-runs.png) |

### RAG Studio

| 知识库工作台 | 文档 / 切片 / 标注 |
|---|---|
| ![RAG Studio · KBs](docs/screenshots/rag-studio-kbs.png) | ![RAG Studio · KB Detail](docs/screenshots/rag-studio-kb-detail.png) |

| 召回测试 | Build 向导 |
|---|---|
| ![RAG Studio · Retrieval](docs/screenshots/rag-studio-retrieval.png) | ![RAG Studio · Build](docs/screenshots/rag-studio-build.png) |

## 核心能力

### Agent Builder

- **Builder Chat**：真实 OpenCode 会话，需求未确认先追问，工具调用默认折叠；支持文件 / 文件夹附件。
- **Build = 草稿**：Docker 构建用户 LangGraph 代码，自动提取 `get_graph(xray=True)` 流程图；不影响生产版本。
- **运行与调试**：Aegra 运行时按需启动；草稿调试、HITL 审批 / 恢复、Run Chat SSE 节点高亮。Builder 右侧为多面板工作区（Graph / Tools / Versions + 调试抽屉），调试抽屉支持 SSE 帧时间线与自测回放。
- **Trace / 成本**：Run 详情记录 Token 与按价目估算的成本；`GET /runs/:id/trace` 返回 Langfuse 深链（**当前仅拼 URL，尚未接入 OTel/Langfuse SDK 上报链路数据**）。
- **Publish / Rollback**：发布版本不可变，active release 唯一；回滚只切版本，不重建。
- **自测与验收**：用户说「你自己测一下」可自动同步草稿、Build 并真实跑一条消息；支持用例逐条验收。
- **资源治理**：Agent 级内存 / CPU / 并发 / 空闲回收；镜像按 release / thread / runtime 引用保留，GC 只清理无主资源。
- **离线开发套件**：`agentctl-local` 支持 `init / check / pack / push`，本地写对、检查通过再上传草稿工作区。

### RAG Studio

- **RAG Studio 工作台**：知识库是数据边界；上传、解析清洗、切片、标注、召回测试、评测在库内完成。
- **多引擎检索**：pgvector / pg_bm25 / Elasticsearch / SAG2 / PageIndex / GraphRAG，多引擎加权 RRF 融合，可配 rewrite / multi-query / rerank / min_score 校准。
- **Build 向导**：9 步建库流程（提交文件 → 处理 → 检查切片 → 标注 → 引擎 → 召回 → 评测 → 发布 Agent → 验收问答），Build Chat 通过 `ragctl` 受控执行。
- **本地优先知识库**：`ragctl-local` 支持离线 `init / add / build / search / ask`，`push` 可将本地 bundle 推送到服务器。
- **Agent 对外门面**：发布 RAG Agent、API Key、配额、引用回答、历史与流式输出。
- **评测 / 观测**：RAGAS + Langfuse Trace、召回率 / MRR / nDCG 指标。

## 完成度与缺口

> 依据 `调研/生产级AI-Agent架构/readme.md` 的「生产级 Agent 平台」蓝图逐项核对代码后的结论，更新于 2026-12-18。区分两类：**范围选择**（单租户自用，刻意不做）与**待补缺口**（一期范围内尚未做到位）。

### Agent Builder · 已完成

- Agent 顶层实体 CRUD、草稿 / 发布 / 回滚状态机（version 不可变、active 唯一、回滚不重建）。
- Docker 构建 + `get_graph(xray=True)` 图提取 + React Flow 只读展示（主图 / 子图下钻）。
- Aegra 运行时按需编排容器，thread / run / SSE 流式、节点高亮、interrupt / resume。
- Builder Chat 真实 OpenCode 会话（流式 / 工具卡 / Code-Diff / 多轮）、需求门禁、自测、用例验收。
- Tools 列表 / 参数测试、图校验、Ollama Provider / 密钥 / 设置。
- Run 列表 / 详情 / 取消 / 重试、Token 统计与按价目估算的成本。
- 资源治理：Agent 级内存 / CPU / 并发 / 空闲回收、镜像 GC。
- 调试多面板工作区：左侧 Chat + 右侧 Graph / Tools / Versions + 调试抽屉（SSE 帧时间线、自测回放）。
- 离线套件 `agentctl-local`（init / check / pack / push）、CI workflow、E2E smoke、pytest。

### Agent Builder · 未完成 / 部分完成

**待补缺口（建议优先）**

| 项 | 现状 |
|---|---|
| Trace 链路上报 | `GET /runs/:id/trace` 仅拼 Langfuse 深链；无 SDK / OTel 依赖、`OTEL_TARGETS` 为空，执行数据未上报 |
| 工具沙箱 | 仅容器级 `--memory/--cpus/--pids-limit`；无非 root、只读 FS、`cap-drop`、网络白名单、密钥隔离 |
| 真实 Agent 审批 | interrupt / resume 只在 `agent_hitl` 示例图，默认 `agent` 图无审批节点；无通知 / 审批界面 / 独立审计日志 |
| 工具调用流水线 | 无参数 schema 校验 / 权限检查 / 策略管控 / PII 过滤 |
| 幂等与恢复 | 无 `idempotency_key`；retry 仅重发最后一条 user 消息，无 checkpoint fork / 从中间步骤恢复 |
| 故障处理 | 无退避重试策略、故障转移、DLQ、WAL / 事件溯源 |
| 预算与终止 | 有 token 统计与成本估算，无步数 / token / 金额硬性终止 |
| 上下文裁剪 | 无按 token 预算动态裁剪历史 / 工具输出 |
| 需求引导 | 需求卡由用户手填，无 AI 自动生成 / 引导 |
| 工程收尾 | CI 已写但未在 GitHub 远端执行；Aegra 纯容器环境未完整回归；成本按 env 价目估算不自动更新 |

**范围选择（刻意不做，非缺陷）**：多租户 / RBAC / 限流（单租户自用）、移动端 / SDK、多 Agent Supervisor / Handoff（二期规划）、平台级知识库与高级 RAG（由 RAG Studio 承担）。

> RAG Studio 的能力与状态见 [`build_rag_project/README.md`](build_rag_project/README.md)。

## 典型链路

```mermaid
flowchart LR
  subgraph RAG["RAG Studio · build_rag_project"]
    D[文档 / 清洗 / 切片] --> L[标注 / 引擎 / 召回测试 / 评测]
    L --> RA[RAG Agent API]
  end

  subgraph AB["Agent Builder · build_agent_project"]
    BC[Builder Chat] --> B[Build 草稿 / 图提取]
    B --> RT[Aegra 运行时 / Run Chat / Trace 深链]
    RT --> P[Publish / Rollback]
  end

  RA -- "HTTP: rag_search / rag_ask" --> RT
  RT --> G[运行中的 Agent 实例<br/>Builder 生成的业务 Agent]
```

- Agent Builder 产出可直接运行的 LangGraph Agent（单 Agent、Aegra 运行时、Docker 镜像按版本管理）。
- RAG Studio 提供知识库工作台与 RAG Agent API；Agent 通过工具/HTTP 对接知识库检索与问答。
- 生成出来的 Agent 工作区默认存放在运行时数据卷中，不进入本仓库源码树。

## 快速开始

> 两个项目都需要本机 Docker Desktop；`.env` 从 `.env.example` 复制后按需填写模型配置。所有 `.env` / `.env.*` 均已被忽略，**不要把真实密钥提交进仓库**。

### Agent Builder

```bash
cd build_agent_project
cp .env.example .env      # 填写 LLM / Ollama / SSE / Langfuse 等配置
./dev.sh                  # Postgres/Redis + Builder:7102 + API:7101 + Web:7100
# 打开 http://localhost:7100
```

```bash
./dev.sh status           # 查看服务状态
./dev.sh logs api         # 查看日志（api / builder / web）
./dev.sh down             # 停止应用（数据库保留）
```

- Agent 工作区：`~/.agent-builder/workspaces`（可用 `AGENT_WORKSPACES_DIR` 覆盖），通过 Docker volume `agent-builder_workspaces` 映射；`dev.sh` 与 Docker Compose 容器模式共用同一份数据，不放在源码目录 `apps/api/workspaces` 里。
- 本地开发、Docker 资源分组、GC、模板自检等见 [`build_agent_project/README.md`](build_agent_project/README.md) 和 [`build_agent_project/AGENTS.md`](build_agent_project/AGENTS.md)。

### RAG Studio

```bash
cd build_rag_project
cp .env.example .env      # 填写 LLM / embedding / rerank 配置
./dev.sh                  # postgres/redis + 迁移 + API:7201 + Web:7200
```

```bash
./dev.sh --with-es        # 额外启动 Elasticsearch:7212
./dev.sh --no-infra       # 数据库已运行，只起 API/Web
# 或一键 Composer 容器：make up
```

- 运行时数据：`~/.rag-studio/data`（`uploads / graph / pageindex / sag2 / build-workspaces`，可用 `RAG_DATA_DIR` 覆盖），映射为 Docker volume `rag-studio_data`；`dev.sh` 与 Compose 模式共用，不落在源码目录 `apps/api/data`。
- Build 向导、本地优先知识库、`ragctl-local` 等见 [`build_rag_project/README.md`](build_rag_project/README.md)。

### 本地 Agent / RAG 开发 CLI

| 项目 | 目录 | 安装包 / 命令 | 文档 |
|---|---|---|---|
| Agent Builder | `build_agent_project/offline/` | `agentbuilder-offline` / `agentctl-local` | [`offline/README.md`](build_agent_project/offline/README.md) |
| RAG Studio | `build_rag_project/offline/` | `ragstudio-offline` / `ragctl-local` | [`offline/README.md`](build_rag_project/offline/README.md) |

## 数据与 Volume

| 项目 | Docker Volume | 宿主机目录（默认） | 内容 |
|---|---|---|---|
| Agent Builder | `agent-builder_workspaces` | `~/.agent-builder/workspaces` | 新建 Agent 时自动初始化的草稿工作区、附件 |
| RAG Studio | `rag-studio_data` | `~/.rag-studio/data` | `uploads`、`graph`、`pageindex`、`sag2`、`build-workspaces` |
| RAG Studio 基础设施 | `rag-studio_pgdata` / `rag-studio_redisdata` / `rag-studio_esdata` | Docker 管理 | Postgres / Redis / ES 数据 |

两个业务数据卷均使用 `local` 驱动的 bind 模式映射到宿主机目录，因此：

- `./dev.sh` 启动的宿主机 API / Builder 与 Docker Compose 容器读写同一份数据；
- 数据不在源码目录里，不会污染 Git / IDE（WebStorm 也不会再扫描到嵌套 `.git`）；
- 换机器迁移时备份/恢复对应宿主机目录即可。

## 目录结构

```text
build-agent/
  README.md
  .gitignore
  .github/workflows/           # CI：Agent Builder、RAG Studio、PyPI 发布
  docs/screenshots/            # README 界面截图
  resume/                      # 作者求职简历（联系方式已脱敏）
  build_agent_project/         # Agent Builder
    apps/api/                  # FastAPI 控制面
    apps/web/                  # Vite + React 前端（Builder 右面板：Graph / Tools / Versions + 调试抽屉）
    services/builder/          # Node sidecar + OpenCode SDK
    services/runtime/          # Aegra 配置 / 运行
    agent-template/            # 完整示例模板
    agent-template-min/        # 最小运行时模板
    builder-assets/            # Builder 的 AGENTS.md + Skills
    offline/                   # agentctl-local 本地套件
    scripts/                   # E2E / GC / 状态脚本
    infra/compose/             # Docker Compose
    tests/                     # 后端 / E2E / 模板测试
  调研/                        # 统一调研归档（仓库根目录）
    agent-builder/             # Agent Builder 一期/二期/历史（原在项目内）
    生产级AI-Agent架构/         # 推文三图调研（汉化版 + 英文高清原版）
  build_rag_project/           # RAG Studio
    apps/api/                  # FastAPI + 进程内 worker
    apps/web/                  # Vite + React 前端
    services/build_agent/      # Build Chat sidecar
    offline/                   # ragctl-local / local_kb 本地套件
    packages/shared/           # 前后端共享类型
    sdk/                       # Python SDK
    docs/                      # CONTRACTS / BUILD_AGENT
    infra/compose/             # Docker Compose
    tests/                     # 单元 / 流程测试
```

## CI

仓库根 `.github/workflows/` 下按路径触发：

| Workflow | 触发路径 | 内容 |
|---|---|---|
| `new-build-agent.yml`（Agent Builder） | `build_agent_project/**` | 后端 import + ruff + pytest（Postgres 服务）、前端 `npm ci && npm run build`、模板出图与 smoke |
| `rag-studio.yml` | `build_rag_project/**` | API ruff/import + 本地 KB smoke、Web 构建、Build Agent typecheck/build |
| `publish-ragstudio-offline.yml` | tag `ragstudio-offline-v*` / 手动 | 构建并发布 `ragstudio-offline` 到 PyPI |

## 作者 · 求职简历

**黄友霖** · 全栈开发 / AI Agent 工程 / Flutter 跨端（10 年研发经验 · 厦门）

- 简历：[PDF](resume/黄友霖-简历.pdf) · [HTML](resume/黄友霖-简历.html) · [Markdown](resume/黄友霖-简历.md)
- 方向：AI Agent 应用工程、Flutter / Android 跨端、全栈交付
- 说明：公开版本只保留落地项目，不展示公司名称；手机号已脱敏，邮箱：`564386237@qq.com`。原始求职资料、岗位采集数据与学习清单未放入本仓库。

## 文档入口

- Agent Builder：`build_agent_project/README.md`、`build_agent_project/docs/CONTRACTS.md`、`build_agent_project/docs/SECURITY.md`、`build_agent_project/AGENTS.md`
- RAG Studio：`build_rag_project/README.md`、`build_rag_project/docs/CONTRACTS.md`、`build_rag_project/docs/BUILD_AGENT.md`、`build_rag_project/offline/docs/LOCAL_KB.md`

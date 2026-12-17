# build-agent

> 自用 / 开源的 Agent 构建与 RAG 工作台 monorepo。
>
> 包含两个核心项目：**Agent Builder**（可视化构建、调试、发布 LangGraph Agent）与 **RAG Studio**（文档 → 知识库 → 检索 / 评测 → RAG Agent）。

## 项目一览

| 目录 | 项目 | 作用 | 技术栈 | 默认端口 |
|---|---|---|---|---|
| [`build_agent_project/`](build_agent_project/README.md) | **Agent Builder** | Builder Chat 写 LangGraph 代码 → Docker 构建 → Aegra 运行 → 只读流程图 → Run Chat / Trace → 草稿 / 发布 / 回滚 | FastAPI + PostgreSQL + Redis + Aegra + Vite/React + OpenCode SDK | Web 7100 / API 7101 / Builder 7102 |
| [`build_rag_project/`](build_rag_project/README.md) | **RAG Studio** | 上传 → 清洗 → 切片 → 标注 → 多引擎索引 → 召回测试 → 评测 → 发布 RAG Agent | FastAPI + PostgreSQL(pgvector) + Redis + Vite/React + OpenCode SDK | Web 7200 / API 7201 / Build Agent 7202 |
| `ufde-csr-agent/` | 示例 Agent 工作区 | 由 Agent Builder 生成并交付的 UFDE 客服交单助手（通过 HTTP 对接 RAG Studio）；本地运行产物，默认不入库 | LangGraph + RAG HTTP API | — |

两个核心项目端口段互不冲突（Agent Builder 使用 71xx，RAG Studio 使用 72xx），可以同时启动。

## 典型链路

```text
RAG Studio（build_rag_project）
  本地文档 / 知识库 / 检索 / 评测 / 已发布 RAG Agent API
          │
          │ HTTP（rag_search / rag_ask）
          ▼
Agent Builder（build_agent_project）
  创建 Agent → Builder Chat 生成代码 → Build 草稿 → 调试 / 自测 → Publish → Run Chat / Trace
          │
          ▼
  运行中的 Agent 实例（如 ufde-csr-agent）
```

- Agent Builder 产出的是可直接运行的 LangGraph Agent（单 Agent、Aegra 运行时、Docker 镜像按版本管理）。
- RAG Studio 既提供知识库工作台，也可以通过 `ragctl` / `agentctl-local` 等本地 CLI 离线建库、检查和上传。
- 生成出来的 Agent 工作区默认放在项目根目录（本仓库将示例 `ufde-csr-agent/` 通过 `.gitignore` 排除）。

## 快速开始

### Agent Builder

```bash
cd build_agent_project
cp .env.example .env      # 按需填写 LLM / Ollama / Langfuse 配置
./dev.sh                  # 启动 Web 7100 / API 7101 / Builder 7102
# 打开 http://localhost:7100
```

Agent 工作区默认存放在 `~/.agent-builder/workspaces`（可用 `AGENT_WORKSPACES_DIR` 覆盖），并通过 Docker 卷 `agent-builder_workspaces` 映射，不在源码树内；`./dev.sh` 与 Docker Compose 容器模式共用这份数据。

本地开发、Docker 资源分组、GC、模板自检等见 [`build_agent_project/README.md`](build_agent_project/README.md) 和 [`build_agent_project/AGENTS.md`](build_agent_project/AGENTS.md)。

### RAG Studio

```bash
cd build_rag_project
cp .env.example .env      # 按需填写 LLM / embedding / rerank 配置
make up                   # 构建并启动 postgres / redis / api / web
docker compose -f infra/compose/docker-compose.yml exec api alembic upgrade head
# 工作台 http://localhost:7200 ，API 文档 http://localhost:7201/docs
```

也可以 `./dev.sh` 一把启动本地开发环境。Build 向导、本地优先知识库、`ragctl-local` 等见 [`build_rag_project/README.md`](build_rag_project/README.md)。

### 本地 Agent 开发 CLI

两个项目各自带一个离线 CLI 套件（不依赖服务端源码即可检查 / 打包）：

| 项目 | 目录 | 安装包 / 命令 | 文档 |
|---|---|---|---|
| Agent Builder | `build_agent_project/offline/` | `agentbuilder-offline` / `agentctl-local` | [`offline/README.md`](build_agent_project/offline/README.md) |
| RAG Studio | `build_rag_project/offline/` | `ragstudio-offline` / `ragctl-local` | [`offline/README.md`](build_rag_project/offline/README.md) |

## 目录结构

```text
build-agent/
  README.md
  .gitignore
  .github/workflows/           # CI：Agent Builder、RAG Studio、PyPI 发布
  build_agent_project/         # Agent Builder
    apps/api/                  # FastAPI 控制面
    apps/web/                  # Vite + React 前端
    services/builder/          # Node sidecar + OpenCode SDK
    services/runtime/          # Aegra 配置 / 运行
    agent-template/            # 完整示例模板
    agent-template-min/        # 最小运行时模板
    builder-assets/            # Builder 的 AGENTS.md + Skills
    offline/                   # agentctl-local 本地套件
    docs/                      # CONTRACTS / TASKS / SECURITY
    scripts/                   # E2E / GC / 状态脚本
    infra/compose/             # Docker Compose
    tests/                     # 后端 / E2E / 模板测试
    调研/                      # 设计与调研文档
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
  ufde-csr-agent/              # 本地生成的示例 Agent 工作区（gitignore）
```

## 环境与密钥

- 每个子项目都有 `.env.example`，复制为 `.env` 后按需修改；`.env`、`.env.*`、`.env.publish` 均已被忽略，**不要把真实密钥提交进仓库**。
- `build_agent_project` 需要 LLM Provider（DeepSeek / Ollama Cloud 等）以及可用的本机 Docker / OpenCode。
- `build_rag_project` 默认使用本地 embedding / rerank 模型（首次下载），LLM 可走 OpenAI 兼容接口或 Ollama。
- 运行数据、缓存、虚拟环境、`node_modules`、`.dev/`、上传目录、`data/` 等均不入库。

## CI

仓库根 `.github/workflows/` 下按路径触发：

| Workflow | 触发路径 | 内容 |
|---|---|---|
| `new-build-agent.yml`（Agent Builder） | `build_agent_project/**` | 后端 import + ruff + pytest（Postgres 服务）、前端 `npm ci && npm run build`、模板出图与 smoke |
| `rag-studio.yml` | `build_rag_project/**` | API ruff/import + 本地 KB smoke、Web 构建、Build Agent typecheck/build |
| `publish-ragstudio-offline.yml` | tag `ragstudio-offline-v*` / 手动 | 构建并发布 `ragstudio-offline` 到 PyPI |

## 文档入口

- Agent Builder：`build_agent_project/README.md`、`build_agent_project/docs/CONTRACTS.md`、`build_agent_project/docs/SECURITY.md`、`build_agent_project/AGENTS.md`
- RAG Studio：`build_rag_project/README.md`、`build_rag_project/docs/CONTRACTS.md`、`build_rag_project/docs/BUILD_AGENT.md`、`build_rag_project/offline/docs/LOCAL_KB.md`
- 本地 Agent 示例：`ufde-csr-agent/AGENTS.md`（本地生成，不入库）

# RAG Studio

> 自研 RAG 工作台 + Agent 门面：上传 → 清洗 → 标注 → 多引擎索引 → 召回/编排测试 → 评测 → Agent 问答。

## 形态

- **RAG Studio**（内部工作台）：文档、清洗、切片、标注、引擎、召回测试、评测
- **RAG Agent**（对外）：选知识库 → 提问 → 引用 / 历史 / 流式

## 技术栈

| 层 | 选型 |
|---|---|
| 前端 | Vite + React + TypeScript + Tailwind |
| 后端 | FastAPI + SQLAlchemy(async) + Alembic |
| 元数据 | PostgreSQL（含 pgvector / pg_trgm） |
| 队列 | Redis |
| 关键词 | Postgres FTS / Elasticsearch（可选） |
| 向量 | pgvector（MVP）/ Milvus（后续） |
| 图 | Neo4j / LightRAG（后续） |
| 文件 | 本地目录（MVP）/ MinIO（可选） |
| 模型 | OpenAI 兼容 / Ollama（LLM、embedding、rerank） |
| 评测 | RAGAS + Langfuse |

## 端口

| 服务 | 端口 | 说明 |
|---|---|---|
| Web | 7200 | nginx（容器内 80） |
| API | 7201 | uvicorn（容器内 7201） |
| Build Agent | 7202 | OpenCode sidecar（可选，`--profile build`） |
| Postgres | 7210 | pgvector/pg16 |
| Redis | 7211 | redis 7 |
| Elasticsearch（可选） | 7212 | `--profile search` |
| MinIO API（可选） | 7213 | `--profile storage` |
| MinIO Console（可选） | 7214 | 默认账号 `minio` / `minio123` |

API 的 job worker 跑在 API 进程内，没有独立的 worker 服务。

## Build Agent（R371-R377）

知识库页面右上角的 **Build 向导**（`/kbs/:id/build`）把建库流程固化成 9 步：

```text
上传 → 解析/清洗/切片 → 检查切片 → 自动标注/审核 → 配置引擎
     → 召回测试 → 评测 → 发布 Agent → 验收问答
```

- 左侧步骤条显示每步真实状态、阻塞原因与下一步；
- 中间卡片直接执行安全动作（处理、标注、建索引、召回、评测）；
- 支持文件、文件夹、zip 批量上传；单文件上限 1 GB（含 zip 包本身），zip 自动解压；
- 右侧 Build Chat 由 OpenCode sidecar 驱动，通过 `ragctl` 调平台 API，可对话、可调试；
- 删除、发布 Agent、生成 Key 必须人工确认。

启动 sidecar（不启动也能用向导，只是 Build Chat 不可用）：

```bash
cd services/build_agent && npm install && npm run dev
# 或容器：make up-build（需要本机已登录 OpenCode provider）
```

详见 [`docs/BUILD_AGENT.md`](docs/BUILD_AGENT.md)。

## 本地知识库（local-first）

不想先起服务时，可以直接在项目目录建本地知识库：

```bash
# 安装发布版
uv tool install ragstudio-offline
ragctl-local init --name project-kb
ragctl-local add ./docs
ragctl-local build
ragctl-local search "退款多久到账" --json
ragctl-local ask "退款多久到账？" --json
```

仓库内也可用 `ragctl local ...`。

构建完成后推送到服务器：

```bash
ragctl local push --server http://localhost:7201/api --target-kb <kb_id> --dry-run
ragctl local push --server http://localhost:7201/api --target-kb <kb_id> --confirm
```

支持 `--mode bundle`（保留本地切片/标注）与 `--mode source`（服务器重建）。
发布到 PyPI 后可直接安装：`uv tool install ragstudio-offline`（命令 `ragctl-local`）。

详见 [`offline/docs/LOCAL_KB.md`](offline/docs/LOCAL_KB.md)、`offline/cli/ragctl` 和 `offline/skills/local-kb/SKILL.md`。

## 一键启动（Docker Compose）

```bash
cp .env.example .env      # 按需填写 LLM_API_KEY 等
make up                   # 构建并启动 postgres/redis/api/web
make logs                 # 查看日志
make down                 # 停止（保留数据卷）
```

启动后：

- 工作台：<http://localhost:7200>
- API 文档：<http://localhost:7201/docs>
- 健康检查：<http://localhost:7201/health>

首次启动 API 不会自动迁移，执行一次：

```bash
docker compose -f infra/compose/docker-compose.yml exec api alembic upgrade head
# 或本地：make api-migrate
```

### 可选依赖

```bash
# 启用 Elasticsearch（7212）+ MinIO（7213/7214）
make up-all

# 或手动指定 profile
docker compose -f infra/compose/docker-compose.yml --profile search --profile storage up -d --build
```

`make up-all` 会把 `ES_ENABLED` / `MINIO_ENABLED` 注入 API。单独用 profile 启动时，需在 `.env` 或 shell 中显式打开：

```bash
ES_ENABLED=true MINIO_ENABLED=true docker compose -f infra/compose/docker-compose.yml \
  --profile search --profile storage up -d
```

### 常用命令

```bash
make build            # 只构建 api/web 镜像
make compose-config   # 校验 compose（含可选 profile）
make stop             # 停止但保留容器
```

## 本地开发（不用容器跑应用）

```bash
./dev.sh              # 一把起：postgres/redis + 迁移 + API:7201 + Web:7200
./dev.sh --with-es    # 额外起 Elasticsearch:7212
./dev.sh --no-infra   # 数据库已在跑，只起 API/Web
./dev.sh --logs       # 另开终端跟踪日志
```

Ctrl-C 停掉本次启动的进程，数据库容器保留（`make down` 关闭）。日志在 `build_rag_project/.dev/`。

运行时数据（上传文件、Graph/PageIndex 索引、SAG2、Build 工作区）默认存放在 `~/.rag-studio/data`（可用 `RAG_DATA_DIR` 覆盖），并映射为 Docker 卷 `rag-studio_data`；`./dev.sh` 与 Docker Compose 容器模式共用这一份数据，不会落在源码树 `apps/api/data` 里。

也可以手动分步：

```bash
cp .env.example .env
make db-up            # 只起 postgres/redis
make api-install
make api-migrate
make api-dev          # http://localhost:7201

make web-install
make web-dev          # http://localhost:7200
```

## 检索链路（R380）

```text
查询改写/多轮指代消解 → 多查询 × 多引擎 → 过滤（文档/标签）→ RRF 融合
→ 相关度 → 精排 Rerank → 压缩 → min_score 校准 → 上下文组装
```

- **多轮指代消解**：Agent Chat 把最近对话传给改写器，生成不依赖上下文的 `standalone` 查询；改写超时/失败时确定性回退为「上一问 + 当前问」。
- **精排**：`RERANK_PROVIDER=local`（fastembed cross-encoder，默认 `BAAI/bge-reranker-v2-m3-int8`，首次后台下载，未就绪时当次自动回退 RRF）/ `api`（远端 `/rerank`）/ `none`。检索接口与 Build 步骤支持 `rerank`、`rerank_top_n`，stages 返回 `rerank` 阶段。
- **过滤与标签闭环**：`filters` 支持 `document_ids`、`exclude_document_ids`、`labels`（`[{"key","value","status"}]` 或简写 `{"topic":"退款"}`，条件间 AND，仅 `approved` 生效，chunk/document 标注均可）。检索测试、Build 召回步骤、Agent Chat 请求体都能带 `filters`。
- **流式输出**：Agent Chat 通过 `stream_chat_completion` 逐段推送 `token` 事件，并累计 usage / 成本。
- **融合与拒答校准**：RRF 支持 `ENGINE_WEIGHTS` 按引擎加权；向量相似度映射支持 `VECTOR_SIM_FLOOR / FULL`；`min_score` 支持相对校准（`effective = max(请求值, top_score * RETRIEVAL_RELATIVE_MIN_SCORE)`），避免默认阈值过低导致拒答形同虚设。
- **上下文组装**：`CONTEXT_MAX_ITEMS / CONTEXT_TOKEN_BUDGET / CONTEXT_MAX_PER_DOCUMENT / CONTEXT_MERGE_ADJACENT` 控制 token 预算、文档配额与相邻 chunk 合并；`stages.context_meta` 可观测 token/截断。
- **chunk 索引同步**：PATCH/DELETE chunk 会重算 embedding 并同步 pg_vector / ES / SAG2 / PageIndex / Graph，不再只改数据库。
- **答案侧评测**：评测新增 `answer_relevancy`、`faithfulness`、`answer_f1`、`answer_exact`；`POST /eval-sets/:id/run` 支持 `{k, config}`，可对比 rewrite/rerank/min_score/filters/answer_mode。
- **父子切片（small-to-big）**：子 chunk 检索，`chunk.meta.parent` 保存所在小节原文；`CONTEXT_EXPAND_PARENT=true` 时上下文自动扩展到 parent。
- **多引擎并发 + 缓存**：检索按 `RETRIEVAL_CONCURRENCY` 并发，结果按查询/配置/过滤缓存 `RETRIEVAL_CACHE_TTL_S` 秒；索引/标注变更会清空缓存。
- **解析扩展**：新增 XLSX（按 sheet 表格）、PPTX（slide/表格）、HTML（标题/列表/表格）；DOCX 按 Heading/Title 样式还原 Markdown 标题。
- **权限与注入隔离**：`Document.meta.acl` + `filters.principals` / `X-Principals` 做文档级过滤；检索上下文用 `<retrieved_context>` 包裹并附加安全规则，`context_meta.injection_flags` 标记可疑注入。

## 环境变量

以 `.env.example` 为准，关键项：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://rag:rag@localhost:7210/rag` | 本地开发用；容器内被 compose 覆盖为 `postgres:5432` |
| `REDIS_URL` | `redis://localhost:7211/0` | 容器内为 `redis://redis:6379/0` |
| `LLM_PROVIDER` / `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` | `ollama` / `https://ollama.com` / `deepseek-v4.1-flash:1017` / 空 | OpenAI 兼容或 Ollama |
| `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` / `EMBEDDING_DIM` | `fastembed` / `BAAI/bge-small-zh-v1.5` / `512` | 本地 embedding |
| `RERANK_PROVIDER` / `RERANK_MODEL` | `local` / `BAAI/bge-reranker-v2-m3-int8` | 精排；`api` 需配 `RERANK_API_URL`，`none` 关闭；国内可设 `HF_ENDPOINT=https://hf-mirror.com` |
| `AGENT_REWRITE` / `AGENT_MULTI_QUERY` / `AGENT_RERANK` / `AGENT_MIN_SCORE` | `true` / `true` / `true` / `0.08` | Agent 默认检索策略 |
| `ENGINE_WEIGHTS` | JSON | 按引擎加权 RRF，例如 `{"pg_vector":1.15,"pg_bm25":1.0}` |
| `RETRIEVAL_RELATIVE_MIN_SCORE` | `0.35` | min_score 相对校准；0 关闭 |
| `CONTEXT_*` | `8 / 2400 / 2 / true / true` | 上下文项数 / token 预算 / 每文档配额 / 相邻合并 / 扩展 parent |
| `RETRIEVAL_CONCURRENCY` / `RETRIEVAL_CACHE_TTL_S` / `RETRIEVAL_CACHE_SIZE` | `4` / `30` / `128` | 多引擎并发与检索缓存 |
| `EVAL_ANSWER_MODE` | `extractive` | 评测答案侧：extractive 或 llm |
| `QUERY_REWRITE_TIMEOUT_S` | `12` | 改写超时；超时回退原 query（有历史时用确定性合并兜底） |
| `UPLOAD_DIR` | `./data/uploads` | `dev.sh` 自动指向 `~/.rag-studio/data/uploads`；容器内固定 `/app/data/uploads`，挂载 `data` 卷 |
| `ES_ENABLED` / `ES_URL` | `false` / `http://localhost:7212` | 容器内 `ES_URL=http://elasticsearch:9200` |
| `MINIO_ENABLED` / `MINIO_ENDPOINT` | `false` / `localhost:7213` | 容器内 `MINIO_ENDPOINT=minio:9000` |
| `CORS_ORIGINS` | `http://localhost:7200` | 逗号分隔 |
| `VITE_API_BASE_URL` | `http://localhost:7201/api` | 前端构建参数，改后需重新构建 web 镜像 |

> `.env` 已被 git 与 `.dockerignore` 排除，密钥不会进镜像。compose 通过 `env_file` 把仓库根 `.env` 注入 API 容器；`DATABASE_URL`、`REDIS_URL`、`ES_URL`、`UPLOAD_DIR` 等会被容器内地址覆盖。

## CI

`.github/workflows/rag-studio.yml` 在 `build_rag_project/**` 变更时运行：

- **api**：`uv sync --dev` → `ruff check --select E9,F63,F7,F82` → `python -c "import app.main"`
- **web**：Node 22 → `npm ci` → `npm run build`

不跑依赖 LLM / 数据库的集成测试。workflow 位于仓库根目录 `.github/workflows/rag-studio.yml`。

## Docker 命名与分组

compose 项目名 `rag-studio`，容器统一前缀 `rag-studio-*`：

| 资源 | 名称 | 标签 |
|---|---|---|
| 镜像 | `rag-studio/api:local`、`rag-studio/web:local`、`rag-studio/build-agent:local` | `com.rag-studio.stack=rag`、`com.rag-studio.component=*` |
| 容器 | `rag-studio-postgres` / `-redis` / `-es` / `-minio` / `-api` / `-web` / `-build-agent` | 同上，另加 `com.docker.compose.project=rag-studio` |

```bash
docker ps    --filter label=com.rag-studio.stack=rag
docker images --filter label=com.rag-studio.stack=rag
docker compose -f infra/compose/docker-compose.yml ps
```

## 文档

- `docs/CONTRACTS.md`：API / DB / Engine / 流水线 / Agent 契约
- `offline/docs/LOCAL_KB.md`：本地优先知识库 + bundle 推送
- `offline/docs/KB_BUILDER.md`：Builder Agent 方案、选型、Build Plan
- `packages/shared/`：前后端共享类型

## 目录

```text
build_rag_project/
  apps/api/            # FastAPI（含 Dockerfile）
  apps/web/            # Vite + React（含 Dockerfile / nginx.conf）
  packages/shared/     # 共享类型
  offline/             # 本地 CLI / local_kb / skill / 文档
  packages/engines/    # 可插拔引擎（SAG2 / PageIndex / ES / Graph）
  infra/compose/       # Docker Compose + initdb
  data/uploads/        # 仓库占位 .gitkeep；运行时数据在 ~/.rag-studio/data（Docker volume rag-studio_data）
  dev.sh               # 本地一键开发（基础设施 + 迁移 + API/Web，自动准备数据卷）
```

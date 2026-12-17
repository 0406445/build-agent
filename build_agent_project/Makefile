# Day 1 骨架阶段的常用命令。正式流程以 README.md 为准。

SHELL := /bin/bash
COMPOSE := docker compose -f infra/compose/docker-compose.yml

.PHONY: help env db-up db-down db-logs db-reset api-install api-dev api-migrate builder-install builder-dev web-install web-dev template-check llm-check ollama-check ps images images-gc images-gc-dry gc gc-dry gc-runtime gc-runtime-dry e2e check

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

env: ## 从 .env.example 生成 .env（已存在则跳过）
	@test -f .env || cp .env.example .env

db-up: env ## 启动 postgres + redis
	$(COMPOSE) up -d postgres redis

db-down: ## 停止依赖（保留数据卷）
	$(COMPOSE) down

db-logs: ## 查看依赖日志
	$(COMPOSE) logs -f --tail=100

db-reset: ## 删除数据卷并重建（危险：清空数据）
	$(COMPOSE) down -v
	$(COMPOSE) up -d postgres redis

api-install: ## 安装后端依赖
	cd apps/api && uv sync

api-migrate: ## 执行数据库迁移
	cd apps/api && uv run alembic upgrade head

api-dev: ## 启动后端（8000）
	cd apps/api && uv run uvicorn app.main:app --reload --port 7101

builder-install: ## 安装 Builder sidecar 依赖
	cd services/builder && npm install

builder-dev: ## 启动 Builder sidecar（4100）
	cd services/builder && npm run dev -- --port 7100

web-install: ## 安装前端依赖
	cd apps/web && npm install

web-dev: ## 启动前端（5173）
	cd apps/web && npm run dev -- --port 7100

template-check: ## 校验 agent-template 可 import 且能出图
	cd agent-template && uv run python -c "from agent.graph import graph; j = graph.get_graph(xray=True).to_json(); print(len(j['nodes']), 'nodes /', len(j['edges']), 'edges')"

llm-check: ## 检查 LLM Provider key 是否配置、能否连通（DeepSeek/Ollama）
	cd apps/api && uv run python -c "import httpx; from app.core.config import get_settings; s=get_settings(); provider=s.llm_provider or 'ollama'; base=(s.llm_base_url or s.ollama_base_url).rstrip('/'); key=s.llm_api_key or s.ollama_api_key; model=s.llm_model or s.ollama_model; print('provider =', provider); print('base_url =', base); print('model    =', model); print('key_set  =', bool(key)); probe = base + ('/api/tags' if provider == 'ollama' else '/models'); r=httpx.get(probe, headers=({'Authorization': 'Bearer '+key} if key else {}), timeout=10); print('http     =', r.status_code); print('body     =', (r.text[:300] if r.status_code == 200 else r.text[:300]))"

ollama-check: llm-check ## 兼容旧命令名

gc: ## 清理孤儿镜像/容器/草稿库/工作区
	cd apps/api && uv run python ../../scripts/gc.py

gc-dry: ## 预览孤儿资源
	cd apps/api && uv run python ../../scripts/gc.py --dry-run

gc-runtime: ## 对账运行时容器（active prod 保留，其余按空闲回收）
	cd apps/api && uv run python ../../scripts/gc_runtime.py

gc-runtime-dry: ## 预览要删除的运行时容器（默认 30 分钟无访问）
	cd apps/api && uv run python ../../scripts/gc_runtime.py --dry-run

ps: ## 按分组查看容器（基础服务 / Agent 运行时）
	bash scripts/docker_status.sh ps

images: ## 按分组查看 Agent 版本镜像
	bash scripts/docker_status.sh images

KEEP ?= 3

images-gc: ## 按保留策略清理旧 draft 镜像（release/thread/runtime + 每个 Agent 最近 KEEP 个 draft）
	cd apps/api && uv run python ../../scripts/gc_images.py --keep-drafts $(KEEP)

images-gc-dry: ## 预览要清理的 Agent 镜像（KEEP 个 draft 之外的）
	cd apps/api && uv run python ../../scripts/gc_images.py --dry-run --keep-drafts $(KEEP)

e2e: ## 第一条垂直切片（需要 API 8010 + Docker）
	cd apps/api && uv run python ../../scripts/e2e_smoke.py

check: ## 本地最小检查：后端 import + 前端 build + 模板出图
	cd apps/api && uv run python -c "from app.main import app; print('api ok')"
	cd apps/web && npm run build
	$(MAKE) template-check

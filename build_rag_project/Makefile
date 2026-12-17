SHELL := /bin/bash
COMPOSE := docker compose -f infra/compose/docker-compose.yml

.PHONY: help env up up-all up-build down stop logs build compose-config db-up db-down db-logs \
	api-install api-dev api-migrate web-install web-dev dev check

help: ## 显示帮助
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

env: ## 初始化 .env
	@test -f .env || cp .env.example .env

up: env ## 一键启动（postgres/redis/api/web，构建镜像）
	$(COMPOSE) up -d --build

up-all: env ## 一键启动全量（额外启用 search/storage profile）
	ES_ENABLED=true MINIO_ENABLED=true $(COMPOSE) --profile search --profile storage up -d --build

up-build: env ## 一键启动（含 Build Agent / OpenCode sidecar）
	$(COMPOSE) --profile build up -d --build

down: ## 停止并移除容器（保留数据卷）
	$(COMPOSE) down

stop: ## 停止容器（保留容器）
	$(COMPOSE) stop

logs: ## 跟踪全部服务日志
	$(COMPOSE) logs -f --tail=100

build: ## 只构建 api/web 镜像
	$(COMPOSE) build api web

compose-config: ## 校验 compose 配置（含可选 profile）
	$(COMPOSE) config -q
	$(COMPOSE) --profile search --profile storage config -q
	@echo "compose config ok"

db-up: env ## 只启动 postgres/redis
	$(COMPOSE) up -d postgres redis

db-down: ## 停止 compose 服务
	$(COMPOSE) down

db-logs: ## 跟踪全部服务日志（兼容旧命令）
	$(COMPOSE) logs -f --tail=100

api-install: ## 安装 API 依赖（uv）
	cd apps/api && uv sync

api-migrate: ## 执行数据库迁移
	cd apps/api && uv run alembic upgrade head

api-dev: ## 本地启动 API（7201）
	cd apps/api && uv run uvicorn app.main:app --reload --port 7201

web-install: ## 安装前端依赖
	cd apps/web && npm install

web-dev: ## 本地启动前端（7200）
	cd apps/web && npm run dev -- --port 7200

dev: ## 本地一键开发（基础设施 + 迁移 + API/Web）
	./dev.sh

ps: ## 按分组查看容器（基础服务 / 应用）
	bash scripts/docker_status.sh all

images: ## 按分组查看镜像（rag-studio/*）
	bash scripts/docker_status.sh images

check: ## 本地自检（导入 app.main）
	cd apps/api && uv run python -c "from app.main import app; print('api ok')"

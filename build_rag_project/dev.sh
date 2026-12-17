#!/usr/bin/env bash
# 本地开发一键启动：基础设施（postgres/redis）+ 数据库迁移 + API(7201) + Web(7200)
#
#   ./dev.sh              # 启动全部
#   ./dev.sh --with-es    # 额外启动 Elasticsearch(7212)
#   ./dev.sh --no-web     # 只起基础设施 + API
#   ./dev.sh --no-infra   # 数据库已在跑，只起 API/Web
#   ./dev.sh --logs       # 只跟踪已有日志
#
# Ctrl-C 会停掉本脚本启动的进程；已在运行的服务不会被杀掉。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

env_value() {
  local key=$1
  [[ -f .env ]] || return 0
  { grep -E "^${key}=" .env || true; } | tail -1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^["'"'"']//' -e 's/["'"'"']$//'
}

API_PORT="${API_PORT:-$(env_value API_PORT)}"
WEB_PORT="${WEB_PORT:-$(env_value WEB_PORT)}"
API_PORT="${API_PORT:-7201}"
WEB_PORT="${WEB_PORT:-7200}"
POSTGRES_PORT="${POSTGRES_PORT:-$(env_value POSTGRES_PORT)}"
REDIS_PORT="${REDIS_PORT:-$(env_value REDIS_PORT)}"
POSTGRES_PORT="${POSTGRES_PORT:-7210}"
REDIS_PORT="${REDIS_PORT:-7211}"
POSTGRES_USER="${POSTGRES_USER:-$(env_value POSTGRES_USER)}"
POSTGRES_DB="${POSTGRES_DB:-$(env_value POSTGRES_DB)}"
POSTGRES_USER="${POSTGRES_USER:-rag}"
POSTGRES_DB="${POSTGRES_DB:-rag}"
export POSTGRES_USER POSTGRES_DB POSTGRES_PORT REDIS_PORT

# 运行时数据：宿主机目录 + Docker 命名卷（rag-studio_data）共用同一份数据。
# 默认放 ~/.rag-studio/data，不放进源码目录。
RAG_DATA_VOLUME="rag-studio_data"
RAG_DATA_DIR="${RAG_DATA_DIR:-$(env_value RAG_DATA_DIR)}"
RAG_DATA_DIR="${RAG_DATA_DIR:-$HOME/.rag-studio/data}"
case "$RAG_DATA_DIR" in
  "~")   RAG_DATA_DIR="$HOME" ;;
  "~/"*) RAG_DATA_DIR="$HOME/${RAG_DATA_DIR#\~/}" ;;
esac
export RAG_DATA_DIR
export UPLOAD_DIR="$RAG_DATA_DIR/uploads"
export SAG2_PATH="$RAG_DATA_DIR/sag2"
export BUILD_WORKSPACE_ROOT="$RAG_DATA_DIR/build-workspaces"
export BUILD_AGENT_WORKSPACE_ROOT="$RAG_DATA_DIR/build-workspaces"

LOG_DIR="$ROOT/.dev"
COMPOSE=(docker compose -f "$ROOT/infra/compose/docker-compose.yml")

WITH_ES=0
DO_INFRA=1
DO_API=1
DO_WEB=1
DO_MIGRATE=1
LOGS_ONLY=0
FOLLOW=1

usage() {
  sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
}

for arg in "$@"; do
  case "$arg" in
    --with-es) WITH_ES=1 ;;
    --no-es) WITH_ES=0 ;;
    --no-infra) DO_INFRA=0 ;;
    --no-api) DO_API=0 ;;
    --no-web) DO_WEB=0 ;;
    --no-migrate) DO_MIGRATE=0 ;;
    --logs) LOGS_ONLY=1 ;;
    --no-follow) FOLLOW=0 ;;
    -h|--help) usage ;;
    *) echo "未知参数: $arg（--help 查看用法）" >&2; exit 2 ;;
  esac
done

info() { printf '\033[36m[dev]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[dev]\033[0m %s\n' "$*"; }
err() { printf '\033[31m[dev]\033[0m %s\n' "$*" >&2; }

port_busy() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

ensure_data_volume() {
  mkdir -p "$RAG_DATA_DIR"/{uploads,graph,pageindex,sag2,build-workspaces}
  if ! docker info >/dev/null 2>&1; then
    warn "Docker 未运行，跳过创建数据卷 ${RAG_DATA_VOLUME}"
    return 0
  fi
  if docker volume inspect "$RAG_DATA_VOLUME" >/dev/null 2>&1; then
    local current
    current="$(docker volume inspect -f '{{index .Options "device"}}' "$RAG_DATA_VOLUME" 2>/dev/null || true)"
    if [[ -n "$current" && "$current" != "$RAG_DATA_DIR" ]]; then
      warn "docker volume ${RAG_DATA_VOLUME} 指向 ${current}，与 ${RAG_DATA_DIR} 不一致"
    fi
  else
    docker volume create --driver local \
      --opt type=none --opt o=bind --opt device="$RAG_DATA_DIR" \
      "$RAG_DATA_VOLUME" >/dev/null
    info "created docker volume ${RAG_DATA_VOLUME} -> ${RAG_DATA_DIR}"
  fi
  mkdir -p "$RAG_DATA_DIR"/{uploads,graph,pageindex,sag2,build-workspaces}
}

migrate_runtime_data() {
  local legacy="$ROOT/apps/api/data"
  mkdir -p "$RAG_DATA_DIR"
  if [[ -d "$legacy" ]]; then
    if [[ -n "$(find "$legacy" -mindepth 1 -maxdepth 1 2>/dev/null | head -n 1)" ]]; then
      info "迁移运行时数据：${legacy} -> ${RAG_DATA_DIR}"
      if cp -a "$legacy"/. "$RAG_DATA_DIR"/; then
        rm -rf "$legacy"
        info "运行时数据已迁移（Docker volume ${RAG_DATA_VOLUME}）"
      else
        err "运行时数据迁移失败，保留 ${legacy}"
      fi
    else
      rmdir "$legacy" 2>/dev/null || rm -rf "$legacy"
    fi
  fi
}
wait_port() {
  local host=$1 port=$2 tries=${3:-60} i
  for ((i = 0; i < tries; i++)); do
    if nc -z "$host" "$port" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  return 1
}
wait_http() {
  local url=$1 tries=${2:-60}
  local i
  for ((i = 0; i < tries; i++)); do
    if curl -fsS -o /dev/null "$url" 2>/dev/null; then return 0; fi
    sleep 1
  done
  return 1
}

mkdir -p "$LOG_DIR"

follow_logs() {
  # 只跟踪启动后的新日志，避免把历史 traceback 反复打印成“本次报错”
  tail -n 0 -f "$LOG_DIR/api.log" 2>/dev/null | awk '{ print "[api] " $0; fflush() }' &
  tail -n 0 -f "$LOG_DIR/web.log" 2>/dev/null | awk '{ print "[web] " $0; fflush() }' &
}

if [[ $LOGS_ONLY -eq 1 ]]; then
  if [[ ! -f "$LOG_DIR/api.log" && ! -f "$LOG_DIR/web.log" ]]; then
    err "没有日志，先运行 ./dev.sh"
    exit 1
  fi
  follow_logs
  wait || true
  exit 0
fi

PIDS=()
cleanup() {
  trap - INT TERM EXIT
  if [[ ${#PIDS[@]} -eq 0 ]]; then
    return
  fi
  echo
  # 先收掉 sed/tail 这类附属进程
  for pid in $(jobs -p 2>/dev/null); do
    kill -TERM "$pid" 2>/dev/null || true
  done
  info "停止本次启动的进程…"
  for pid in "${PIDS[@]}"; do
    [[ -n "$pid" ]] || continue
    pkill -TERM -P "$pid" 2>/dev/null || true
    kill -TERM "$pid" 2>/dev/null || true
  done
  sleep 1
  for pid in "${PIDS[@]}"; do
    [[ -n "$pid" ]] || continue
    pkill -KILL -P "$pid" 2>/dev/null || true
    kill -KILL "$pid" 2>/dev/null || true
  done
  info "已停止（数据库容器保持运行，用 make down 关闭）"
}
trap cleanup INT TERM EXIT

# 1. .env ---------------------------------------------------------------------
if [[ ! -f ".env" ]]; then
  info ".env 不存在，复制 .env.example"
  cp .env.example .env
fi

# 2. 依赖 ---------------------------------------------------------------------
if [[ $DO_API -eq 1 ]]; then
  command -v uv >/dev/null || { err "未安装 uv（https://docs.astral.sh/uv/）"; exit 1; }
  if [[ ! -d "apps/api/.venv" ]]; then
    info "安装 API 依赖（uv sync）…"
    (cd apps/api && uv sync)
  fi
fi
if [[ $DO_WEB -eq 1 ]]; then
  command -v node >/dev/null || { err "未安装 Node.js"; exit 1; }
  if [[ ! -d "apps/web/node_modules" ]]; then
    info "安装前端依赖（npm install）…"
    (cd apps/web && npm install)
  fi
fi

# 3. 基础设施 -----------------------------------------------------------------
if [[ $DO_INFRA -eq 1 ]]; then
  command -v docker >/dev/null || { err "未安装 Docker"; exit 1; }
  if ! docker info >/dev/null 2>&1; then
    err "Docker 未运行，请先启动 Docker Desktop（或用 --no-infra）"
    exit 1
  fi

  services=()
  running=$("${COMPOSE[@]}" ps --status running --services 2>/dev/null || true)
  for svc in postgres redis; do
    if grep -qx "$svc" <<<"$running"; then
      info "$svc 已在运行"
    else
      services+=("$svc")
    fi
  done
  if [[ $WITH_ES -eq 1 ]] && ! grep -qx elasticsearch <<<"$running"; then
    services+=("elasticsearch")
  fi

  if [[ ${#services[@]} -gt 0 ]]; then
    info "启动容器：${services[*]}"
    if [[ $WITH_ES -eq 1 ]]; then
      "${COMPOSE[@]}" --profile search up -d "${services[@]}"
    else
      "${COMPOSE[@]}" up -d "${services[@]}"
    fi
  fi

  info "等待 postgres 就绪…"
  for i in $(seq 1 60); do
    if "${COMPOSE[@]}" exec -T postgres pg_isready -U "${POSTGRES_USER:-rag}" -d "${POSTGRES_DB:-rag}" >/dev/null 2>&1; then
      break
    fi
    if [[ $i -eq 60 ]]; then
      err "postgres 未就绪"
      exit 1
    fi
    sleep 1
  done

  info "等待宿主机端口 ${POSTGRES_PORT}/${REDIS_PORT} 可连接…"
  if ! wait_port 127.0.0.1 "$POSTGRES_PORT" 60; then
    err "Postgres 宿主机端口 ${POSTGRES_PORT} 不可连接（检查 Docker 端口映射/端口占用）"
    exit 1
  fi
  if ! wait_port 127.0.0.1 "$REDIS_PORT" 60; then
    warn "Redis 宿主机端口 ${REDIS_PORT} 不可连接（非必需，继续）"
  fi
fi

# 3.5 运行时数据卷 -------------------------------------------------------------
ensure_data_volume
migrate_runtime_data

# 4. 迁移 ---------------------------------------------------------------------
if [[ $DO_MIGRATE -eq 1 && $DO_API -eq 1 ]]; then
  info "执行数据库迁移（alembic upgrade head）…"
  (cd apps/api && uv run alembic upgrade head)
fi

# 5. API ----------------------------------------------------------------------
if [[ $DO_API -eq 1 ]]; then
  if port_busy "$API_PORT"; then
    warn "端口 $API_PORT 已被占用，跳过 API（沿用已有进程）"
  else
    info "启动 API → http://localhost:$API_PORT"
    (cd apps/api && exec uv run uvicorn app.main:app --reload --port "$API_PORT") \
      >"$LOG_DIR/api.log" 2>&1 &
    PIDS+=($!)
  fi
fi

# 6. Web ----------------------------------------------------------------------
if [[ $DO_WEB -eq 1 ]]; then
  if port_busy "$WEB_PORT"; then
    warn "端口 $WEB_PORT 已被占用，跳过 Web（沿用已有进程）"
  else
    info "启动 Web → http://localhost:$WEB_PORT"
    # Vite 8 默认加项目级命令锁；端口已确认空闲时应允许启动（避免残留锁文件挡住）
    (cd apps/web && exec npm run dev -- --port "$WEB_PORT" --strictPort --bypass-lock) \
      >"$LOG_DIR/web.log" 2>&1 &
    PIDS+=($!)
  fi
fi

# 7. 健康检查 -----------------------------------------------------------------
if [[ $DO_API -eq 1 ]] && port_busy "$API_PORT"; then
  if wait_http "http://localhost:$API_PORT/api/health" 90; then
    info "API 正常：$(curl -fsS "http://localhost:$API_PORT/api/health")"
  else
    err "API 健康检查失败，日志：$LOG_DIR/api.log"
    tail -20 "$LOG_DIR/api.log" || true
  fi
fi
if [[ $DO_WEB -eq 1 ]] && port_busy "$WEB_PORT"; then
  if wait_http "http://localhost:$WEB_PORT/" 90; then
    info "Web 正常：http://localhost:$WEB_PORT"
  else
    err "Web 启动失败，日志：$LOG_DIR/web.log"
    tail -20 "$LOG_DIR/web.log" || true
  fi
fi

cat <<EOF

  知识库 UI   http://localhost:$WEB_PORT
  API 文档    http://localhost:$API_PORT/docs
  运行时数据  $RAG_DATA_DIR (volume: $RAG_DATA_VOLUME)
  日志        $LOG_DIR/api.log  $LOG_DIR/web.log
  停止        Ctrl-C

EOF

if [[ ${#PIDS[@]} -eq 0 ]]; then
  info "没有需要启动的进程（端口都已占用）"
  exit 0
fi

if [[ $FOLLOW -eq 1 ]]; then
  follow_logs
fi
wait || true

#!/usr/bin/env bash
# 一键启动/停止本地开发环境：Postgres + Redis + API + Builder sidecar + Web
#
#   ./dev.sh up       启动全部（默认）
#   ./dev.sh down     停止 API/Builder/Web（数据库保留）
#   ./dev.sh restart  重启应用
#   ./dev.sh status   查看状态
#   ./dev.sh logs [api|builder|web]   跟踪日志

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "[env] created .env from .env.example（记得填 LLM_API_KEY）"
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

WEB_PORT="${WEB_PORT:-7100}"
API_PORT="${API_PORT:-7101}"
BUILDER_PORT="${BUILDER_PORT:-7102}"
POSTGRES_PORT="${POSTGRES_PORT:-7103}"
REDIS_PORT="${REDIS_PORT:-7104}"
COMPOSE="docker compose -f infra/compose/docker-compose.yml"
LOG_DIR="$ROOT/.dev"
mkdir -p "$LOG_DIR"

# Agent 工作区：宿主机目录 + Docker 命名卷（agent-builder_workspaces）共用同一份数据。
# 默认放 ~/.agent-builder/workspaces，不放进源码目录，避免 WebStorm 扫到嵌套 .git。
WORKSPACES_VOLUME="agent-builder_workspaces"
WORKSPACES_DIR="${AGENT_WORKSPACES_DIR:-${WORKSPACES_ROOT:-$HOME/.agent-builder/workspaces}}"
case "$WORKSPACES_DIR" in
  "~")   WORKSPACES_DIR="$HOME" ;;
  "~/"*) WORKSPACES_DIR="$HOME/${WORKSPACES_DIR#\~/}" ;;
esac
export AGENT_WORKSPACES_DIR="$WORKSPACES_DIR"
export WORKSPACES_ROOT="$WORKSPACES_DIR"

api_url="http://localhost:${API_PORT}/api/health"
builder_url="http://localhost:${BUILDER_PORT}/health"
web_url="http://localhost:${WEB_PORT}"

say() { printf '\033[36m%s\033[0m\n' "$*"; }
ok() { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }

is_up() {
  curl -sf -m 2 "$1" >/dev/null 2>&1
}

wait_url() {
  local url="$1" name="$2" tries="${3:-60}"
  for _ in $(seq 1 "$tries"); do
    if is_up "$url"; then
      ok "$name ready: $url"
      return 0
    fi
    sleep 1
  done
  warn "$name 未就绪: $url（看 .dev/${name}.log）"
  return 1
}

ensure_deps() {
  if [[ ! -d apps/api/.venv ]]; then
    say "[deps] apps/api: uv sync"
    (cd apps/api && uv sync)
  fi
  if [[ ! -d apps/web/node_modules ]]; then
    say "[deps] apps/web: npm install"
    (cd apps/web && npm install)
  fi
  if [[ ! -d services/builder/node_modules ]]; then
    say "[deps] services/builder: npm install"
    (cd services/builder && npm install)
  fi
}

start_db() {
  if ! docker info >/dev/null 2>&1; then
    echo "[db] Docker 未运行，请先启动 Docker Desktop" >&2
    exit 1
  fi
  say "[db] postgres:${POSTGRES_PORT} redis:${REDIS_PORT}"
  $COMPOSE up -d postgres redis >/dev/null
  ok "database containers up"
}

ensure_workspace_volume() {
  mkdir -p "$WORKSPACES_DIR"
  if docker volume inspect "$WORKSPACES_VOLUME" >/dev/null 2>&1; then
    local current
    current="$(docker volume inspect -f '{{index .Options "device"}}' "$WORKSPACES_VOLUME" 2>/dev/null || true)"
    if [[ -n "$current" && "$current" != "$WORKSPACES_DIR" ]]; then
      warn "docker volume ${WORKSPACES_VOLUME} 指向 ${current}，与 ${WORKSPACES_DIR} 不一致"
    fi
  else
    docker volume create --driver local \
      --opt type=none --opt o=bind --opt device="$WORKSPACES_DIR" \
      "$WORKSPACES_VOLUME" >/dev/null
    ok "created docker volume ${WORKSPACES_VOLUME} -> ${WORKSPACES_DIR}"
  fi
}

migrate_workspaces() {
  local legacy="$ROOT/apps/api/workspaces"
  mkdir -p "$WORKSPACES_DIR"
  if [[ -d "$legacy" && -f "$LOG_DIR/api.pid" ]] && is_up "$api_url"; then
    say "[workspaces] 检测到旧的宿主机工作区，先停止旧应用进程"
    stop_app
  fi
  if [[ -d "$legacy" ]]; then
    if [[ -n "$(find "$legacy" -mindepth 1 -maxdepth 1 2>/dev/null | head -n 1)" ]]; then
      say "[workspaces] migrate ${legacy} -> ${WORKSPACES_DIR}"
      if cp -a "$legacy"/. "$WORKSPACES_DIR"/; then
        rm -rf "$legacy"
        ok "workspaces migrated（Docker volume ${WORKSPACES_VOLUME}）"
      else
        warn "workspace migration failed; kept ${legacy}"
      fi
    else
      rmdir "$legacy" 2>/dev/null || rm -rf "$legacy"
    fi
  fi
}

start_app() {
  # Builder sidecar
  if is_up "$builder_url"; then
    ok "builder already up ($builder_url)"
  else
    say "[builder] :${BUILDER_PORT}"
    ( cd services/builder && nohup npm run dev >"$LOG_DIR/builder.log" 2>&1 & echo $! >"$LOG_DIR/builder.pid" ) >/dev/null 2>&1
    wait_url "$builder_url" builder 40 || true
  fi

  # API
  if is_up "$api_url"; then
    ok "api already up ($api_url)"
  else
    say "[api] :${API_PORT}"
    ( cd apps/api && nohup uv run uvicorn app.main:app --port "$API_PORT" >"$LOG_DIR/api.log" 2>&1 & echo $! >"$LOG_DIR/api.pid" ) >/dev/null 2>&1
    wait_url "$api_url" api 60 || true
  fi

  # Web
  if is_up "$web_url"; then
    ok "web already up ($web_url)"
  else
    say "[web] :${WEB_PORT}"
    ( cd apps/web && nohup npm run dev -- --port "$WEB_PORT" --strictPort >"$LOG_DIR/web.log" 2>&1 & echo $! >"$LOG_DIR/web.pid" ) >/dev/null 2>&1
    wait_url "$web_url" web 40 || true
  fi
}

stop_app() {
  for name in web api builder; do
    local pid_file="$LOG_DIR/${name}.pid"
    if [[ -f "$pid_file" ]]; then
      local pid
      pid="$(cat "$pid_file")"
      if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
        ok "stopped $name ($pid)"
      fi
      rm -f "$pid_file"
    fi
  done
  pkill -f "vite --port ${WEB_PORT}" 2>/dev/null || true
  pkill -f "uvicorn app.main:app --port ${API_PORT}" 2>/dev/null || true
  pkill -f "tsx watch src/index.ts" 2>/dev/null || true
  ok "app processes stopped（database 仍在运行）"
}

status_app() {
  printf '  %-8s %-28s %s\n' "SERVICE" "URL" "STATUS"
  printf '  %-8s %-28s %s\n' "web" "$web_url" "$(is_up "$web_url" && echo UP || echo DOWN)"
  printf '  %-8s %-28s %s\n' "api" "$api_url" "$(is_up "$api_url" && echo UP || echo DOWN)"
  printf '  %-8s %-28s %s\n' "builder" "$builder_url" "$(is_up "$builder_url" && echo UP || echo DOWN)"
  printf '  %-8s %-28s %s\n' "postgres" "localhost:${POSTGRES_PORT}" "$(nc -z localhost "$POSTGRES_PORT" 2>/dev/null && echo UP || echo DOWN)"
  printf '  %-8s %-28s %s\n' "redis" "localhost:${REDIS_PORT}" "$(nc -z localhost "$REDIS_PORT" 2>/dev/null && echo UP || echo DOWN)"
}

# 前台常驻：持续输出 api / builder / web 日志；Ctrl+C 停止全部应用进程
follow_logs() {
  touch "$LOG_DIR/api.log" "$LOG_DIR/builder.log" "$LOG_DIR/web.log"
  FOLLOW_PID=""
  cleanup_follow() {
    trap - INT TERM
    pkill -f "tail -n 20 -F ${LOG_DIR}/api.log ${LOG_DIR}/builder.log ${LOG_DIR}/web.log" 2>/dev/null || true
    if [[ -n "${FOLLOW_PID:-}" ]]; then
      kill "$FOLLOW_PID" 2>/dev/null || true
    fi
    say "收到退出信号，停止服务…"
    stop_app
    exit 0
  }
  trap cleanup_follow INT TERM

  echo
  say "开发环境已常驻，Ctrl+C 停止全部服务"
  echo "  Web        http://localhost:${WEB_PORT}"
  echo "  API        http://localhost:${API_PORT}/docs"
  echo "  Builder    http://localhost:${BUILDER_PORT}/health"
  echo "  Workspaces ${WORKSPACES_DIR} (volume: ${WORKSPACES_VOLUME})"
  echo

  tail -n 20 -F "$LOG_DIR/api.log" "$LOG_DIR/builder.log" "$LOG_DIR/web.log" 2>/dev/null \
    | awk '
        /^==> .*\/api\.log <==$/ { prefix = "[api] "; next }
        /^==> .*\/builder\.log <==$/ { prefix = "[builder] "; next }
        /^==> .*\/web\.log <==$/ { prefix = "[web] "; next }
        { print prefix $0; fflush() }
      ' &
  FOLLOW_PID=$!
  wait "$FOLLOW_PID" || true
}

START_MODE="${1:-up}"
DETACH=""
if [[ "$START_MODE" == "up" || "$START_MODE" == "start" ]]; then
  if [[ "${2:-}" == "-d" || "${2:-}" == "--detach" ]]; then
    DETACH=1
  fi
fi

case "$START_MODE" in
  up|start)
    ensure_deps
    start_db
    ensure_workspace_volume
    migrate_workspaces
    start_app
    if [[ -n "$DETACH" ]]; then
      echo
      say "启动完成（后台）"
      echo "  Web        http://localhost:${WEB_PORT}"
      echo "  API        http://localhost:${API_PORT}/docs"
      echo "  Builder    http://localhost:${BUILDER_PORT}/health"
      echo "  Workspaces ${WORKSPACES_DIR} (volume: ${WORKSPACES_VOLUME})"
      echo "  日志       .dev/*.log"
      echo "  停止       ./dev.sh down"
    else
      follow_logs
    fi
    ;;
  down|stop)
    stop_app
    ;;
  restart)
    stop_app
    sleep 1
    start_db
    ensure_workspace_volume
    migrate_workspaces
    start_app
    echo
    say "重启完成（后台）"
    echo "  Web        http://localhost:${WEB_PORT}"
    echo "  API        http://localhost:${API_PORT}/docs"
    echo "  Builder    http://localhost:${BUILDER_PORT}/health"
    echo "  日志       .dev/*.log（./dev.sh logs 跟踪输出）"
    ;;
  status)
    status_app
    ;;
  logs)
    name="${2:-api}"
    case "$name" in
      api|web|builder) tail -f "$LOG_DIR/${name}.log" ;;
      *) echo "用法: ./dev.sh logs [api|web|builder]" >&2; exit 2 ;;
    esac
    ;;
  *)
    cat <<'USAGE'
用法: ./dev.sh [up [-d]|down|restart|status|logs [api|web|builder]]
  up       前台启动数据库 + API + Builder + Web，持续输出日志（Ctrl+C 停止应用）
  up -d    后台启动应用（日志写入 .dev/*.log）
  down     停止应用进程（数据库保留）
  restart  后台重启应用
  status   查看服务状态
  logs     跟踪日志
USAGE
    exit 2
    ;;
esac

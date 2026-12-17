#!/usr/bin/env bash
# 一键启动本地开发环境：Postgres/Redis + API + Builder sidecar + Web
# 端口来自 .env（默认 Web 7100 / API 7101 / Builder 7102 / PG 7103 / Redis 7104）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "created .env from .env.example (记得填 LLM_API_KEY)"
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

mkdir -p .dev

echo "==> docker compose up (postgres/redis)"
docker compose -f infra/compose/docker-compose.yml up -d postgres redis

wait_http() {
  local url="$1" name="$2" tries="${3:-60}"
  for _ in $(seq 1 "$tries"); do
    if curl -sf -m 2 "$url" >/dev/null 2>&1; then
      echo "    $name ready: $url"
      return 0
    fi
    sleep 1
  done
  echo "    $name failed to start: $url" >&2
  return 1
}

echo "==> builder sidecar (${BUILDER_PORT:-7102})"
if ! curl -sf -m 2 "http://localhost:${BUILDER_PORT:-7102}/health" >/dev/null 2>&1; then
  ( cd services/builder && nohup npm run dev >"$ROOT/.dev/builder.log" 2>&1 & echo $! >"$ROOT/.dev/builder.pid" )
fi
wait_http "http://localhost:${BUILDER_PORT:-7102}/health" "builder" 40

echo "==> api (${API_PORT:-7101})"
if ! curl -sf -m 2 "http://localhost:${API_PORT:-7101}/api/health" >/dev/null 2>&1; then
  ( cd apps/api && nohup uv run uvicorn app.main:app --port "${API_PORT:-7101}" >"$ROOT/.dev/api.log" 2>&1 & echo $! >"$ROOT/.dev/api.pid" )
fi
wait_http "http://localhost:${API_PORT:-7101}/api/health" "api" 60

echo "==> web (${WEB_PORT:-7100})"
if ! curl -sf -m 2 "http://localhost:${WEB_PORT:-7100}" >/dev/null 2>&1; then
  ( cd apps/web && nohup npm run dev -- --port "${WEB_PORT:-7100}" --strictPort >"$ROOT/.dev/web.log" 2>&1 & echo $! >"$ROOT/.dev/web.pid" )
fi
wait_http "http://localhost:${WEB_PORT:-7100}" "web" 40

cat <<EOF

启动完成：
  Web      http://localhost:${WEB_PORT:-7100}
  API      http://localhost:${API_PORT:-7101}/docs
  Builder  http://localhost:${BUILDER_PORT:-7102}/health
  日志     .dev/*.log
停止：     bash scripts/dev_down.sh
EOF

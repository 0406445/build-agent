#!/usr/bin/env bash
# 停止 dev_up.sh 启动的进程（保留数据库容器与数据）
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

for name in web api builder; do
  pid_file=".dev/${name}.pid"
  if [[ -f "$pid_file" ]]; then
    pid="$(cat "$pid_file")"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      echo "stopped $name (pid $pid)"
    fi
    rm -f "$pid_file"
  fi
done

# 兜底清理本项目的端口进程
pkill -f "vite --port ${WEB_PORT:-7100}" 2>/dev/null || true
pkill -f "uvicorn app.main:app --port ${API_PORT:-7101}" 2>/dev/null || true
pkill -f "tsx watch src/index.ts" 2>/dev/null || true

echo "done. postgres/redis 仍在运行（docker compose down 可停）"

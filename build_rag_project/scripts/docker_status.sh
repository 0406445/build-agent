#!/usr/bin/env bash
# 按分组查看 RAG Studio 的 Docker 资源。
#   make ps      容器：基础服务 / 应用容器
#   make images  镜像：rag-studio/*
set -euo pipefail

docker_bin="${DOCKER_BIN:-docker}"
compose="docker compose -f infra/compose/docker-compose.yml"
mode="${1:-all}"

hr() { printf '%s\n' "------------------------------------------------------------"; }

show_infra() {
  echo "== 基础服务 (compose project: rag-studio) =="
  out="$("$docker_bin" ps -a \
    --filter "label=com.rag-studio.stack=rag" \
    --format 'table {{.Names}}\t{{.Label "com.rag-studio.component"}}\t{{.Status}}')"
  if [ "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" -le 1 ]; then
    echo "  (无；本地开发用 ./dev.sh，容器用 make db-up 启动)"
  else
    printf '%s\n' "$out"
  fi
}

show_compose() {
  echo "== compose 服务 ($($compose config --services 2>/dev/null | tr '\n' ' ')) =="
  $compose ps --format 'table {{.Name}}\t{{.Service}}\t{{.Status}}\t{{.Ports}}' 2>/dev/null || true
}

show_images() {
  echo "== 镜像 (rag-studio/*) =="
  out="$("$docker_bin" images "rag-studio/*" \
    --format 'table {{.Repository}}:{{.Tag}}\t{{.Size}}\t{{.CreatedSince}}')"
  legacy="$("$docker_bin" images \
    --filter "reference=rag-studio-*" \
    --format 'table {{.Repository}}:{{.Tag}}\t{{.Size}}\t{{.CreatedSince}}')"
  if [ "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" -le 1 ] && [ -z "$(printf '%s\n' "$legacy" | tail -n +2)" ]; then
    echo "  (无；make build 后才有)"
  else
    [ "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" -gt 1 ] && printf '%s\n' "$out"
    if [ -n "$(printf '%s\n' "$legacy" | tail -n +2)" ]; then
      echo "  -- 旧命名 (建议删除) --"
      printf '%s\n' "$legacy"
    fi
  fi
}

case "$mode" in
  infra) show_infra ;;
  compose) show_compose ;;
  images) show_images ;;
  all)
    show_infra; hr
    show_compose; hr
    show_images
    ;;
  *)
    echo "usage: $0 [all|infra|compose|images]" >&2
    exit 2
    ;;
esac

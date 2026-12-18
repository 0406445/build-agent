#!/usr/bin/env bash
# 按分组查看本平台的 Docker 资源。
#   make ps     容器树：agent-builder > project-running / agents
#   make images Agent 版本镜像
set -euo pipefail

docker_bin="${DOCKER_BIN:-docker}"
mode="${1:-all}"

project_names=()
project_rows=()
agent_names=()
agent_rows=()
legacy_rows=()

classify() {
  local name="$1" group="$2" status="$3" agent="$4" kind="$5"
  case "$name" in
    agent-builder-agents-*|agent-builder-aegra-*|builder-aegra-*)
      group="agents" ;;
    agent-builder-project-*|agent-builder-postgres|agent-builder-redis|\
    agent-builder-api|agent-builder-web|agent-builder-builder|agent-builder-sidecar)
      group="project-running" ;;
  esac
  case "$group" in
    agents)
      agent_names+=("$name")
      agent_rows+=("$name|${agent:-—}|${kind:-—}|$status")
      ;;
    project-running)
      project_names+=("$name")
      project_rows+=("$name|$status")
      ;;
    *)
      case "$name" in
        builder-*|agent-builder-*) legacy_rows+=("$name|${group:-未分组}|$status") ;;
        *) : ;;
      esac
      ;;
  esac
}

collect() {
  local line name group agent kind status
  while IFS='|' read -r name group agent kind status; do
    [ -n "$name" ] || continue
    classify "$name" "$group" "$status" "$agent" "$kind"
  done < <("$docker_bin" ps -a \
    --format '{{.Names}}|{{.Label "com.agent-builder.group"}}|{{.Label "com.agent-builder.agent-id"}}|{{.Label "com.agent-builder.kind"}}|{{.Status}}')
}

show_containers() {
  collect
  echo "agent-builder"
  if [ ${#project_rows[@]} -eq 0 ]; then
    echo "├── project-running"
    echo "│   └── (无)"
  else
    echo "├── project-running"
    local i
    for i in "${!project_rows[@]}"; do
      IFS='|' read -r name status <<<"${project_rows[$i]}"
      local branch="├──"
      [ "$i" -eq $((${#project_rows[@]} - 1)) ] && branch="└──"
      printf '│   %s %s  %s\n' "$branch" "$name" "$status"
    done
  fi
  if [ ${#agent_rows[@]} -eq 0 ]; then
    echo "└── agents"
    echo "    └── (无；运行时按需启动，空闲后 make gc-runtime 回收)"
  else
    echo "└── agents"
    local i
    for i in "${!agent_rows[@]}"; do
      IFS='|' read -r name agent kind status <<<"${agent_rows[$i]}"
      local branch="├──"
      [ "$i" -eq $((${#agent_rows[@]} - 1)) ] && branch="└──"
      printf '    %s %s  agent=%s kind=%s  %s\n' "$branch" "$name" "${agent:0:8}" "$kind" "$status"
    done
  fi
  if [ ${#legacy_rows[@]} -gt 0 ]; then
    echo "（另有未分组容器，建议 make gc / make gc-runtime 清理）"
    printf '    %s\n' "${legacy_rows[@]}"
  fi
}

show_images() {
  echo "== Agent 版本镜像 (agent-builder/agent:<agent-slug>-v<number>-<short-id>) =="
  out="$("$docker_bin" images "agent-builder/agent" \
    --format 'table {{.Repository}}:{{.Tag}}\t{{.Size}}\t{{.CreatedSince}}')"
  if [ "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" -le 1 ]; then
    echo "  (无；发布/构建后才有)"
  else
    printf '%s\n' "$out"
  fi
}

case "$mode" in
  ps|containers) show_containers ;;
  images) show_images ;;
  all)
    show_containers
    echo
    show_images
    ;;
  *)
    echo "usage: $0 [all|ps|images]" >&2
    exit 2
    ;;
esac

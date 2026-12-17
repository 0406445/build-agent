#!/usr/bin/env bash
# 回归脚本：API pytest -> web build -> agent-template graph 冒烟 [-> E2E]
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WITH_E2E=0
for arg in "$@"; do
  case "$arg" in
    --with-e2e) WITH_E2E=1 ;;
    -h|--help)
      cat <<'H'
用法: bash tests/scripts/regression.sh [--with-e2e]
  依次运行: API pytest, web build, agent-template graph 冒烟
  --with-e2e  追加 apps/api 下的 scripts/e2e_smoke.py（需要 API/Postgres/Docker 已就绪）
任一步骤失败则非零退出，末尾打印 PASSED/FAILED 摘要。
H
      exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

NAMES=(); RESULTS=()
run() {
  local name="$1" dir="$2"; shift 2
  echo "==> $name"
  if (cd "$ROOT/$dir" && "$@"); then RESULTS+=("PASSED"); else RESULTS+=("FAILED"); fi
  NAMES+=("$name")
}

run "api-pytest" apps/api uv run pytest ../../tests/api -q
run "prompt-contract" apps/api uv run pytest ../../tests/prompt -q
run "web-build" apps/web npm run build
run "agent-graph" agent-template uv run python -c "from agent.graph import graph; import json; j=graph.get_graph(xray=True).to_json(); assert j['nodes'] and j['edges']; print(json.dumps(j)[:120])"
[ "$WITH_E2E" = 1 ] && run "e2e-smoke" apps/api uv run python ../../scripts/e2e_smoke.py

echo; echo "===== regression summary ====="
rc=0
for i in "${!NAMES[@]}"; do
  echo "${RESULTS[$i]}  ${NAMES[$i]}"
  [ "${RESULTS[$i]}" = FAILED ] && rc=1
done
[ $rc = 0 ] && echo "RESULT: PASSED" || echo "RESULT: FAILED"
exit $rc

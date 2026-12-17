# tests/

Kiro/QA 的主要工作区。**本目录之外不要改业务代码。**

```
tests/
  api/            # pytest：CRUD / 状态机 / SSE
  web/            # Vitest / Testing Library
  e2e/            # Playwright（等 I2 垂直切片后再解锁）
  fixtures/
    graph/        # agent-template 的 raw xray 与归一化 graph（见其 README）
    api/          # 按 CONTRACTS §2/§9 的响应样例：agent/version/graph_response/error
  scripts/
    regression.sh # 一键回归
```

约定：

- 后端测试用 `pytest`，配置在 `apps/api/pyproject.toml`（`testpaths = ["../../tests"]`）；
- 前端测试跟随 `apps/web` 的 vitest 配置；
- E2E 必须能独立起一套 compose（`--profile full`），不依赖开发者本机状态；
- fixtures 里的 graph 快照以 `agent-template` 的真实 `get_graph(xray=True)` 输出为准。

## 回归

```bash
bash tests/scripts/regression.sh            # api pytest + web build + agent graph 冒烟
bash tests/scripts/regression.sh --with-e2e # 追加 scripts/e2e_smoke.py（需 API/Postgres/Docker）
bash tests/scripts/regression.sh --help
```

任一步骤失败则非零退出，末尾打印 PASSED/FAILED 摘要。API 测试需要 Postgres（默认 `localhost:7103/builder_test`，可用 `TEST_DATABASE_URL` 覆盖）。

## fixtures 来源

- `fixtures/graph/agent_raw_xray.json`：真实 `graph.get_graph(xray=True).to_json()`；
- `fixtures/graph/agent_normalized.json`：用后端 `normalize_graph` 归一化；
- `fixtures/api/*.json`：字段取自 CONTRACTS §2/§9 与 `packages/shared/types.ts`，`graph_response.json` 内嵌上面的归一化图与真实 mermaid、hash。

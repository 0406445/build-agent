---
name: test
description: 当改完代码需要在本地跑最小自检（import、图结构、工具、图 JSON、无 key 场景），或用户要单独测试某个功能/工具/节点/解析逻辑时使用；直接本地跑针对性命令，不 Build、不进调试页。不新建 pytest；完整 Agent 端到端测试才用 self-test。
---

# test

## 何时用

- 每次改完 `agent/`、`agent/tools.py`、`agent/subgraphs/` 或 `langgraph.json`。
- 交付前给出可复现证据。
- **用户要单独测试某个功能 / 工具 / 节点 / 解析逻辑时**（如「测一下附件解析」「验证这个工具」「跑一下这个节点」）：
  直接本地跑针对性验证，不走平台自测、不 Build、不进入调试页。

## 前置条件

- 当前目录是工作区根目录，依赖已安装（`uv sync`）。
- 无 key 也应通过；完整 Agent 的真实模型运行交给 `self-test` 的平台运行时（仅完整 Agent 端到端测试时用）。

## 步骤

1. 语法 / import：

```bash
uv run python -c "import agent.graph, agent.tools; print('import_ok')"
```

2. 图结构（xray）：

```bash
uv run python -c "from agent.graph import graph; j=graph.get_graph(xray=True).to_json(); print(len(j['nodes']), len(j['edges'])); print(sorted(n['id'] for n in j['nodes']))"
```

3. 工具契约：

```bash
uv run python -c "from agent.tools import TOOLS; print([t.name for t in TOOLS])"
```

4. 完整图 JSON 可序列化：

```bash
uv run python -m agent.graph >/dev/null && echo graph_json_ok
```

5. 无 key 场景（模拟构建环境）：

```bash
env -u OLLAMA_API_KEY -u LLM_API_KEY -u LLM_BASE_URL -u LLM_PROVIDER \
  uv run python -c "from agent.graph import graph; print(len(graph.get_graph(xray=True).to_json()['nodes']))"
```

## 单独测试某个功能（直接本地测，不进调试页）

用户只要求测某个功能/工具/节点/解析逻辑时，直接针对它跑本地命令，例如：

```bash
# 测某个工具
uv run python - <<'PY'
from agent.tools import TOOLS
tool = next(t for t in TOOLS if t.name == "your_tool")
print(tool.invoke({"param": "测试输入"}))
PY

# 测解析/纯函数/节点函数：直接 import 后传入样例数据调用
uv run python -c "from agent.wms import parse_dn; print(parse_dn('...'))"
```

- 不需要 Build、不需要 `scripts/platform_selftest.mjs`、不要触发 `self_test` 事件 / 打开调试页；
- 把实际命令和输出写进「本轮总结」的验证行；
- 只有在用户要求测试**完整 Agent 端到端**时，才按 `self-test` skill 运行平台自测。

## 怎么算通过

- 每条命令退出码 0，且输出符合预期：
  - `import_ok`；
  - 节点数 ≥ 2、且与你改动前一致（新建 Agent 基线是 4 节点 4 边）；
  - 工具输出是你预期的列表（没有工具时是 `[]`）；
  - `graph_json_ok`；
  - 无 key 时也能打印节点数。
- 不要把数字当固定值：**先记录改动前基线，再对比改动后**。

> 不要在工作区新建 `tests/` 或 pytest 文件（`tests/` 是平台注入的只读资产）。
> 完整 Agent 真实运行验证（Build + Aegra + SSE，进入调试页）用 `self-test`，且仅在用户明确要求测试完整 Agent 时才运行；单个功能直接在本地测。

## 交付

把命令和实际输出写进「本轮总结」的「验证：」行，例如：

```text
验证：uv run python -c "...get_graph..." -> 4 4 ['__end__','__start__','agent','tools']
```

任一条失败即失败；保留原始错误，不要用「应该可以」代替输出。

## 常见错误

- 在错误目录执行：找不到 `agent/`，先确认当前目录就是工作区根目录。
- 没有 `uv sync`：import 阶段 `ModuleNotFoundError`。
- 无 key 时跑真实 invoke：本地自检不做模型调用，交给 `self-test`。
- 只测 import 不测 `get_graph`：图编译错误漏掉。

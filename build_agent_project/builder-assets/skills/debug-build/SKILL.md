---
name: debug-build
description: 当 build 失败、agent.graph 无法 import、get_graph 为空、或无 API key 环境报错时使用；按 langgraph.json → import → key → 图结构顺序排查。
---

# debug-build

## 何时用

- 平台 build 失败，或本地 `uv run python -c "import agent.graph"` 报错。
- `get_graph()` 节点数异常（只有 `__start__`/`__end__`，或没有子图节点）。
- 明明本地能跑，无 key 的构建环境却失败。

## 前置条件

- 当前目录是工作区根目录，已 `uv sync`。
- 有完整 traceback / 构建日志，先看最后一行错误类型。

## 步骤

1. 查 `langgraph.json` 是否存在、JSON 合法、路径存在：

```bash
test -f langgraph.json && echo json_exists
uv run python -c "import json,os; d=json.load(open('langgraph.json')); print(d['graphs']); print(all(os.path.exists(p.split(':')[0]) for p in d['graphs'].values()))"
```

2. 查 import（不要先碰模型/网络）：

```bash
uv run python -c "import agent.graph, agent.tools; print('import_ok')"
```

3. 查无 key 场景（模拟构建环境）：

```bash
env -u OLLAMA_API_KEY -u LLM_API_KEY -u LLM_BASE_URL -u LLM_PROVIDER \
  uv run python -c "from agent.graph import graph; print(len(graph.get_graph(xray=True).to_json()['nodes']))"
```

4. 查图结构是否为空/丢子图：

```bash
uv run python -c "from agent.graph import graph; j=graph.get_graph(xray=True).to_json(); print(len(j['nodes']), len(j['edges'])); print(sorted(n['id'] for n in j['nodes']))"
```

5. 查工具注册：

```bash
uv run python -c "from agent.tools import TOOLS; print([t.name for t in TOOLS])"
```

## 常见错误对照

| 现象 | 原因 | 修复 |
|---|---|---|
| `FileNotFoundError: langgraph.json` | 工作目录不对 | 确认当前目录是工作区根目录 |
| build 报 graph path 不存在 | `graphs` 路径/变量名写错 | 改成 `./agent/graph.py:graph` 并确认模块级变量 |
| `ModuleNotFoundError` | 没 `uv sync` / 包未安装 | `uv sync`；确认 `pyproject.toml` 的 `packages=["agent"]` |
| `api_key`/401（import 阶段） | 在模块顶层建模型/读 key | 移到节点函数内 + `lru_cache` |
| 节点数只有 2 或 0 | 只 add_node 没连边，或导出的不是编译图 | 补边；确认 `graph = builder.compile()` |
| 没有 `<name>:*` 前缀 | 子图没挂载或挂成了函数 | `builder.add_node("<name>", <name>_graph)` |
| 条件边不生效 | 路由函数返回名与 mapping 不一致 | 返回值必须是 mapping 里的 key 或 `END` |

## 验收

修完后按 `test` skill 的 5 条命令全部通过，并把实际输出写进「本轮总结」的验证行。

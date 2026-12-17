# Agent Builder 平台契约（本地开发版）

平台构建时实际做的事情：

1. 把草稿工作区里的文件复制进临时 Docker 上下文（忽略 `.git/.venv/node_modules/.attachments` 等）；
2. 写入 Dockerfile：`uv pip install --system .`（有 `pyproject.toml` 时）；
3. `docker run` 在无网络容器里 `import` `langgraph.json` 指向的模块，执行
   `graph.get_graph(xray=True).to_json()` 并读取 `NODE_LABELS` / `NODE_DESCRIPTIONS` /
   `EDGE_LABELS` / `EDGE_DESCRIPTIONS`；
4. 读取 workspace 的 `design.json` 落库，并检查设计契约；
5. 通过图校验后版本变为 `draft_validated`，之后才允许 Publish；
6. 运行时 Aegra 容器按平台设置注入：
   `LLM_PROVIDER / LLM_BASE_URL / LLM_MODEL / LLM_API_KEY`
   （以及兼容的 `OLLAMA_BASE_URL / OLLAMA_API_KEY / OLLAMA_MODEL`）。

## 最小项目模板

```text
langgraph.json
pyproject.toml
uv.lock
AGENTS.md
design.json
agent/
  __init__.py
  graph.py
  state.py
  nodes.py
  tools.py
```

## 入口

```json
{
  "dependencies": ["."],
  "graphs": { "agent": "./agent/graph.py:graph" },
  "env": ".env"
}
```

- 新增图：`"<name>": "./agent/<file>.py:<var>"`，变量必须模块级。
- 平台工具页会 `from agent.tools import TOOLS`，必须是 list。

## 状态与工具

- `messages` 用 `add_messages`；
- `TOOLS` 里的工具 `@tool` 装饰，参数/返回带类型，返回 `dict`；
- 工具 `description` 来自 docstring，不要留空；
- 不需要工具时 `TOOLS = []`，不要保留无关示例工具。

## 设计契约

```json
{
  "contract": {
    "outcome": "一句话业务目标",
    "sources_of_truth": [],
    "authority": "",
    "side_effects": [],
    "global_completion": "",
    "out_of_scope": []
  },
  "scenarios": [
    {
      "name": "场景名",
      "disposition": "active",
      "trigger": "",
      "input": "",
      "result": "",
      "boundary": "",
      "acceptance": "",
      "evidence": ""
    }
  ],
  "flows": [
    {
      "scenario": "场景名",
      "stages": [
        {"stage": "阶段名", "input_state": "", "action": "", "accepted_output": "", "failure_wait": "", "next": ""}
      ]
    }
  ],
  "implementation_map": [
    {"stage": "阶段名", "owner": "agent", "status": "done", "evidence": "命令 + 结果摘要"}
  ]
}
```

平台检查：

- `contract.outcome` 不能空（error）；
- 至少一个 active 场景（warning）；
- 每个 active 场景必须有 flow，且 flow 至少一个 stage（error）；
- 每个 stage 要有 implementation_map（warning）；
- `status=needs_realization`（warning）；
- `status=done` 必须有 `evidence`（warning）。

## HITL

- 平台入口图 **不要** `checkpointer=...`；
- `interrupt({...})` 的 payload 只能是 JSON 类型；
- 恢复使用同一 thread，`Command(resume=...)`，节点需幂等。

## 上传

`agentctl-local push --confirm` 会把白名单文件打成 zip，调用：

```text
POST {server}/api/agents/{agent_id}/code/archive
Content-Type: multipart/form-data  (field: file)
X-API-Key: <CONTROL_PLANE_TOKEN>   (如平台开启)
```

平台侧限制：zip ≤ 20MB、≤ 500 个文件、解压 ≤ 100MB；拒绝绝对路径、`..`、symlink；
`.env*`、缓存目录、白名单外文件不会进入工作区。

---
name: local-agent
description: 在本地用 AI 工具开发要上传 Agent Builder 的 LangGraph Agent。只管生成平台可读取、可构建、可运行的项目结构；写完用 agentctl-local check 自检，再用 agentctl-local push 上传。
---

# local-agent

## 何时用

- 用户本地已有（或要新建）一个 Agent 项目，准备上传到 Agent Builder 平台；
- 用 Claude Code / OpenCode / Cursor 等本地工具读写本地文件，需要保证产物符合平台构建/运行契约；
- 用户说「帮我按平台要求改这个 Agent」「检查能不能上传」「上传到平台」。

**不负责**：创建平台 Agent、需求确认、Build、发布、回滚——这些由平台 UI/API 完成，不要自己调用平台接口绕过。

## 命令入口

安装：`uv tool install agentbuilder-offline`（或 `pipx install agentbuilder-offline`），安装后命令是
`agentctl-local`（别名 `agentbuilder-local`）。仓库内也可以直接用 `./offline/cli/agentctl ...`。
下面统一写 `agentctl-local`；未安装时可用 `uv tool run --from agentbuilder-offline agentctl-local ...`。

### 命令速查

```bash
# 初始化：复制最小模板 + 写 .agentbuilder/agent.json；已有项目需 --force 才覆盖
agentctl-local init ./my-agent --name "报销助手" [--agent-id <id>] [--server <url>]

# 自检：静态契约 + 本地 import/get_graph/TOOLS（会移除 LLM_*/OLLAMA_* 环境变量）
# 首次或改了依赖先执行 uv sync / uv lock；没有 uv 时加 --no-runtime 只做静态检查
agentctl-local check [path] [--no-runtime] [--json]   # 失败退出码非 0

# 打包：默认 <项目>/agent-bundle.zip，可 -o 指定输出；用于检查即将上传的内容
agentctl-local pack [path] [-o agent-bundle.zip] [--json]

# 上传：必须先 --dry-run 预览，用户确认后再 --confirm；会覆盖平台草稿工作区
agentctl-local push [path] --agent-id <id> [--server <url>] [--token <api-key>] --dry-run
agentctl-local push [path] --agent-id <id> [--server <url>] --confirm
```

- `path` 不传时向上查找 `langgraph.json` / `.agentbuilder/`；`--json` 可放在命令任意位置；
- `push --dry-run` 只本地打包并列出文件，不请求服务器；`--confirm` 才
  `POST /api/agents/:id/code/archive`，成功后把 `agent_id`/`server` 写入 `.agentbuilder/agent.json`；
- 平台开启鉴权时 `push` 必须带 token（`--token` 或环境变量），不要从 `.env` 读取或打印 token。

环境变量：

- `AGENT_BUILDER_URL`：平台 API，默认 `http://localhost:7101/api`
- `AGENT_BUILDER_TOKEN`：对应 `X-API-Key`（平台开启鉴权时需要）
- `AGENT_BUILDER_AGENT_ID`：默认 agent id（也可 `--agent-id` 或 `.agentbuilder/agent.json`）

### 典型完整流程

```bash
agentctl-local init ./my-agent --name "报销助手"
# 用本地 AI 工具按下面硬规则改 agent/
cd my-agent
uv sync
agentctl-local check
agentctl-local push --agent-id <id> --server "$AGENT_BUILDER_URL" --dry-run
agentctl-local push --agent-id <id> --server "$AGENT_BUILDER_URL" --confirm
# 然后去平台 UI：需求确认 → Build → 图校验 → Publish
```

## 硬规则（平台契约）

1. **目录固定**：`langgraph.json`、`pyproject.toml`、`uv.lock`、`AGENTS.md`、`design.json`、
   `agent/{__init__,graph,state,nodes,tools}.py`。不要依赖 `skills/`、`scripts/`、`tests/`。
2. **`langgraph.json`**：`dependencies` 保持 `["."]`；`graphs` 的 value 是 `模块路径:模块级变量名`，
   例如 `"agent": "./agent/graph.py:graph"`；图对象必须模块级导出。
3. **`agent/graph.py`**：必须导出 `graph`、`NODE_LABELS`、`NODE_DESCRIPTIONS`、`EDGE_LABELS`
   （可选 `EDGE_DESCRIPTIONS`）。key 是真实节点 id；value 用业务动作名，不写技术名。
4. **`agent/tools.py`**：必须导出 `TOOLS = [...]`；工具用 `@tool`，参数/返回写类型，返回 `dict`；
   没有工具时保持 `TOOLS = []`。
5. **import 阶段不读密钥、不建连接、不实例化模型**：没有 `LLM_API_KEY` / `OLLAMA_API_KEY` 时
   `import agent.graph` 和 `get_graph()` 也必须成功。模型在节点函数里懒加载并 `lru_cache`。
6. **模型环境变量**用平台注入的 `LLM_PROVIDER / LLM_BASE_URL / LLM_MODEL / LLM_API_KEY`
   （兼容 `OLLAMA_*`），不要写死 key、base_url 或模型名。
7. **平台入口的图不要绑定 checkpointer**：Aegra 会注入 Postgres checkpointer；HITL 用
   `interrupt()`，payload 必须可 JSON 序列化，恢复要幂等。
8. **依赖只写 `pyproject.toml`**，并同步更新 `uv.lock`；平台容器会执行 `uv pip install --system .`。
9. **不写/不上传 `.env` 和任何密钥**；打包白名单只有 `agent/`、`langgraph.json`、`pyproject.toml`、
   `uv.lock`、`.gitignore`、`AGENTS.md`、`design.json`。
10. **`design.json`** 尽量维护：`contract.outcome`、active `scenarios`、每个场景的 `flows` 与
    `implementation_map`；`status=done` 要带 `evidence`。

## 工作流

1. 读当前项目文件（`langgraph.json`、`agent/`、`AGENTS.md`、`design.json`）和用户需求；
2. 只改 Agent 工程文件，按上面硬规则补齐结构；
3. 运行 `agentctl-local check`（失败保留原始错误并修复；`--json` 便于解析）；
4. 用户要求上传时：
   - 先 `agentctl-local push --agent-id <id> --dry-run` 展示文件清单；
   - 用户确认后 `agentctl-local push --agent-id <id> --confirm`；
5. 上传完成后告诉用户去平台 UI 做需求确认、Build、图校验和发布；**不要自动发布、不要自动确认需求**。

## 输出格式

每轮固定三段：

- **改动**：改了哪些文件/结构；
- **自检**：`agentctl-local check` 的真实结果（通过/失败 + 关键输出）；
- **下一步**：一个具体动作（修复/预览上传/去平台 Build）。

## 常见错误

| 现象 | 处理 |
|---|---|
| `LANGGRAPH_JSON_INVALID` / `GRAPH_FILE_MISSING` | 修 `langgraph.json` 或文件路径 |
| `TOOLS_FILE_MISSING` / `agent.tools 必须导出列表 TOOLS` | 在 `agent/tools.py` 补 `TOOLS` |
| import 时要求 API key / 建连接 | 把模型初始化移进节点函数并懒加载 |
| 图绑了 checkpointer | 删掉，平台入口图交给 Aegra 注入 |
| 上传后设计卡缺失 | 确认 `pack` 含 `design.json`，且服务端已加入白名单 |
| 上传后依赖缺失 | 把依赖写进 `pyproject.toml` 并 `uv lock` |

## 参考

- `references/platform-contract.md`
- `docs/LOCAL_AGENT.md`

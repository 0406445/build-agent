# Local Agent（本地 Agent 开发 CLI）

> 用本地 AI 工具读写项目文件，产出 Agent Builder 能直接构建、运行的 LangGraph Agent；检查通过后一键上传到平台草稿工作区。

## 1. 定位

```text
本地 AI 工具 + skills/local-agent
        ↓ 读写本地文件
agentctl-local init / check / pack
        ↓ 校验平台契约
agentctl-local push --confirm
        ↓ zip 上传
平台 workspace
        ↓
平台 UI：需求确认 → Build → 图校验 → Publish → Run Chat
```

本地不跑 Docker、不跑 Aegra，也不自动发布。

## 2. 安装

```bash
uv tool install agentbuilder-offline
# 或 pipx install agentbuilder-offline
```

安装后命令：`agentctl-local`（别名 `agentbuilder-local`）。
仓库内可用 `offline/cli/agentctl`，行为一致。

## 3. 命令

### init

```bash
agentctl-local init ./my-agent --name "报销助手"
# 可选写入平台信息
agentctl-local init ./my-agent --name "报销助手" \
  --agent-id <agent_id> --server http://localhost:7101/api
```

复制最小模板（`agent/`、`langgraph.json`、`pyproject.toml`、`uv.lock`、`AGENTS.md`、`.gitignore`），
写 `.agentbuilder/agent.json`（本地配置，不上传）。

### check

```bash
agentctl-local check
agentctl-local check ./my-agent --json
agentctl-local check --no-runtime   # 只做静态检查
```

静态检查：

- `langgraph.json` 合法、`graphs` 非空、指向文件存在、`dependencies` 建议 `["."]`；
- `agent/`、`agent/tools.py`、`pyproject.toml` 存在；
- `design.json` 检查（缺目标/场景无 flow/stage 未映射/done 缺 evidence 等提醒）；
- 存在 `.env` 时提醒不会打包。

运行时检查（在项目目录执行 `uv run python`，并移除 `LLM_*` / `OLLAMA_*` 环境变量）：

- `import` `langgraph.json` 指向的每个图，执行 `get_graph(xray=True)`；
- `from agent.tools import TOOLS` 必须导出列表；
- 检查 `NODE_LABELS` / `EDGE_LABELS`（缺失提醒）。

任何 error 退出码非 0；warning 不阻断。

### pack

```bash
agentctl-local pack
agentctl-local pack -o /tmp/my-agent.zip
```

默认输出 `<项目>/agent-bundle.zip`。只包含运行时代码，排除 `.env*`、缓存、`skills/`、
`scripts/`、`tests/`、`.agentbuilder/`。

### push

```bash
agentctl-local push --agent-id <id> --dry-run
agentctl-local push --agent-id <id> --confirm
```

- `--dry-run`：只在本地打包并列出文件，不请求服务器；
- `--confirm`：`POST /api/agents/:id/code/archive`，multipart 字段 `file`；
- 鉴权：`--token` 或 `AGENT_BUILDER_TOKEN`，发送 `X-API-Key`；
- 成功后把 `agent_id` / `server` 记入 `.agentbuilder/agent.json`。

## 4. 平台契约（Skill 约束内容）

- 目录：`agent/{__init__,graph,state,nodes,tools}.py` + `langgraph.json` + `pyproject.toml` +
  `uv.lock` + `AGENTS.md` + `design.json`；
- `langgraph.json`：`"graphs": {"agent": "./agent/graph.py:graph"}`，图对象模块级导出；
- `agent/graph.py` 导出 `graph`、`NODE_LABELS`、`NODE_DESCRIPTIONS`、`EDGE_LABELS`；
- `agent/tools.py` 导出 `TOOLS`；工具返回 `dict`；
- import 阶段不读 key、不建连接、不实例化模型；模型从 `LLM_*` / `OLLAMA_*` 环境变量懒加载；
- 平台入口图不绑 checkpointer（Aegra 注入）；
- HITL 用 `interrupt()`，payload 可 JSON 序列化，恢复幂等；
- 依赖写进 `pyproject.toml` 并更新 `uv.lock`；
- 不提交密钥，`.env` 不上传。

## 5. 服务端接口

```text
POST /api/agents/:id/code/archive
Content-Type: multipart/form-data
field: file (zip)
X-API-Key: <CONTROL_PLANE_TOKEN>  # 可选
```

限制：zip ≤ 20MB、≤ 500 文件、解压 ≤ 100MB；拒绝绝对路径、`..`、symlink；
只保留运行时白名单；兼容整个项目压缩在单个顶层目录下。

## 6. 发布 CLI 到 PyPI

```bash
cd offline
cp .env.publish.example .env.publish
# 填 UV_PUBLISH_TOKEN
./scripts/publish.sh --dry-run
./scripts/publish.sh
./scripts/publish.sh --test
```

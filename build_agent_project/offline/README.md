# Offline — 本地 Agent 开发套件

这个目录放本地开发 Agent 用的全部资产，不依赖服务端源码：

```text
offline/
  cli/agentctl              # 独立本地 CLI（等价于安装后的 agentctl-local）
  local_agent/              # 模板 / 契约检查 / 打包 / 上传
  skills/local-agent/       # 本地 AI 工具 Skill：约束平台可运行的 LangGraph 结构
  docs/LOCAL_AGENT.md       # 完整说明
  tests/test_local_agent.py
  scripts/publish.sh
```

职责边界：

> 本地 Skill + AI 工具负责「写对」，CLI 负责「检查并上传」，平台负责「创建 / 需求确认 / Build / 发布 / 运行」。

## 安装（PyPI）

包名：`agentbuilder-offline`；命令：`agentctl-local`（也提供 `agentbuilder-local`）。

```bash
uv tool install agentbuilder-offline
# 或 pipx install agentbuilder-offline
```

仓库内也可以直接：

```bash
./offline/cli/agentctl check ./my-agent
```

## 快速开始

```bash
# 1. 初始化本地项目（复制最小模板）
agentctl-local init ./my-agent --name "报销助手"

# 2. 用自己的 AI 工具按 local-agent skill 改代码

# 3. 本地契约检查 + import 自检（不需要 API key）
agentctl-local check

# 4. 打包检查
agentctl-local pack

# 5. 上传到平台 Agent 草稿工作区（先在平台创建 Agent 拿到 id）
agentctl-local push --agent-id <agent_id> \
  --server "${AGENT_BUILDER_URL:-http://localhost:7101/api}" \
  --dry-run

agentctl-local push --agent-id <agent_id> \
  --server "${AGENT_BUILDER_URL:-http://localhost:7101/api}" \
  --confirm
```

上传完成后去平台 UI：确认需求 → Build → 查看流程图/校验 → 发布。

## 环境变量

| 变量 | 说明 |
|---|---|
| `AGENT_BUILDER_URL` | 平台 API 根地址，默认 `http://localhost:7101/api` |
| `AGENT_BUILDER_TOKEN` | `X-API-Key`（平台配置了 `CONTROL_PLANE_TOKEN` 时需要） |
| `AGENT_BUILDER_AGENT_ID` | 默认 Agent id |

`push --confirm` 成功后会把 `agent_id` / `server` 记到项目 `.agentbuilder/agent.json`（不会上传）。

## 打包白名单

只上传平台运行时代码：`agent/`、`langgraph.json`、`pyproject.toml`、`uv.lock`、`AGENTS.md`、
`design.json`、`.gitignore`。自动排除 `.env*`、`.venv`、`.git`、缓存目录、`skills/`、`scripts/`、
`tests/`、`.agentbuilder/`。

## Skill

`skills/local-agent/SKILL.md`：

- 限制 LangGraph 目录/入口/工具/`design.json`/无 key import/Aegra checkpointer 等平台契约；
- 改完必须运行 `agentctl-local check`；
- 上传前先 `--dry-run`，用户确认后 `--confirm`；
- 不自动确认需求、不自动发布、不读取/输出密钥。

## 发布到 PyPI

```bash
cd offline
cp .env.publish.example .env.publish
# 编辑 .env.publish，填入 UV_PUBLISH_TOKEN
./scripts/publish.sh --dry-run          # 只构建 + 检查
./scripts/publish.sh                    # 正式 PyPI
./scripts/publish.sh --test             # TestPyPI
```

`.env.publish` 已被 gitignore；脚本会自动读取，不会打印 token。

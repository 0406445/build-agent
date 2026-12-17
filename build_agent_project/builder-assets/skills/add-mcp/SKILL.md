---
name: add-mcp
description: 当用户想把外部 MCP server 的工具接入 Agent 时使用；当前平台暂不支持 MCP 工具注册，本 Skill 只说明限制与替代方案，不要自行接入。
---

# add-mcp（当前平台暂不支持）

> **结论：当前平台暂不支持 MCP。** 不要自行 `uv add langchain-mcp-adapters`，不要改 `TOOLS` 的语义，
> 不要在 import 阶段连 MCP server。先告诉用户限制，再给替代方案。

## 为什么

- 平台通过**同步** import `agent/tools.py:TOOLS` 枚举工具（工具页 / tool_test / 构建期检查）；
- 目前没有 MCP 工具的注册契约（没有 server 配置表、鉴权注入、工具名前缀规则）；
- 模板未安装 MCP 相关依赖。

## 用户坚持要接时怎么说

1. 说明当前平台暂不支持 MCP 工具注册，需要平台侧先补契约；
2. 给出替代方案：把要用的能力写成 `agent/tools.py` 里的普通 `@tool`（见 `add-tool`），
   工具内部可以调用那个外部服务的 HTTP API；密钥只从环境变量读；
3. 如果只是「想复用现成 MCP 工具定义」，仍按上面第 2 条重写为本地工具。

## 禁止

- 不要在 Agent 代码里新增 MCP 依赖；
- 不要把 token 写进代码、`design.json`、`AGENTS.md`；
- 不要在模块顶层 `await get_tools()` 或建连接；
- 不要为了「先占位」把示例工具塞进 `TOOLS`。

## 验收

```bash
uv run python -c "import agent.tools; print('import_ok')"
uv run python -c "from agent.tools import TOOLS; print([t.name for t in TOOLS])"
# 期望：import_ok，TOOLS 与改动前一致
```

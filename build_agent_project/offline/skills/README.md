# Skills

| Skill | 用途 |
|---|---|
| `local-agent` | 本地用 AI 工具开发平台 Agent：约束 LangGraph 工程结构、check 自检、打包上传 |

`local-agent` 使用 `agentctl-local`（`uv tool install agentbuilder-offline` 后可用）；仓库内也可用
`offline/cli/agentctl`。

平台创建 Agent、需求确认、Build、发布仍由平台 UI/API 完成，本地 Skill 不自动执行这些写操作。

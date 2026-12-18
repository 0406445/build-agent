# Skills 索引

每个目录一篇 `SKILL.md`，按需加载；先看 `AGENTS.md` 的 Intent Routing 表。

| Skill | 何时用 |
|---|---|
| `agent-build` | 新建 Agent 或大改业务流程（五阶段推进） |
| `design-agent` | 梳理业务场景与流程，写 `design.json` |
| `realize-agent` | 把场景/Stage 映射成节点、工具、子图、state |
| `review-graph` | 交付前自审节点职责 / 分支隔离 / 子图拆分 |
| `add-tool` | 给 Agent 增加一个 Python `@tool` |
| `add-hitl` | 给图加人工审批 interrupt/resume |
| `add-rag` | 用本地知识库做检索工具（不依赖向量库） |
| `add-mcp` | 了解 MCP 限制（当前平台不支持自行接入） |
| `set-env` | 设置/修改/删除 Agent 运行时环境变量（env） |
| `create-subgraph` | 把一段固定流程拆成可下钻子图 |
| `create-agent` | 新建子 Agent 模块，让主模块通过子图/工具调用（多 Agent 协作） |
| `split-graph` | 主图过大或用户明确要求拆分时，拆分子图/子模块 |
| `debug-build` | build / import / get_graph 失败时排查 |
| `test` | 本地自检：import、图结构、工具、图 JSON；单独测某个功能/工具/节点直接本地跑命令（不 Build、不进调试页） |
| `self-test` | 仅用户明确要求测试完整 Agent 端到端时：Build + 真实运行时跑一条消息（进入调试页） |
| `publish` | 发布前检查（发布动作由用户在界面完成） |

> 所有 skill 里的命令都在**当前工作区根目录**执行；不要 `cd` 到 `agent-template`。

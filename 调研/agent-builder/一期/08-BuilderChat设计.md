# 一期 08：Builder Chat 设计

> 一期确定：**Builder Chat 是核心**。  
> **但核心不是“记住 LangGraph”，而是需求引导/审核/闭环/流程控制；coding agent 只是执行层。**  
> 需求与门禁见 [`11-Builder流程与需求引导.md`](./11-Builder流程与需求引导.md)；本文讲执行层（SDK/沙箱/工具/UI）。  
> 草稿/发布/回滚见 [`12-草稿与发布.md`](./12-草稿与发布.md)。  
> 运行 Chat（和已构建 Agent 对话）见 `07-Chat实现方案.md`。

---

## 1. 两个 Chat 的区别

| Chat | 作用 | 后端 |
|---|---|---|
| **Builder Chat** | 让 coding agent 写/改 LangGraph 代码 | OpenCode / Claude Code / Codex SDK |
| **Run Chat** | 和构建好的 Agent 对话 | Aegra + LangGraph |

Builder Chat 不是“生成 GraphSpec”，而是**在真实代码仓库里改代码**。

---

## 2. 执行层：Skill 为主，知识库为辅

> **注意：这是“代码执行层”的设计，不是 Builder 的主流程。**  
> Builder 的主流程是需求引导/审核/闭环（见 `11`）；这里只解决“怎么写代码”。

不要把所有 LangGraph API 文档丢给 RAG 让模型猜。推荐分层：

| 层 | 放什么 | 作用 |
|---|---|---|
| **项目模板 + AGENTS.md** | 项目结构、版本、命令、禁止事项、LangGraph 约定 | 底座，始终加载 |
| **Skill** | “怎么做一件事”的步骤、代码骨架、校验、常见错误 | 主路径，按需加载 |
| **知识库/RAG** | 官方文档、示例、错误目录、长尾 API | 补充，按需检索 |
| **工具/校验** | `build`、`get_graph`、`run_test`、`inspect` | ground truth，必须跑 |

> **Skill 是主路径，知识库是补充，工具是裁判。**

---

## 3. Coding Agent SDK 选型

| SDK | 适合 | 风险 |
|---|---|---|
| **OpenCode** | 开源、provider 相对开放、可接 Ollama/OpenAI 兼容、有 server/SDK/MCP | 质量取决于模型；生态较新 |
| **Claude Code SDK** | 代码 agent 体验强；工具/权限/session 成熟 | 绑定 Anthropic/商业；不完全开源 |
| **Codex SDK** | OpenAI 生态、代码能力强 | 绑定 OpenAI；开源/自托管弱 |

**一期建议：**

- 主后端：**OpenCode**；
- 抽象 `BuilderBackend` 接口；
- Claude Code / Codex 作为可选适配器；
- 前端不绑死某个 SDK。

---

## 4. 架构

```text
Builder UI（Chat + Code/Diff + Graph Preview）
  → FastAPI
  → Builder Runtime（Node sidecar）
  → OpenCode SDK / Claude Code SDK / Codex SDK
  → 沙箱工作区（每个 draft 一个容器/目录）
  → 平台 MCP 工具：
       build       构建镜像 + import graph 校验
       get_graph   get_graph(xray=True).to_json()
       run_test    冒烟运行
       publish     创建版本
       inspect     当前安装版本的 API/签名
```

关键：

1. **Builder Runtime 独立进程/容器**，不塞进 FastAPI；
2. coding agent 只改工作区文件，不碰宿主机；
3. `build` 是平台工具，不是 agent 自己 `docker build`；
4. `publish` 必须人工确认；
5. 每个 draft 一个 workspace + git/snapshot，支持 diff/回滚。

---

## 5. 工作区与模板

每个 draft 从模板开始：

```text
agent-template/
  AGENTS.md
  langgraph.json
  pyproject.toml
  agent/
    graph.py
    tools.py
  tests/
  docs/langgraph/
  skills/
```

`AGENTS.md` 写死：

- 当前 LangGraph/LangChain 版本；
- 状态怎么写；
- 工具怎么注册；
- 必须跑 `make build` / `make graph` / `make test`；
- 不允许把密钥写进代码；
- 不允许改 `langgraph.json` 入口格式；
- 不允许发明不存在的 API。

工作区：

- git init；
- 每轮修改可 commit/snapshot；
- diff；
- 回滚；
- 发布时把 workspace 打成 image。

---

## 6. Skill 设计

建议 6-8 个：

```text
skills/
  langgraph-create-agent/SKILL.md
  langgraph-add-tool/SKILL.md
  langgraph-add-mcp/SKILL.md
  langgraph-add-rag/SKILL.md
  langgraph-add-hitl/SKILL.md
  langgraph-create-subgraph/SKILL.md
  langgraph-wrap-subgraph-as-tool/SKILL.md
  langgraph-split-graph/SKILL.md
  langgraph-debug-build/SKILL.md
  langgraph-test/SKILL.md
  langgraph-publish/SKILL.md
```

每个 Skill 包含：

1. 什么时候用；
2. 前置条件；
3. 步骤；
4. 代码骨架；
5. 要运行的命令；
6. 校验方式；
7. 常见错误；
8. 不要做什么。

原则：

- 短、准、按需加载；
- 和代码版本一起管理；
- 不写百科；
- 不替代 `AGENTS.md`。

---

## 7. 知识库/RAG 怎么用

只放长尾：

- LangGraph/LangChain 官方文档；
- 版本变更；
- 典型错误；
- 示例代码；
- 内部最佳实践。

要求：

- chunk 带 `version`、`module`、`source_url`；
- 检索按当前安装版本过滤；
- 回答带引用；
- agent 拿到文档后用 `inspect`/`python -c` 验证；
- 不要用 RAG 结果直接生成代码而不校验。

**MVP 可以先不做向量库**：精选文档放 repo 的 `docs/langgraph/`，coding agent 用 `grep`/读文件即可。

---

## 8. 平台工具（MCP）

```text
build          构建 Docker；import graph；返回日志/成功失败
get_graph      返回 graph_json + mermaid（含子图）
graph_validate 子图 schema/边/可达性校验
run_test       用示例输入跑一次；返回状态/Trace
list_tools     列出 agent/tools.py:TOOLS + MCP 工具
tool_test      单工具测试（不经 LLM）
publish        创建版本（人工确认）
inspect        langgraph 版本、API 签名、组件列表
```

工具/子图细节见 [`09-工具与图的拆分.md`](./09-工具与图的拆分.md)；运行验证环境见 [`10-运行验证环境.md`](./10-运行验证环境.md)。

- `build`/`run_test` 在独立 builder/sandbox 里跑；
- **`run_test` 必须真正启动 Aegra sandbox、发一条消息、收 SSE**，不是只 import；
- 不给 coding agent Docker socket；
- `publish` 需要 UI 确认；
- `get_graph` 用 `get_graph(xray=True).to_json()`；
- `inspect` 用 `python -c`/`inspect.signature` 给 ground truth；
- 验证环境/清理/日志见 `10-运行验证环境.md`。

---

## 9. 上下文组装

每一轮给 coding agent：

```text
System prompt
+ AGENTS.md
+ 当前选中的 Skill
+ 当前文件/最近 diff
+ 最近 build/test 结果
+ 可选：知识库片段（带版本/引用）
```

不要每轮塞全部文档。  
**Skill 按需加载，知识库按需检索，构建/测试结果必带。**

---

## 10. Builder Chat UI

```text
┌─────────────────────────────────────────────────────────────┐
│ Chat（左）              │ 需求/设计/验证（右）               │
│                         │                                    │
│ Builder: 我理解你要...  │ [需求卡]                           │
│ Builder: 还差 3 个问题  │  目标/输入/输出/工具/约束          │
│ 用户: ...               │ [设计卡]                           │
│ Builder: 方案如下...    │  节点/工具/流程/子图               │
│ [确认需求] [确认方案]   │ [验证卡]                           │
│                         │  Build/Graph/Runtime/Smoke         │
│                         │ [Graph 预览]                       │
├─────────────────────────┴────────────────────────────────────┤
│ Code/Diff（二级） | 日志 | Trace | Publish | Rollback         │
└─────────────────────────────────────────────────────────────┘
```

- Chat 里显示工具调用：`write_file`、`build`、`get_graph`、`run_test`；
- 右侧优先：需求卡/待确认问题/假设/验收标准/设计卡/验证卡；
- 需求/方案未确认，构建按钮禁用；
- Code/Diff 是二级 Tab；
- 构建成功自动刷新图；
- 试跑失败，agent 继续修；
- 发布前人工确认；
- 版本/回滚。

---

## 11. 端到端流程

```text
1. 新建 Agent / Draft
2. 用户 Chat：“做一个订单查询 Agent，带物流工具”
3. Builder 追问/总结 → Requirement Brief
4. Builder 审核：缺失/矛盾/非目标/验收 → Closure Checklist
5. Builder 出 Design：节点/工具/流程/子图
6. 用户确认需求 + 方案（门禁）
7. 从模板创建 workspace
8. coding agent 读 AGENTS.md + skill + Brief/Design
9. 改 graph.py/tools.py
10. 调 build 工具（只生成草稿）
11. 构建成功 → get_graph → 右侧图刷新
12. run_test → 启动 sandbox Aegra + 发消息 + 收 SSE
13. 失败 → 日志/Trace 回给 Builder 继续修
14. 用户确认 → publish（创建 release，切生产）
15. 进入 Run Chat，用生产 Aegra 跑
```

---

## 12. 护栏

1. **沙箱**
   - 每 draft 一个容器；
   - 非 root、无宿主机挂载、无 Docker socket；
   - 网络 allowlist；
   - 资源/时间限制。
2. **发布门禁**
   - `build` 成功；
   - `import graph` 成功；
   - `get_graph()` 成功；
   - `run_test` 通过；
   - 人工确认。
3. **成本**
   - 限制 turn/token/构建次数；
   - Builder 模型和 Runtime 模型分开；
   - 失败重试上限。
4. **版本**
   - git/snapshot；
   - image digest；
   - 回滚。

---

## 13. 一期范围

做：

- Builder Chat（OpenCode 主后端）；
- 模板 + AGENTS.md + 6-8 个 Skill；
- 沙箱 workspace；
- build/get_graph/run_test/publish 工具；
- Chat + Code/Diff + Graph 三栏；
- 版本/回滚；
- 发布后进入 Run Chat。

不做：

- 多 Agent；
- Dashboard；
- 高级 RAG 平台；
- Langflow；
- 可视化拖拽编辑；
- 多租户/SSO。

---

## 14. 验收

| # | 场景 | 通过标准 |
|---|---|---|
| 1 | Chat 生成 | 一个简单 LangGraph Agent 能写出来 |
| 2 | 改代码 | diff 可见；可回滚 |
| 3 | build | 成功；失败可读日志 |
| 4 | get_graph | 图正确刷新 |
| 5 | run_test | 能跑；失败能继续修 |
| 6 | publish | 人工确认；版本创建 |
| 7 | 回滚 | 旧版本可切回 |
| 8 | 安全 | 沙箱；无宿主密钥/Docker socket |
| 9 | 成本 | 有 turn/token/build 上限 |
| 10 | 成功率 | 模板任务构建成功率可接受（先定基线） |

---

## 15. 风险

| 风险 | 缓解 |
|---|---|
| SDK 变动 | `BuilderBackend` 抽象；固定版本 |
| 模型写错代码 | Skill + AGENTS.md + build/test 门禁 |
| 沙箱逃逸 | 容器隔离；无 host mount；资源限制 |
| 成本高 | turn/token/build 上限；强模型只用于 Builder |
| 生成不可复现 | snapshot/diff/版本 |
| 知识库过期 | 版本元数据；工具验证 |

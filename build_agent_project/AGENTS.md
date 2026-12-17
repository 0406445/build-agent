# AGENTS.md

> 所有 coding agent（OpenCode/Frontend/Backend/Agent Template/Kiro）必须读本文。  
> 目标：共享工作区并行开发，不互相踩文件。

---

## 1. 开工前必读

1. `README.md`
2. `docs/CONTRACTS.md`
3. `docs/TASKS.md`
4. 本文

---

## 2. 绝对规则

1. **不使用 worktree，不切分支**；共用当前目录。
2. **只改自己负责的目录**（见 README）。
3. **同一文件同一时间只能一个 agent 改**。
4. **契约只由 Contract/Integration 改**；其他人只读。
5. **不要改别人的目录**；需要时先说明，由 Integration 串行安排。
6. **不要提交 secrets**；用 `.env`/环境变量。
7. **不要 `git push`/发布**，除非任务明确要求。
8. **不要删除/覆盖别人的未提交改动**。

---

## 3. 文件所有权

| 目录 | 所有者 |
|---|---|
| `docs/contracts/`、`packages/shared/` | Contract |
| `apps/api/`、`services/` | Backend |
| `apps/web/` | Frontend |
| `agent-template/`、`agent-template-min/`、`builder-assets/` | Agent Template |
| `tests/`、`fixtures/` | Kiro/QA |
| `infra/`、根 README、非契约 docs | Integration |

---

## 4. 任务流程

### 4.1 从 my-work-space 领取

```bash
export MWS_BASE_URL=http://117.72.31.12:6850
export MWS_PROJECT_ID=62
mws doctor
mws candidates --json
mws show agent-builder-308 --json
mws status agent-builder-308 "调研中"
```

规则：

1. **一次只领取一个任务**；
2. 只做任务描述里的范围；
3. 开始前写 `workpad`（计划/验收）；
4. 依赖没满足 → 不做，标记 blocked；
5. 不抢别人正在做的任务；
6. **不能做超出任务的功能**；
7. 完成后 `测试中 → 已完成 → 待验收`；
8. 在 workpad 记录验证命令/结果。

### 4.2 本地流程

1. 在 `docs/TASKS.md` 找到远程 ID 映射；
2. 确认依赖/契约；
3. 只改负责目录；
4. 本地跑测试/构建；
5. 更新 workpad + 状态；
6. 告诉 Integration 完成；
7. 等 Integration commit/验收。

> 不要一次做太多；一个任务一个可验证的改动。

---

## 5. 契约优先

- API/DB/类型/Graph/状态机以 `docs/CONTRACTS.md` 为准；
- 需要改契约：先告诉 Contract/Integration，不要自己改；
- 前端/后端都按契约写，不互相猜字段；
- 契约变更后，相关 agent 重新拉取/适配。

---

## 6. 代码规范

- TypeScript strict；Python type hints；
- 小函数、明确命名；
- 不引入不必要依赖；
- 错误处理明确；
- 日志脱敏；
- 不写死密钥/URL；
- 前端不用 Next.js；后端不用 GraphSpec。

---

## 7. 测试

每个任务至少：

- 后端：pytest（单元/接口）；
- 前端：组件测试或手动验收；
- Agent 模板：`build` + `get_graph` + smoke；
- 跨模块：E2E。

提交前跑：

```bash
# 后端
pytest

# 前端
npm test
npm run build

# Agent 模板
python -c "from agent.graph import graph; print(graph.get_graph().to_json())"
```

---

## 8. 禁止

- 改 `docs/contracts/`（除非你是 Contract）；
- 改 `apps/web/`（除非你是 Frontend）；
- 改 `apps/api/`（除非你是 Backend）；
- 改 `agent-template/`（除非你是 Agent Template）；
- 在 API 进程里 import 用户代码；
- 给 coding agent Docker socket/宿主机挂载；
- 跳过验证直接发布；
- 把 Build 当发布。

---

## 9. Kiro 专用

- 独立 clone；
- 只改 `tests/`、`fixtures/`、`docs/`；
- 不改业务目录；
- 任务必须写清验收命令/禁止目录；
- 完成后提交/推送，由 Integration 合并。

---

## 10. 完成定义（DoD）

- 任务验收通过；
- 测试/构建通过；
- 没破坏别人的目录；
- `docs/TASKS.md` 已更新；
- 没有 secrets；
- Integration 已知晓。

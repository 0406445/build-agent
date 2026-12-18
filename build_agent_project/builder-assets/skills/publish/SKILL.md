---
name: publish
description: 当用户说发布/上线/回滚，或准备发布前需要检查时使用；发布与回滚只能由用户在界面操作，Builder 只做发布前自检并提示用户。
---

# publish

## 核心规则

- **Build ≠ Publish**：Build 只产草稿版本，Run Chat 只使用已发布版本；
- **发布 / 回滚由用户在界面操作**：你**不要**调用 `/publish`、`/rollback` 或任何发布接口，
  不要执行 `curl` 发布命令；
- 发布要求版本处于 `draft_validated`（由平台在构建/验证后维护），未验证会被平台拒绝（409）；
- 已发布版本不可变；回滚只切换 active release，不重建镜像。

## 何时用

- 用户说「发布 / 上线 / 可以发布了吗」；
- 用户说「回滚到上一个版本」；
- 准备交付前的发布前检查。

## 步骤

1. 本地自检（读 `test` skill）：

```bash
uv run python -c "import agent.graph, agent.tools; print('import_ok')"
uv run python -c "from agent.graph import graph; j=graph.get_graph(xray=True).to_json(); print(len(j['nodes']), len(j['edges']))"
uv run python -c "from agent.tools import TOOLS; print([t.name for t in TOOLS])"
```

2. 只有用户明确要求真实运行验证时，才读 `self-test` 跑（不要主动运行；未跑在结论里写「未验证」）：

```bash
node scripts/platform_selftest.mjs --input "<从业务需求里取的一条输入>"
```

3. 检查产物一致：工作区 `AGENTS.md`、`design.json` 的 `implementation_map` 与实际节点/工具一致，
   没有 `needs_realization` 的 active Stage。

4. 在回复里告诉用户：

```text
发布前检查：
- 本地自检：<命令> -> <结果>
- 运行验证：<命令> -> <结果>（未跑写「未验证」）
- 结论：可以发布 / 还有问题（列出）
请在右侧版本/发布页点击「发布」完成上线；回滚同理在发布记录里选择目标版本。
```

## 常见错误

- 把 Build 当发布：build 成功只是草稿，Run Chat 不可见。
- **自己执行发布/回滚接口**：越权，且发布必须由人确认。
- 跳过验证直接让用户发布：先给出实际检查结果。
- 想「改一下已发布版本」：版本不可变，只能新草稿再发布。

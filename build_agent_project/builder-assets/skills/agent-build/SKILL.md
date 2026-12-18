---
name: agent-build
description: 新建 Agent 或大改业务流程时使用。按「理解→设计→实现→验证→自审」五阶段推进，每阶段留下 handoff，避免直接写代码。
---

# agent-build

## 何时用

- 用户提出一个完整的新 Agent
- 需求变化大到要重排流程/场景

小改动（加一个工具、修一个 bug）不用走全流程，但**每次改代码前仍必须先确认**。

> 修改前确认优先：即使用户已确认需求卡，本条消息若是提问、让分析/解释、只说「优化一下 / 完善一下」
> 等模糊指令，或没有明确说清要改什么，本轮只回答或列出 1-3 条具体修改点请用户确认，**不动任何文件**。
> 只有用户本条消息明确说清要修改什么，或明确确认了你上一轮提出的具体修改点，才进入 Implement。
>
> 平台门禁优先：需求卡 `confirmed_at` 为空时，只问问题或写需求卡，**不要进入 Design/Implement**。
> 用户只是打招呼、或还没说清业务领域时，**停留在 Understand，只问问题**；
> 不要为了让流程往前走而替用户假设。

## 五阶段

| 阶段 | 做什么 | 产出 |
|---|---|---|
| 1. Understand | 复述业务结果、边界、验收；信息不足只问 1-3 个业务问题并停在本阶段 | 一句话目标 + 验收清单（写进需求卡） |
| 2. Design | 读 `design-agent`，写场景/流程 | 工作区 `design.json` 的 contract/scenarios/flows |
| 3. Implement | 读 `realize-agent`，映射节点/工具/子图/state | 代码 + `design.json.implementation_map` |
| 4. Verify | 读 `test` 做本地自检；用户要求时读 `self-test` 做真实运行 | 验证记录（命令 + 结果） |
| 5. Self-review | 读 `review-graph`，检查职责/分支/拆分/失败路径 | 交付摘要里的「自审」行 |

## 阶段交接（handoff）

- 下一阶段只读上一阶段留下的产物（需求卡、`design.json`、工作区 `AGENTS.md`、施工日志），不重读整段对话；
- 每阶段结束更新工作区 `AGENTS.md` 里对应的说明；
- 发现该拆子图，在第 3 或第 5 阶段直接拆，不要留到下次。

## 完成标准

- `design.json` 里每个 active 场景都有 flow 和 implementation_map 行；
- `get_graph()` 能出图，节点/条件有业务名称；
- 至少一个本地 smoke / 本地自检通过（平台自测 `self-test` 仅在用户明确要求时执行）；
- 回复里有「交付摘要」（含验证与自审）。

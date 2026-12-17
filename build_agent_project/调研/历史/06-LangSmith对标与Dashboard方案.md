# 06 LangSmith 对标与 Dashboard 方案

> 你发的链接是 **私有 workspace 的 LangSmith Custom Dashboards**（`smith.langchain.com/o/.../dashboards/custom`），外部无法直接打开。  
> 但从 URL 和 LangSmith 官方文档可以确定：你想的不只是“能搭 Agent”，而是 **LangSmith 那种“Agent 运营/观测工作台”**——看运行、看质量、看成本、看延迟、看路由、看版本对比，并能从图表下钻到 Trace。  
> 本文把这个体验拆开，映射到我们的开源组合，给出可落地的 Dashboard 方案。

> **2026-12-12 决策更新：先不做看板。**  
> 本文保留为后期方案；MVP 只做 **Run 详情页 + 统一 metadata 记录**，不把看板列入首发范围。  
> 当前是**单租户/自用**，看板不需要租户隔离/RBAC，指标会更简单；但仍然后置。  
> 下面第 0 节先用白话解释“Agent Ops 看板到底是什么”。

---

## 0. Agent Ops 看板是什么（白话版）

一句话：**它是 Agent 的“运营驾驶舱”**——把线上运行的 Run/Trace 汇总成图表，让你一眼看出“今天跑了多少、成功多少、慢在哪、花了多少钱、哪个 Agent/工具/版本有问题”，并且能从图表点进去看具体是哪一次运行。

它通常长这样：

```text
┌─────────────────────────────────────────────────────────────┐
│  Agent Ops · 客服助手 v3          [项目▾] [Agent▾] [7天▾]   │
├──────────┬──────────┬──────────┬──────────┬────────────────┤
│ 今日 Runs│ 成功率   │ p95 延迟 │ 今日成本 │ 人工接管率     │
│  1,284   │ 96.2%    │ 4.8s     │ ¥126     │ 3.1%           │
├──────────┴──────────┴──────────┴──────────┴────────────────┤
│  Runs / 错误率趋势（折线）                                   │
│  ▁▂▃▅▆▅▃▂▁  ▁▁▂▃▂▁▁▁                                      │
├──────────────────────────────┬──────────────────────────────┤
│ 成本 by Agent/版本（柱状）   │ 路由分布 / Handoff（环形）   │
│  退款 ¥60  物流 ¥30  主管 ¥36│  主管→退款 42%  主管→物流 35%│
├──────────────────────────────┴──────────────────────────────┤
│  最近失败 Run（表格）                                        │
│  run_123 / 退款专员 / tool_timeout / 2026-12-12 10:21  [→]   │
└─────────────────────────────────────────────────────────────┘
```

它回答的问题：

- **健康度**：今天多少 Run？成功率/错误率？p95 延迟？有没有中断/人工接管？
- **成本**：Token 多少？花了多少钱？哪个 Agent/模型/版本最贵？
- **质量**：用户好评率？评测分数？RAG 引用率？
- **多 Agent**：主管把任务分给了谁？Handoff 多少次？有没有死循环/回退？
- **工具**：哪个工具失败最多？哪个工具最慢？
- **版本**：v2 比 v1 更好还是更贵？
- **下钻**：点图表上的异常点 → 对应 Run → Trace → 具体节点/工具/模型。

它**不是**：
- 不是新的运行时；
- 不是 BI 工具；
- 不是必须首发的东西。

它只是**读 Run/Trace 数据**的一层报表。只要我们从第一天把 `run_id`、`agent_id`、`agent_version_id`、`model`、`tool_name`、`handoff_from/to`、`cost`、`tokens`、`status` 这些字段记下来，**以后再加看板不需要重构**。

---

## 1. 先对齐：LangSmith 不只是一个画布

LangSmith 的产品面大致分为 6 块：

| 产品面 | 作用 | 我们的对应 |
|---|---|---|
| **Observability** | Traces / Runs / Threads / Trajectories；调试、监控 | Langfuse + Aegra run/thread |
| **Dashboards（后期）** | 预置 + 自定义看板；指标/过滤/分组/图表/告警 | **Langfuse Custom Dashboards + 自研 Agent Ops 首页**（当前不做） |
| **Evaluation** | Datasets、Experiments、Evaluators、对比 | Langfuse datasets/evals（Phase 2） |
| **Prompt Engineering** | Playground、Prompt Hub、版本 | 自研 Prompt 管理 + Langfuse Prompt（可选） |
| **Studio** | 图可视化、运行、assistants、threads、time travel、无代码建 Agent | 自研画布 + Aegra + Builder Copilot |
| **Deployment** | Agent Server / Cloud / 自托管 | Aegra（开源）或官方 Enterprise |

> 你发的 Custom Dashboards 属于第 2 块，但它是“运营主界面”，会把第 1/3/5 块串起来。

---

## 2. LangSmith Custom Dashboard 拆解

根据 LangSmith 文档（2026-12），Custom Dashboards 的核心能力：

### 2.1 数据源

- **Agent environments**：可多选，合并成一个数据集；用 Group by 拆分环境；
- **Datasets**：单个数据集；
- 不能同时混用 environments 和 datasets。

### 2.2 指标（Metric）

- Run/Trace 数量；
- 延迟：平均、p50、p99；
- TTFT（Time to First Token）；
- Tokens：total/input/output；
- 成本：total/input/output；
- Feedback score（数值/分类）；
- **比率指标**：两个过滤指标的比值（如错误率 = errors / total，LLM 调用占比）；
- 支持同一图表多个同单位指标（如 prompt tokens + completion tokens）。

### 2.3 过滤与分组

- 过滤：项目/环境、时间、run 名称/类型、tag、metadata、用户、feedback key 等；
- 分组：run name、run type、tag、environment、metadata path、user、feedback key；
- 高基数分组限制 top N（如 top 20）。

### 2.4 图表类型

- 折线；
- 堆叠柱；
- KPI；
- 排行（ranked bar）；
- 环形（donut）；
- 表格；
- 透视表（Langfuse 也有）。

### 2.5 模板/复用

- 模板：错误率、按模型的平均延迟、运行量、LLM 运行占比、Token 使用趋势；
- 克隆图表/看板；
- 从 Tracing 项目直接链到看板；
- 保存时间范围/过滤器/分享 URL。

### 2.6 告警

- 阈值告警（错误率、成本、延迟等）；
- 规则/自动化（LangSmith rules/webhooks/online eval）。

### 2.7 下钻

- 图表 → 匹配的 Runs 列表；
- Run → Trace → 节点/工具/LLM 调用；
- 这是“看板”与“日志/BI”最大的区别：**每个点都能回到具体执行**。

---

## 3. 为什么你会觉得“这就是我想要的”

因为这套东西解决的不是“搭一个 Agent”，而是“Agent 上线后怎么活”：

1. **可解释**：为什么失败？哪个节点/工具/模型？
2. **可运营**：今天成本多少？哪个 Agent/版本最贵？
3. **可比较**：v1 vs v2，哪个成功率更高？
4. **可预警**：错误率/成本/延迟是否异常？
5. **可追责**：哪个项目/用户/渠道/版本？
6. **可下钻**：从图表直接到 Trace，不用在日志里捞。

没有这层，平台只是一个“Demo 生成器”；有了这层，才是“Agent 操作系统”。

---

## 4. 我们的 Dashboard 目标（后期）

> **当前决策：先不做看板。** 下面内容作为 Phase 2/3 的备选方案；MVP 只做 Run 详情页 + metadata 记录。

### 4.1 三个层次

| 层次 | 用户 | 内容 | 实现 |
|---|---|---|---|
| **L1 固定 Agent Ops 首页** | 所有人 | 6-8 个精选图表：运行量、成功率、p95、Token/成本、质量、工具错误、路由、版本 | 控制面 Postgres + Langfuse Metrics API |
| **L2 可配置看板** | 运营/管理员 | 选指标/过滤/分组/图表；保存视图；分享；CSV；告警 | 复用 Langfuse Custom Dashboards（优先） |
| **L3 深度分析/自定义** | 数据/平台 | 任意维度、透视、公式、MCP/Agent 建看板 | Langfuse Dashboards API/MCP + 自研查询层（后期） |

> **MVP 先做 L1**；Phase 2 接 L2；L3 不着急，除非客户明确要“自建 BI”。

### 4.2 不做什么

- 不自研 BI 引擎/查询语言；
- 不允许用户写任意 SQL；
- 不把 Langfuse 的所有能力重做一遍；
- 不做跨租户聚合；
- 不先做“可拖拽自定义看板”——先把固定看板做对。

---

## 5. 指标目录（Metric Catalog）

> 指标必须有**统一口径**，否则图表不可信。建议写进 `docs/metrics.md`，并在 UI 里显示定义。

### 5.1 运行/健康

| 指标 | 定义 | 维度 |
|---|---|---|
| `runs` | Run 数 | project/agent/version/env/channel/time |
| `success_rate` | success / finished | 同上 |
| `error_rate` | error / finished | 同上 |
| `cancel_rate` | cancelled / finished | 同上 |
| `interrupt_rate` | interrupted / runs | 同上 |
| `p50_latency` / `p95_latency` | Run 端到端延迟 | 同上 |
| `ttft_p50/p95` | 首 Token 延迟 | model/agent |
| `queue_wait` | 排队时间 | runtime/queue |
| `active_runs` | 当前运行中 | project |

### 5.2 成本/Token

| 指标 | 定义 | 维度 |
|---|---|---|
| `total_tokens` | input+output | project/agent/version/model |
| `input_tokens` / `output_tokens` | 分项 | 同上 |
| `cost` | 按价格表计算 | 同上 |
| `cost_per_run` | cost / runs | agent/version |
| `cost_per_user` | cost / distinct user | project |
| `tokens_per_run` | tokens / runs | agent/version |
| `budget_utilization` | cost / budget | project |

### 5.3 质量

| 指标 | 定义 | 维度 |
|---|---|---|
| `feedback_avg` | 用户反馈均值 | agent/version |
| `thumbs_up_rate` | 好评 / 总反馈 | agent/version |
| `eval_score` | LLM-as-judge / 人工评分 | dataset/version |
| `groundedness` | RAG 回答有依据比例 | kb/agent |
| `citation_rate` | 带引用回答比例 | kb/agent |
| `task_success` | 评测任务成功率 | dataset/version |

### 5.4 多 Agent / 路由

| 指标 | 定义 | 维度 |
|---|---|---|
| `handoff_count` | handoff 次数 / run | team/agent |
| `handoff_success` | handoff 后任务完成 | from→to |
| `route_distribution` | 各 Agent 被选中次数 | supervisor/team |
| `fallback_rate` | fallback 到人工/默认 | team |
| `loop_detected` | 检测到循环的 run | team |
| `agent_latency` | 每个 Agent 的耗时 | agent |
| `agent_cost` | 每个 Agent 的成本 | agent |
| `human_takeover_rate` | 人工接管比例 | team/channel |

### 5.5 工具

| 指标 | 定义 | 维度 |
|---|---|---|
| `tool_calls` | 调用次数 | tool/agent |
| `tool_error_rate` | 错误 / 调用 | tool |
| `tool_p95_latency` | 工具 p95 | tool |
| `top_failing_tools` | 错误最多 | project |
| `approval_rate` | 审批通过/拒绝 | tool |

### 5.6 RAG

| 指标 | 定义 | 维度 |
|---|---|---|
| `retrieval_count` | 检索次数 | kb |
| `empty_retrieval_rate` | 无结果比例 | kb/query type |
| `retrieval_latency_p95` | 检索 p95 | kb |
| `citation_rate` | 引用率 | kb/agent |
| `hit_rate` | 评测命中率 | kb/dataset |

### 5.7 版本/发布

| 指标 | 定义 | 维度 |
|---|---|---|
| `version_runs` | 各版本运行量 | agent/version |
| `version_success` | 各版本成功率 | agent/version |
| `version_cost` | 各版本成本 | agent/version |
| `version_latency` | 各版本 p95 | agent/version |
| `regression` | 新版本相对旧版本下降 | agent/version |

---

## 6. 看板模板（建议直接内置）

### 6.1 Agent Ops Overview（首页）

- KPI：今日 Runs、成功率、p95 延迟、今日成本、人工接管率；
- 折线：Runs / 成功率 / p95 随时间；
- 排行：Top Agents by Runs / Cost / Errors；
- 环形：渠道分布（Chat/API/Cron）；
- 表格：最近失败 Run（可下钻）。

### 6.2 Cost & Token

- Token 总量/输入/输出趋势；
- 成本趋势；
- `cost_per_run`、`cost_per_user`；
- 按模型/Agent/版本的成本排行；
- 预算使用率/告警。

### 6.3 Quality & Feedback

- 好评率/反馈趋势；
- 评测分数趋势；
- 低分 Run 列表；
- 按版本/模型/提示词版本对比；
- 人工标注队列（Phase 2）。

### 6.4 Multi-Agent / Routing

- Supervisor 路由分布；
- Handoff 次数/成功率；
- from→to 矩阵（热力图）；
- 每个 Agent 的延迟/成本/错误；
- 循环/fallback/人工接管；
- 团队版本对比。

### 6.5 Tool Health

- 工具调用量/错误率/p95；
- Top failing tools；
- 审批通过/拒绝；
- 按 Agent/工具的下钻。

### 6.6 RAG Quality

- 检索量/空结果率/延迟；
- 引用率；
- 命中率（评测）；
- 按 KB/文档/查询类型的下钻。

### 6.7 Version Comparison

- 选择两个版本；
- 成功率/成本/延迟/轮次/handoff 对比；
- 评测分数对比；
- 发布门禁结果。

### 6.8 Safety / Errors

- 错误类型分布；
- 模型 5xx/超时；
- 工具失败；
- Prompt Injection/敏感操作拦截；
- 审计事件（可选）。

---

## 7. 实现路线：Langfuse + 自研首页（推荐）

### 7.1 为什么复用 Langfuse Custom Dashboards

截至 2026-12，Langfuse 已有：

- **Custom Dashboards**：Widgets、Dashboard、拖拽布局、图表类型；
- 数据源：traces / observations / scores / billable units；
- 指标：count / latency / cost / scores / formulas（最多 5 个查询组合 + - * /）；
- 维度：user/model/time/trace name 等；
- 过滤：tags/metadata/environment 等；
- **Metrics API**：自定义报表/看板/计费；
- **Dashboards API / CLI / MCP**：看板即代码、Agent 建看板；
- **Halo/Assistant**（可选）：自然语言建看板；
- **Alerts**：阈值告警；
- **自托管可用**（大部分功能；Halo 需要实例模型）。

> 注意：Dashboards API 部分端点标记为 `unstable`，升级前要锁定版本/做回归；Halo/Assistant 是可选能力，不纳入 MVP。

这意味着：**L2 可配置看板可以直接复用，不用自研。**

### 7.2 为什么还要自研 L1 首页

Langfuse 的看板面向“Trace/Observation”，而我们的产品需要：

- 项目/Agent/版本/环境的业务层级；
- 发布/回滚/配额/账单；
- 多 Agent 路由/handoff 的业务指标；
- 与项目/运行/版本页面的导航一致；
- 租户/权限/白标。

所以：

- **L1 首页**：自研（控制面 Postgres + 少量 Langfuse Metrics API）；
- **L2 深度看板**：Langfuse（深链/嵌入/API）；
- **L3 自定义**：Langfuse API/MCP 或后期自研。

### 7.3 数据流

```text
LangGraph/Aegra Run
  → OTel spans + metadata
  → Langfuse (traces/observations/scores)
  → Langfuse Metrics API / Dashboards

Control Plane
  → run_map / usage_record / handoff_event
  → Postgres materialized views
  → Agent Ops API
  → Next.js Dashboard

Next.js Dashboard
  → 调 Agent Ops API（业务指标）
  → 调 Langfuse Metrics API（trace/质量/成本）
  → 深链到 Langfuse Trace
```

### 7.4 数据表/视图

```sql
-- 控制面：Run 维度汇总（按天/项目/Agent/版本）
CREATE MATERIALIZED VIEW mv_run_daily AS
SELECT
  date_trunc('day', started_at) AS day,
  project_id,
  agent_id,
  agent_version_id,
  channel,
  count(*) AS runs,
  count(*) FILTER (WHERE status = 'success') AS success,
  count(*) FILTER (WHERE status = 'error') AS errors,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_latency,
  percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_latency,
  sum(input_tokens) AS input_tokens,
  sum(output_tokens) AS output_tokens,
  sum(cost) AS cost
FROM run_map
GROUP BY 1,2,3,4,5;
```

- 定时刷新（pg_cron/worker）；
- 高量时再考虑 ClickHouse；
- 多租户过滤必须带 `workspace_id`/`project_id`。

### 7.5 Trace Metadata 契约（最重要）

每个 span/run 必须带：

| Key | 示例 | 用途 |
|---|---|---|
| `workspace_id` | `ws_123` | 租户隔离 |
| `project_id` | `proj_456` | 项目过滤 |
| `agent_id` | `agent_789` | Agent 过滤 |
| `agent_version_id` | `ver_001` | 版本对比 |
| `agent_name` | `refund_specialist` | 分组 |
| `run_id` | `run_abc` | 下钻 |
| `thread_id` | `thread_xyz` | 会话 |
| `channel` | `chat/api/cron` | 渠道 |
| `environment` | `prod/staging` | 环境 |
| `model` | `gpt-oss:120b` | 模型 |
| `prompt_version` | `p_003` | 提示词 |
| `tool_name` | `order_lookup` | 工具 |
| `handoff_from` / `handoff_to` | `triage` / `refund` | 多 Agent |
| `team_pattern` | `supervisor/handoff` | 团队 |
| `tags` | `["beta","vip"]` | 过滤 |
| `error_type` | `tool_timeout` | 错误分析 |

> 没有统一 metadata，Langfuse 看板就无法按 Agent/版本/团队分组；必须在 `RunContext` 和 OTel span attributes 里强制注入。

### 7.6 下钻链接

- 图表点 → `/runs?project=...&agent=...&version=...&from=...&to=...&status=error`
- Run 详情 → `trace_url`（Langfuse）；
- Trace 详情 → 节点/工具/Agent span；
- 反向：Run 详情 → “在 Dashboard 查看该 Agent 趋势”。

### 7.7 告警

| 告警 | 条件 | 渠道 |
|---|---|---|
| 错误率 | > 5%（5min） | 邮件/Slack/Webhook |
| p95 延迟 | > 阈值（10min） | 同上 |
| 日成本 | > 预算 80%/100% | 同上 |
| 队列积压 | > N | 同上 |
| 工具失败 | > 10% | 同上 |
| Handoff 循环 | > N/小时 | 同上 |
| 空检索率 | > 20% | 同上 |
| 反馈分数 | 连续下降 | 同上 |

- Phase 2（做看板时）：控制面定时查询 + Webhook/邮件；
- Phase 3：Langfuse Alerts + 控制面告警统一。

---

## 8. 备选方案对比

| 方案 | 优点 | 缺点 | 建议 |
|---|---|---|---|
| **A. 只用 Langfuse Dashboards** | 最快；功能全；自托管；Metrics API/告警 | 业务层级/项目/版本/发布/租户/白标弱；UX 不是我们的产品 | 作为 L2 |
| **B. 只用自研 Postgres 看板** | 完全可控；与业务一致；租户/权限好 | 要从头做图表/过滤/查询/告警；成本高 | 只做 L1 固定看板 |
| **C. 混合（后期推荐）** | L1 自研首页 + L2 Langfuse；快且可控 | 两套数据源，需要口径对账 | 后期推荐；当前不做 |
| **D. 直接买 LangSmith** | 体验最好；Studio/看板/评测一体 | 商业；自托管 Enterprise；不可白标/嵌入 | 内部先用可，产品底座不行 |
| **E. 自研 BI 引擎** | 终极灵活 | 巨大投入；不是核心壁垒 | 不做 |

---

## 9. 分阶段落地（当前先不做）

### Phase 1（MVP）：不做看板

- 只做 **Run 列表/详情**、**Trace 深链**、**usage_record**；
- 强制写入 **metadata 契约**（见 7.5）；
- 可选：在项目页放 3 个简单数字（今日 Runs/成功率/成本），不做图表；
- 目的：把数据基础打好，后面加看板不用重构。

### Phase 2（后期，1-2 周）：L1 固定首页

- Agent Ops 首页（6-8 图表）：
  - Runs/成功率/p95/成本/人工接管；
  - Top Agents by Runs/Cost/Errors；
  - 最近失败 Run；
- 过滤：项目/Agent/版本/时间/渠道；
- 下钻：图表 → Run 列表 → Trace 深链；
- 数据：`run_map` + `usage_record` + Langfuse Metrics API；
- 告警：错误率/日成本（简单定时）；
- 验收：每个图表都能下钻；数字与 Langfuse 对账误差 < 1%。

### Phase 3（更后）：L2/L3

- Langfuse Custom Dashboards：
  - 预置 Agent Health / Cost / Quality / Tool Health / RAG / Routing；
  - 通过 metadata 过滤项目/Agent/版本；
  - 深链/嵌入（若允许）；
- 保存视图/分享链接；
- Langfuse Alerts；
- 版本对比页；
- 评测分数接入（数据集/实验）；
- 自研可配置看板（仅当客户强需求）：
  - React Grid Layout + 图表库；
  - 指标 DSL/查询层；
  - 保存/分享/权限；
- 或直接用 Langfuse Dashboards API/MCP 做“看板即代码”；
- 白标/嵌入/多租户模板。

---

## 10. 验收标准（P2，当前不做）

| # | 场景 | 通过标准 |
|---|---|---|
| 1 | 首页 | 打开项目即见 Runs/成功率/p95/成本/接管率；时间范围可切 |
| 2 | 过滤 | 按 Agent/版本/渠道/环境过滤，图表联动 |
| 3 | 下钻 | 点错误率峰值 → 对应 Run 列表 → Trace |
| 4 | 成本 | 按模型/Agent/版本拆分；与账单/用量误差 < 1% |
| 5 | 多 Agent | 路由分布、handoff 次数、from→to 矩阵正确 |
| 6 | 工具 | Top failing tools 可下钻到工具 span |
| 7 | RAG | 空检索率/引用率可看 |
| 8 | 版本 | v1 vs v2 成功率/成本/延迟对比 |
| 9 | 告警 | 错误率/成本阈值触发 Webhook/邮件 |
| 10 | 隔离 | A 项目看不到 B 项目数据；Langfuse 过滤也隔离 |
| 11 | 口径 | 指标定义在 UI 可见；与 Langfuse 对账 |
| 12 | 性能 | 30 天/百万 Run 查询 < 2s（预聚合） |

---

## 11. 风险

| 风险 | 缓解 |
|---|---|
| 两套数据源口径不一致 | 统一定义；Langfuse Metrics API 对账；控制面为业务口径，Langfuse 为 trace 口径 |
| 缺 metadata | 在 RunContext/OTel 强制注入；发布前检查 |
| 高基数查询慢 | 预聚合/materialized view；top N；时间分片；后期 ClickHouse |
| Langfuse 自托管重 | 先 Cloud/Docker；采样；只存必要字段 |
| 多租户泄露 | Langfuse project/元数据隔离；控制面强制 workspace_id；审计 |
| 看板太多没人看 | 先固定 6-8 个；按角色；告警优先 |
| 自研 BI 失控 | 明确 L1/L2/L3；L2 用 Langfuse；不自研查询语言 |

---

## 12. 结论

1. “Agent Ops 看板”就是 **Agent 的运营驾驶舱**：运行量/成功率/延迟/成本/质量/路由/工具/版本 + 下钻 Trace。
2. **当前决策：先不做看板**；MVP 只做 Run 详情页 + 统一 metadata + usage 记录。
3. 这样做的原因是：看板是**读数据**，不是核心运行时；先把构建/运行/工具/RAG/多 Agent 做通，后面加看板不需要重构。
4. 如果以后做：**不要自研 BI**；L1 固定首页自研，L2 复用 Langfuse Custom Dashboards / Metrics API / Alerts。
5. **统一 metadata 契约**是前提；没有它，未来看板无法按 Agent/版本/团队/工具分组。
6. 如果你要的是“整个 LangSmith”（Studio + Observability + Evaluation + Deployment），仍然建议 **Langfuse + Aegra + 自研 Studio/Builder**；直接买 LangSmith 只适合内部使用，不适合作为可白标的产品底座。

---

## 13. 以后再做时需要确认

1. 看板优先给谁看：构建者、运营、管理者、客户？
2. 首发需要“固定看板”还是“用户可自定义看板”？
3. 是否需要白标/嵌入到客户系统？
4. 是否接受 Langfuse 作为看板/ Trace 的底层（自托管或 Cloud）？
5. 数据规模：日 Run 数、保留天数、是否需要跨项目聚合？
6. 是否需要“看板即代码”/MCP/Agent 建看板？

# 二期 02：Agent Ops 看板

> 一期只做 Run 详情 + Trace 深链，不做看板。  
> 二期再做 LangSmith Custom Dashboards 那种“运营驾驶舱”。

---

## 1. 看板是什么

- 运行量、成功率/错误率、p50/p95 延迟、Token、成本；
- 按 Agent/版本/模型/工具/渠道/环境/metadata 过滤；
- 多 Agent：路由分布、Handoff 次数、from→to、逐 Agent 成本；
- 工具：调用量/错误率/延迟；
- RAG：空检索率/引用率/命中率；
- 图表下钻到 Run → Trace。

---

## 2. 分层

| 层 | 内容 | 实现 |
|---|---|---|
| L1 固定首页 | 6-8 个精选图表 | 控制面 Postgres 预聚合 + 少量 Langfuse Metrics API |
| L2 可配置看板 | 指标/过滤/分组/图表/保存视图/告警 | 复用 Langfuse Custom Dashboards |
| L3 深度 | 透视/公式/MCP/Agent 建看板 | Langfuse API/MCP；后期再自研 |

---

## 3. 指标

- runs/success_rate/error_rate/p95/ttft；
- total/input/output tokens、cost、cost_per_run；
- feedback/eval/citation/groundedness；
- handoff_count/route_distribution/fallback/loop_detected；
- tool_calls/error_rate/p95/top_failing；
- retrieval_count/empty_rate/p95/citation/hit_rate；
- version_runs/success/cost/latency。

---

## 4. Metadata 契约

所有 Run/Span 带：

```text
workspace_id, project_id, agent_id, agent_version_id, agent_name,
run_id, thread_id, channel, environment, model, prompt_version,
tool_name, handoff_from, handoff_to, tags, error_type
```

没有这个契约，看板无法按 Agent/版本/工具/团队分组。

---

## 5. 实施

1. 一期先把 metadata/usage 记全；
2. 二期先做 L1 固定首页（1-2 周）；
3. 再接 Langfuse Custom Dashboards/告警；
4. 版本对比/评测；
5. 需要白标/嵌入再考虑自研 L3。

---

## 6. 风险

| 风险 | 缓解 |
|---|---|
| 口径不一致 | 指标词典 + Langfuse 对账 |
| 高基数慢 | 预聚合 + top N + 时间分片 |
| 看板太多没人看 | 先 6-8 个 + 告警 |
| 自研 BI 失控 | L1 自研，L2 用 Langfuse |

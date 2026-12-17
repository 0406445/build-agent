# 历史文档（已归档）

> 这些是 2026-12-12 多轮调研中的旧版文档，**不再作为当前实施依据**。  
> 当前方案以 [`../一期/README.md`](../一期/README.md) 和 [`../二期/README.md`](../二期/README.md) 为准。

---

## 为什么归档

- 旧版在“可视化编辑 / GraphSpec / Langflow / Aegra 可选”之间反复调整；
- 当前已确定：
  - **Aegra 必须**；
  - **代码优先**：用户写 LangGraph；
  - **只读图**：`get_graph(xray=True).to_json()`；
  - **一期只做 Single Agent**；
  - **Langflow 不需要**；
  - 二期内容单独放 `../二期/`。

旧文档里的以下内容**不要按原文实施**：

- “Aegra 可选 / 用 FastAPI 替代”；
- “GraphSpec 为源 / 可视化编辑器 / NL 构建”；
- “Langflow 作为可选作者工具”；
- “一期做 Supervisor”；
- “MVP 做 Dashboard”。

---

## 归档文件

| 文件 | 说明 |
|---|---|
| `01-需求拆解与差距分析.md` | 早期需求拆解；包含多 Agent/看板等后期内容 |
| `02-开源框架与选型.md` | 早期框架对比；Aegra 仍可参考 |
| `03-架构方案与实施路线.md` | 早期 GraphSpec/可视化架构；运行时/安全/部署仍有参考价值 |
| `04-参考链接与事实核查.md` | 早期事实/链接；可查资料 |
| `05-关键决策ADR.md` | 早期 ADR；部分已被一期 ADR 取代 |
| `06-LangSmith对标与Dashboard方案.md` | 看板方案；二期参考 |
| `07-Langflow-LangGraph-Aegra组合评估.md` | Langflow 评估；当前不需要 |
| `08-代码优先LangGraph与流程图方案.md` | 代码优先思路的起点；已被一期方案吸收 |

> 需要旧资料时从这里查；需要实施时看 `../一期/`。

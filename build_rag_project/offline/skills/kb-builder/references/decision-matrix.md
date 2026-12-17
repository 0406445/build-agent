# 数据特征 → KB 类型决策矩阵

## 先看信号

| 信号 | 含义 | 推荐 |
|---|---|---|
| `has_actions` | 有 action/intent/steps/WMS 实体 | `task_playbook` |
| `has_tickets` / `has_conversations` | 工单、消息、timeline | `case_memory` |
| `has_qa` | question/answer 字段 | `faq_qa`（可作任务片段） |
| `has_attachments` | PDF/图片/Office 占比高 | `table_records`（选择性） |
| `has_tables` | XLSX/CSV/BOL/PO | `table_records` |
| `has_rules` | branches/answer_spec/policy | `task_playbook` / `policy_rules` |
| `has_labels` | answerType/labelSource/patternCode | 保留 metadata，先抽检 |

## 组合判断

| 数据 | 推荐 KB 类型 |
|---|---|
| actions + tickets + attachments | `hybrid_task` |
| actions/rules 为主，无对话 | `task_playbook` |
| question/answer 为主 | `faq_qa` |
| 长 PDF/DOCX + 章节 | `document_manual` |
| 条款/审批规则 | `policy_rules` |
| 表格/单据为主 | `table_records` |
| 实体关系是核心且已有抽取 | `graph_entities` |
| 多类型混合、目标是指导执行 | `hybrid_task` |

## 反模式

| 做法 | 为什么不要 |
|---|---|
| 把 5GB 附件全量嵌入 | 噪音、成本、构建时间失控 |
| 有任务数据却选 FAQ | 用户问“怎么做”，FAQ 回答不了 |
| 没有实体抽取就上 GraphRAG | 图谱质量差 |
| 长对话整段切块 | 召回粒度差 |
| 把 UNKNOWN 混进主库 | 污染答案 |
| 把 heuristic 标签当 ground truth | 评测失真 |

## 任务型数据的推荐组合

```text
task_playbook   ← branches / answer_spec / action catalog
case_memory     ← tickets / messages
table_records   ← BOL / PO / PACKING_LIST / LABEL
exceptions      ← UNKNOWN / unanswered / failed
```

第一版先 `task_playbook + 高频 case_memory`，附件后置。

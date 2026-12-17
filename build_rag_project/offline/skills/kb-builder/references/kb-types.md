# 平台支持的 KB 类型

| id | 名称 | 适合 | 默认引擎 |
|---|---|---|---|
| `faq_qa` | FAQ / QA | 一问一答、标准话术 | pg_bm25 + pg_vector |
| `task_playbook` | 任务 Playbook | 触发条件、必填字段、执行步骤、系统动作 | pg_bm25 + pg_vector |
| `case_memory` | 历史案例 | 工单、对话、任务执行记录 | pg_bm25 + pg_vector |
| `document_manual` | 长文档 / 手册 | PDF/DOCX/SOP/合同 | pageindex / sag2 / bm25 |
| `policy_rules` | 政策 / 规则 | 条款、审批、合规 | pg_bm25 + pg_vector |
| `table_records` | 表格 / 单据 | XLSX/CSV/BOL/PO/发票（需先转 Markdown/文本再入库） | pg_bm25 / es_bm25 |
| `graph_entities` | 实体关系图谱 | 客户/组织/订单/DN/LOAD/PLAN 多跳 | graphrag |
| `hybrid_task` | 任务混合库 | Playbook + 案例 + 附件 + 可选图谱 | pg_bm25 + pg_vector |

## 引擎

| 引擎 | 能力 | 适合 |
|---|---|---|
| `pg_bm25` | keyword | 单号、订单号、专有名词、精确匹配 |
| `pg_vector` | vector | 语义相似、同义改写 |
| `es_bm25` | keyword / hybrid | 大规模英文关键词、高并发 |
| `sag2` | tree | 长文档结构、章节摘要 |
| `pageindex` | tree | 长 PDF、章节/页码引用 |
| `graphrag` | graph | 实体多跳关系 |

## 选择原则

1. 默认先 `pg_bm25 + pg_vector`。
2. 单号/实体多 → BM25 必开。
3. 长文档多 → 评估 pageindex/sag2。
4. 实体关系是核心且有稳定抽取 → 再评估 graphrag。
5. 表格/单据多 → 先转成 Markdown/文本或结构化提取，不要直接当普通文本；平台当前不支持直接上传 xlsx/csv/pptx。
6. 不要在数据形态不清时一次开很多引擎。

# KB Builder — 方案、选型与分步搭建

> Builder Agent = 需求顾问 + RAG 架构师 + 施工队长。
> 先理解业务目标，再扫描数据、选择 KB 类型，最后一步步建库并用评测验收。

## 1. 能力目录

```bash
ragctl catalog --json
```

返回：

- `kb_types`：faq_qa / task_playbook / case_memory / document_manual / policy_rules / table_records / graph_entities / hybrid_task
- `engines`：pg_bm25 / pg_vector / es_bm25 / sag2 / pageindex / graphrag
- `limits` / `modes`

Skill 不应硬编码能力，优先读 catalog。

## 2. 数据画像 + Build Plan

```bash
ragctl plan <数据目录> --goal "客服任务执行知识库" --save build-plan.json
```

输出：

```json
{
  "data_profile": {
    "total_files": 27550,
    "total_mb": 5114.2,
    "language": "en",
    "data_shape": "task_case",
    "signals": {
      "has_actions": true,
      "has_tickets": true,
      "has_attachments": true,
      "has_qa": true,
      "has_tables": true,
      "has_rules": true,
      "has_labels": true
    }
  },
  "recommendation": {
    "kb_type": "hybrid_task",
    "confidence": 0.86,
    "components": [
      {"type": "task_playbook"},
      {"type": "case_memory"},
      {"type": "qa_pairs"},
      {"type": "table_records"}
    ],
    "engines": ["pg_bm25", "pg_vector"],
    "optional_engines": ["pageindex", "sag2", "graphrag"],
    "risks": ["附件占比高", "文件量大", "heuristic 标签需抽检", "英文 embedding 需评估"]
  }
}
```

## 3. 方案推荐

Builder Agent 应给 2–3 个方案：

| 方案 | 内容 | 优点 | 缺点 |
|---|---|---|---|
| A（推荐） | Task Playbook + 高频案例 | 高精度、可解释、快 | 覆盖依赖规则 |
| B | 全量工单案例 | 覆盖广 | 噪音/附件/评测难 |
| C | GraphRAG | 多跳关系强 | 抽取成本高 |

第一版通常选 A：`task_playbook + case_memory`，附件选择性处理。

## 4. 施工步骤

> 当前平台可执行的施工命令对应 `AGENTS.md` 的 9 步：上传 → 解析清洗切片 → 检查切片 → 标注 → 引擎 → 召回 → 评测 → 发布 → 验收。
> `playbook / case_memory / attachments` 是数据组织目标，需先转成对应文档形态（如 Playbook md、案例 md、单据文本）再入库；平台当前不支持直接上传 xlsx/csv/pptx。

```text
profile
  → playbook（branches / answer_spec / action catalog，先转成文档）
  → case_memory（tickets / messages，先转成文档）
  → attachments（BOL / PO / Packing List，先转成文本/Markdown）
  → index（bm25 + vector）
  → eval（hit@k/MRR，approved qa_pairs 优先）
  → publish（dry-run → confirm）
```

每步完成后看：

```bash
ragctl status --json
```

## 5. 评测

任务型知识库不要只测 hit@k：

- action / intent accuracy
- slot recall
- playbook hit@k
- case hit@k
- 人工抽检：动作是否正确、缺项是否提示

FAQ 型：hit@k / MRR。

## 6. 硬规则

1. 没有 Build Plan 和客户确认，不开始建库。
2. 先 bm25 + vector；评测不达标再加引擎。
3. 没有实体/关系证据，不选 graph。
4. 附件不全量嵌入。
5. UNKNOWN / unanswered 单独放缺口库。
6. heuristic 标签只当 metadata。
7. 英文数据评估 embedding。
8. 不自动发布、不自动 prune。

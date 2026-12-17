---
name: label-kb
description: LLM 自动标注（摘要/标签/质量/QA）+ 人工审核 + 一致性检查。
---

# label-kb

## 何时用

- Build 状态卡在 `labels`
- 评测缺少 QA 用例
- 用户要求“自动标注 / 审核标注 / 看一致性”

## 命令

```bash
# 自动标注（每次最多 3 个未标注文档；可调 max_docs，上限 20）
ragctl labels auto --max-docs 5
# 返回 remaining_documents > 0 时继续循环，直到为 0

# 单文档
ragctl labels auto --doc <document_id>

# 生成 QA 对（带原文 evidence）
ragctl labels qa --doc <document_id> --max-chunks 20

# 查看待审核
ragctl labels list --status pending --json --limit 200

# 批量审核全部 pending（也支持 --ids id1,id2）
ragctl labels bulk --all --status approved
ragctl labels bulk --all --status rejected

# 一致性
ragctl labels consistency --json
```

## 标注类型

`summary`、`tags`、`doc_type`、`quality`、`entities`、`qa_pairs`；来源 `llm/human`，状态 `pending/approved/rejected`。

## 规则

- 自动标注是**草稿**，不要直接当作已审核；关键知识库应人工过一遍。
- 人工修改值会把 `source` 转为 `human`，并默认 `approved`。
- `qa_pairs` 是评测用例的优先来源（含 `evidence` 原文句）；**已审核 approved 的才适合当标准答案**，pending 只能冒烟。
- `labels` 步骤是可选步骤：若用户明确说“标注不重要，先跑通”，执行 `ragctl step skip --key labels`；否则必须把 pending 清零且所有 ready 文档都有标注，该步才会 `done`。
- 自动标注会调用 LLM，文档多时注意成本与耗时；一次 `auto` 不会处理完所有文档，看 `remaining_documents` 继续。

## 验收

- `labels list --status pending` 清零，或用户确认跳过；
- `labels consistency` 没有明显冲突；
- `ragctl status --json` 中 `labels=done/skipped`。

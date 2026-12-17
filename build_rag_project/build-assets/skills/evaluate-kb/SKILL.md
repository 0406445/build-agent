---
name: evaluate-kb
description: 建评测集、生成/添加用例、跑 hit@k / MRR / nDCG，判断检索质量。
---

# evaluate-kb

## 何时用

- Build 状态卡在 `eval`
- 用户问“效果怎么样 / 能不能上线”

## 命令

```bash
ragctl eval sets --json
ragctl eval run --max-cases 5 --json    # 没有评测集时自动建 + 生成用例
ragctl eval show --set <eval_set_id> --json
ragctl eval add-case --set <id> --question "..." --expected <chunk_id>
```

## 用例来源

1. 优先：已审核 `approved` 的 `qa_pairs` 标注（问题 + 标准 chunk）；
2. 其次：`pending` 的 `qa_pairs`（LLM 草稿，只适合冒烟）；
3. 兜底：按 chunk 生成合成问题（只用于冒烟，不代表真实业务）。

`eval run` 返回的 `ground_truth_source` 会标明 `approved_qa / pending_qa / synthetic`；后两者不能当作上线质量证明。
生产评测应使用真实用户问题 + 人工确认的标准答案。

## 指标

- `hit@k`：前 k 条是否命中标准 chunk；
- `mrr`：第一个命中排名的倒数；
- `ndcg`：排序质量。

经验门槛（按业务调整）：

| 指标 | 可接受 | 偏低 |
|---|---|---|
| hit@5 | ≥ 0.8 | < 0.6 |
| MRR | ≥ 0.6 | < 0.4 |

## 验收

- 评测 `status=succeeded`，有 metrics；
- 指标偏低时回到 `debug-retrieval`，不要直接发布；
- `ragctl status --json` 中 `eval=done`。

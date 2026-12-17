---
name: debug-retrieval
description: 召回不好时按「解析→切片→标注→引擎→召回→融合→生成」顺序定位，做对比实验。
---

# debug-retrieval

## 何时用

- 用户说“搜不到 / 答非所问 / 一直拒答”
- Build 状态卡在 `retrieval`

## 命令

```bash
ragctl retrieval test --query "退款多久到账" --json          # 默认保存为 retrieval_run
ragctl retrieval test --query "退款多久到账" --no-rewrite --json
ragctl retrieval test --query "退款多久到账" --engines pg_bm25 --json
ragctl retrieval test --query "退款多久到账" --min-score 0 --json
ragctl retrieval test --query "退款多久到账" --no-save --json  # 纯探针，不写 run
ragctl retrieval runs --json
```

## 定位顺序

1. **解析**：`ragctl docs list` 有没有 `failed`？
2. **切片**：`ragctl docs chunks --doc <id>` 是否噪音/过碎？
3. **标注**：`ragctl labels consistency` 是否有冲突？
4. **引擎**：`ragctl engines health`、索引条数。
5. **召回**：分引擎跑，看哪个引擎命中；对比 rewrite 开关。
6. **融合**：看 `stages.fused[].score / rrf / sources / engine_scores`；分数普遍很低说明语义/词面不匹配（系统没有 rerank 阶段）。
7. **拒答**：默认 `min_score=0`，只有无命中才会 `refused=true`；若 Agent 侧配置了高阈值导致拒答，用 `--min-score 0` 与 `--min-score <阈值>` 对比验证是否阈值误杀。
8. **生成**：只有检索命中正确、回答仍错，才调整 Agent prompt/model。

## 读结果

- `stages.rewrite`：改写结果与来源（llm/cache/fallback）
- `stages.chunk_hits`：每个引擎/查询变体的原始命中
- `stages.fused`：融合后的 `score`（0-1 相关度）、`rrf`（排序分）、`sources`
- `stages.fusion` / `stages.compression`：融合参数与压缩统计
- `stages.context`：最终上下文
- `stages.timings`：`rewrite_ms / engines / fusion_ms / total_ms`
- `stages.refused`：是否触发拒答

## 输出

先给结论（哪一层有问题），再给证据（命中/分数/timings），最后给一个可执行修复动作。不要只说“调一下阈值”。

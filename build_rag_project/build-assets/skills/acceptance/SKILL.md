---
name: acceptance
description: 对外问答验收：用真实问题提问，检查引用、拒答、延迟与配额。
---

# acceptance

## 何时用

- Build 状态卡在 `acceptance`
- 发布前/后需要证明“真的能答”

## 命令

```bash
ragctl agent chat --question "退款多久到账？" --json
ragctl agent chat --question "你们支持哪些支付方式？" --json
ragctl agent get --json
```

## 验收清单

1. **能答**：问题在知识库范围内，回答包含正确信息。
2. **有引用**：`citations` 非空，文件名/片段能对应到原文；回答里的 `[n]` 与 `citations[n-1]` 顺序一致。
3. **不编造**：问知识库外的问题，应拒答（固定话术），不能瞎编。
4. **延迟**：记录 `done.latency_ms`（JSON 输出里的 `done` 字段）；异常高时看 retrieval/llm 分段。
5. **配额**：`agent get` 看 `used_tokens` 是否增长；超额应 429。
6. **语言**：英文问题用英文回答，中文问题用中文回答。

## 失败处理

| 现象 | 处理 |
|---|---|
| 答非所问 | 回 `debug-retrieval` 查召回 |
| 没有引用 | 检查是否 `refused=true` 或 citations 为空 |
| 编造 | 检查 Agent prompt 是否要求“只根据资料”，必要时收紧 |
| 429 | 配额用完；调整 `--monthly-quota-tokens` |
| 404 / agent 不存在 | 先 `ragctl agent publish --confirm` 发布 Agent |

## 输出

把问题、回答摘要、引用文件名、拒答与否、延迟写进验收结论。没有实际执行 `agent chat` 不能写“验收通过”。

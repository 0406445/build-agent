---
name: process-docs
description: 解析 → 清洗 → 切片 → 索引，等待后台作业完成，处理失败重试。
---

# process-docs

## 何时用

- 文档状态是 `uploaded` 或停在中间状态
- Build 状态卡在 `process`

## 命令

```bash
ragctl docs process --all --wait
ragctl docs process --doc <document_id> --wait
ragctl jobs list --status failed --json
ragctl jobs get --job <job_id> --json
ragctl docs list --json
```

## 流程

1. `docs process --all` 会给每个非 ready 的最新文档排一个 `process_document` 作业。
2. `--wait` 轮询到 `succeeded/failed/cancelled`，每个作业最多等 300s；大文件可能超时（`TIMEOUT`），**超时不等于失败**：用 `ragctl jobs list --json` 或 `ragctl status --json` 再看，不要重复排队。
3. 作业失败会自动重试（最多 3 次尝试）；仍失败则文档 `status=failed`，保留 `error`。
4. 修复文件/格式后重新 `docs process --doc <id>`。

## 验收

- `ragctl docs list` 中目标文档 `status=ready`；
- `ragctl docs chunks --doc <id>` 至少有 1 个切片；
- 失败时把 `job.error` 原样告诉用户。

## 常见失败

| 现象 | 原因 |
|---|---|
| 扫描 PDF 无文字 | 需要 OCR；看 `diag` 是否提示 |
| 加密 PDF | 解析失败；让用户提供解密版 |
| 文档 ready 但 chunks=0 | 内容为空/全是噪音；检查清洗结果 |

---
name: clean-chunks
description: 检查切片粒度与内容，必要时修改/删除 chunk。切片质量直接决定召回质量。
---

# clean-chunks

## 何时用

- Build 状态卡在 `chunks`
- 召回命中但内容不完整/噪音大
- 用户要求“看看切片”

## 命令

```bash
ragctl docs chunks --doc <document_id> --json
```

## 检查项

1. **完整性**：一个 chunk 是否包含完整语义（不要一句话被切成两半）。
2. **噪音**：页眉页脚、页码、重复标题、乱码是否被清掉。
3. **长度**：默认切片约 600 字符/片（重叠 80），正常在 300-600 字；明显过短（<50 字）、空片、整段重复或乱码才需要处理。单句超长会被硬切。
4. **标题**：Markdown 标题会被识别为 `heading`；PDF/DOCX 通常没有 heading，看首句是否自解释。
5. **重复**：同一段是否出现多次。

## 修改

```bash
# 修改切片内容
ragctl docs chunk-update --chunk <chunk_id> --content "修正后的内容"

# 删除切片（破坏性，必须先让用户确认）
ragctl docs chunk-delete --chunk <chunk_id> --confirm

# 人工确认切片没问题后，标记该步完成
ragctl step run --key chunks
```

- 修改/删除切片后要重新 `ragctl step run --key engines` 更新索引才会生效。
- 不要用 curl 直接调接口；CLI 不支持的操作引导用户到文档页处理。
- `chunks` 步骤在 ready 文档都有切片时会自动完成；`step run --key chunks` 只记录人工确认。

## 验收

- 每个 ready 文档至少 1 个 chunk；
- 抽样 3 个 chunk，语义完整、无明显噪音；
- 确认后 `ragctl status --json` 中 `chunks=done`。

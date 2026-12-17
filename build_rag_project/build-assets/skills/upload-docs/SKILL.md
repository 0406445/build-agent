---
name: upload-docs
description: 上传 Markdown/TXT/PDF/DOCX/zip 或文件夹到知识库，处理重复与版本。需要用户提供文件路径或拖拽上传。
---

# upload-docs

## 何时用

- 用户提供文件路径/附件，要求“放进知识库”
- Build 状态卡在 `upload`（没有文档）

## 命令

```bash
ragctl docs upload --file ./docs/a.md --file ./docs/b.pdf
ragctl docs upload --dir ./docs --process --wait
ragctl docs upload --file ./docs/bundle.zip --process --wait
ragctl docs list --json
```

## 规则

- 支持 `.md .markdown .txt .pdf .docx .zip` 与文件夹（`--dir` 只挑上述格式）；**不支持 xlsx/csv/pptx**，表格类数据要先转成 Markdown/文本再上传。
- 同文件名 + 同内容重复上传：ragctl 返回 `duplicate: true`（退出码 0，不会报错），不要重复建文档；用 `docs list` 找现有 ID。
- 同文件名但内容变化 → 自动生成新版本（`version+1`），旧版标记非最新。
- 上传后文档状态是 `uploaded`；需要 `docs process` 才会解析。
- 文件必须在当前工作区/本机可访问；用户只给了网页拖拽的文件时，不要猜路径，引导用户在 Build 页面“提交文件”上传，再继续。

## 验收

- `ragctl docs list` 能看到文档，`status=uploaded`（或已 ready）。
- 失败时看 `error` 字段，不要猜。

## 常见错误

| 现象 | 处理 |
|---|---|
| 返回 `duplicate: true` | 文件已存在；`docs list` 找现有文档，确认是否要换版本/改名 |
| `UNSUPPORTED_FILE` | 只支持上述格式；先转 PDF/Markdown/txt |
| 文件不存在 | 让用户确认路径，或在 Build 页面重新上传 |

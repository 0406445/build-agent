---
name: local-kb
description: 本地优先知识库：在项目目录用 ragctl local 上传/构建/检索/问答，构建完可推送到 RAG Studio 服务器。适合离线、项目文档、不想先起线上服务时。
---

# local-kb

## 命令入口

- 仓库内 / Build Chat workspace：`ragctl local ...`（sidecar 已把 `offline/local_kb` 带进工作区）；
- 独立安装：`uv tool install ragstudio-offline` 后命令是 `ragctl-local`；
- 仓库根：也可用 `offline/cli/ragctl ...`（等价于 `ragctl local`）。

下面统一写 `ragctl local`，独立安装时替换为 `ragctl-local` 即可。

## 何时用

- 用户说“把本地文档做成知识库 / 本地检索 / 离线问答”；
- 用户不想先启动 Docker / Postgres / RAG Studio；
- 需要在项目里直接维护 `.ragstudio/`；
- 本地构建完，最后要发布到服务器。

## 工作流

1. **先看有没有本地库**

```bash
ls -d .ragstudio 2>/dev/null || ragctl local init --name my-kb
ragctl local status --json
```

没有 `.ragstudio/` 时直接 `status` 会报“本地知识库不存在”，所以先 init。

2. **添加文件/文件夹/zip**（支持 `.md .markdown .txt .pdf .docx .zip`；不支持 xlsx/csv/pptx）

```bash
ragctl local add ./docs
ragctl local add ./README.md ./handbook.pdf
ragctl local add ./bundle.zip
```

3. **构建**

```bash
ragctl local build
```

默认建 FTS + fastembed 向量；没装 fastembed 会自动降级为仅 FTS 并在 `embedding_error` 里提示，也可以显式 `ragctl local build --no-embed`。

4. **检索 / 问答**

```bash
ragctl local search "退款多久到账" --json
ragctl local ask "退款多久到账？" --json
```

回答必须带 `citations[].filename / path / heading`；没有命中时 `ask` 直接拒答（`mode=refused`），不要编造。

5. **推送到服务器**

先预览（`--server`/`--target-kb` 可省略时用 `$RAG_API_URL` / `$RAG_KB_ID`，不要照抄占位符）：

```bash
ragctl local push --server "${RAG_API_URL:-http://localhost:7201/api}" --target-kb "$RAG_KB_ID" --dry-run
```

确认后再推：

```bash
ragctl local push --server "${RAG_API_URL:-http://localhost:7201/api}" --target-kb "$RAG_KB_ID" --confirm
```

服务器没有 KB 时：

```bash
ragctl local push --server "$RAG_API_URL" --create-kb "客服知识库" --confirm
```

两种模式：

| 模式 | 行为 |
|---|---|
| `--mode bundle`（默认） | 推本地构建产物：documents/chunks/labels；保留本地切片，服务器直接索引 |
| `--mode source` | 推原始文件，服务器重新解析/切片/索引 |

删除服务器上本地已不存在的文档：

```bash
ragctl local push --server "$RAG_API_URL" --target-kb "$RAG_KB_ID" --confirm --prune
```

`--prune` 会删除服务器文档，必须先让用户确认。

## 规则

- 推送前必须 `--dry-run` 预览；真正写入必须 `--confirm`；
- 不自动推送，不自动 `--prune`；
- 不读取 `.env`、不把 API Key 写进文件；
- 回答只基于 `search/ask` 的命中，引用要具体到文件/标题；
- 构建失败保留原始错误，不要假装成功；
- 一个项目默认一个 `.ragstudio/`；需要多个库时用不同项目目录或 `--path`。

## 数据位置

```text
.ragstudio/
  kb.json
  sources/
  index.sqlite3
```

整个目录可以打包/迁移；`sources/` 里是原始文件的 hash 副本。

## 常见问题

| 现象 | 处理 |
|---|---|
| `本地知识库不存在` | 先 `ragctl local init --name ...` |
| `pypdf` / `python-docx` 缺失 | `pip install pypdf python-docx`，或先只加 md/txt |
| 没有向量 | `pip install fastembed`，或 `build --no-embed` |
| 推送 401 | 设置 `RAG_API_KEY` 或 `--api-key` |
| 推送后搜不到 | 检查服务器 KB 的引擎配置，以及 import 返回的 `created/skipped/failed` |
| 版本不对 | bundle 导入按 filename + sha256 去重/版本化；源文件模式由服务器重建 |

# Local KB（本地优先知识库）

> `offline/`：在项目目录里用 SQLite/FTS5 建知识库，不依赖 Docker/Postgres；构建完成后可把产物推送到 RAG Studio 服务器。
>
> 入口：安装后的 `ragctl-local`、`offline/cli/ragctl` 或仓库根的 `ragctl local`。

## 1. 定位

```text
本地：ragctl-local init/add/build/search/ask / ragctl local
            ↓
       .ragstudio/（SQLite + sources）
            ↓
推送：ragctl-local push --mode bundle|source
            ↓
服务器：RAG Studio KB（Postgres/ES/六引擎/Agent）
```

- 本地负责：上传、解析、清洗、切片、FTS/向量、检索、调试；
- 服务器负责：正式 KB、引擎索引、评测、Agent 对外服务；
- 推送是显式动作，必须用户确认。

## 1.1 安装

```bash
uv tool install ragstudio-offline
# 或 pipx install ragstudio-offline
# 需要向量：uv tool install "ragstudio-offline[embed]"
```

安装后命令是 `ragctl-local`。在仓库内也可以直接用 `offline/cli/ragctl` 或 `ragctl local`。

## 2. 快速开始

```bash
# 安装后使用（仓库内也可用 ragctl local / offline/cli/ragctl）
ragctl-local init --name project-kb

# 添加文件 / 文件夹 / zip
ragctl-local add ./docs
ragctl-local add ./README.md ./handbook.pdf
ragctl-local add ./bundle.zip

# 构建（默认 FTS + fastembed；没有 fastembed 用 --no-embed）
ragctl-local build
ragctl-local build --no-embed

# 状态 / 检索 / 问答
ragctl-local status
ragctl-local search "退款多久到账" --json
ragctl-local ask "退款多久到账？" --json
```

数据目录：

```text
.ragstudio/
  kb.json
  sources/<sha>.<ext>
  index.sqlite3
```

整个目录可打包、迁移、放进 git（大文件建议 gitignore）。

## 3. 检索

- 关键词：SQLite FTS5（`chunk_fts`）；
- 向量：fastembed → BLOB，Python 余弦；
- 融合：RRF；
- 返回：`score / sources / path / filename / heading / content / ordinal`；
- 没有 LLM 时 `ask` 走抽取式回答。

可选 LLM（OpenAI 兼容）：

```bash
export RAG_LLM_BASE_URL=http://localhost:11434/v1
export RAG_LLM_API_KEY=...
export RAG_LLM_MODEL=qwen2.5:7b
ragctl-local ask "退款多久到账？"
```

## 4. 推送到服务器

### 4.1 预览

```bash
ragctl-local push \
  --server http://localhost:7201/api \
  --target-kb <server_kb_id> \
  --dry-run
```

### 4.2 正式推送

```bash
ragctl-local push \
  --server http://localhost:7201/api \
  --target-kb <server_kb_id> \
  --confirm
```

服务器没有 KB：

```bash
ragctl-local push --server ... --create-kb "客服知识库" --confirm
```

### 4.3 两种模式

| 模式 | 推送内容 | 服务器行为 |
|---|---|---|
| `bundle`（默认） | `kb.bundle.zip`：manifest + sources + documents/chunks/labels | 直接导入切片/标注，按引擎建索引 |
| `source` | `sources/` 原始文件 | 服务器重新解析/清洗/切片/索引 |

- `bundle` 保留本地清洗/切片/人工修改；
- `source` 以服务器处理结果为准；
- `--with-embeddings` 仅在本地/服务器 embedding 模型和维度一致时使用；否则服务器重算。

### 4.4 删除同步

```bash
ragctl-local push ... --confirm --prune
```

`--prune` 会删除服务器上“本地 bundle 里不存在”的最新文档，必须先确认。

## 5. Bundle 格式

```text
kb.bundle.zip
  manifest.json
  sources/<sha>.<ext>
  documents.jsonl
  chunks.jsonl
  labels.jsonl
```

`manifest.json`：

```json
{
  "schema_version": "1",
  "created_at": "...",
  "kb": {"name": "...", "description": "..."},
  "embedding": {"provider": "fastembed", "model": "BAAI/bge-small-zh-v1.5", "dim": 512},
  "counts": {"documents": 2, "chunks": 10, "labels": 0},
  "files": [{"path": "sources/<sha>.md", "sha256": "...", "size": 123}]
}
```

`documents.jsonl`：`path / filename / language / cleaned_text / meta / sha256 / size / mime / source`

`chunks.jsonl`：`path / ordinal / heading / content / tokens / meta`（可选 `embedding`）

`labels.jsonl`：`path / target_type / ordinal? / key / value / source / status / confidence?`

## 6. 服务器导入接口

```text
POST /api/kbs/:id/imports?mode=bundle&dry_run=false&prune=false&with_embeddings=false
     multipart: file=kb.bundle.zip
```

返回：

```json
{
  "dry_run": false,
  "documents": 2,
  "chunks": 10,
  "created": 2,
  "skipped": 0,
  "failed": 0,
  "labels_created": 0,
  "pruned": 0,
  "indexed": {"pg_bm25": {"indexed": 10}},
  "errors": []
}
```

导入规则：

- 按 `filename + sha256` 去重；同 filename 不同 sha → 新版本；
- 旧版本 chunk 与引擎索引会清理；
- `documents.jsonl` 的 `path` 作为服务器 `Document.filename`；
- labels 用 `path + ordinal` 映射到服务器 ID，找不到目标则跳过；
- `--prune` 只删除最新文档，不处理历史版本；
- bundle 大小仍受 `MAX_UPLOAD_MB`（默认 1GB）限制，zip 读取有 schema 校验。

## 7. Skill

`offline/skills/local-kb/SKILL.md`：

- 发现 `.ragstudio/`；
- 没有就 init；
- add/build/search/ask；
- 构建完询问是否推送；
- 推送先 dry-run，再 confirm；
- 回答必须带文件/标题引用。

## 8. 已知限制

- 本地切片/清洗逻辑与服务器是两套实现（有意保持本地零服务）；bundle 导入后以本地结果为准。
- 本地向量是 Python 余弦，适合个人/项目库；超大库建议换 sqlite-vec/LanceDB。
- 本地 labels 目前导出为空（接口已就绪，后续可加自动标注）。
- 服务器导入目前同步执行；超大 bundle 建议后续改成 job。
- `--prune` 不删除历史版本，只删除最新文档。

# RAG Studio CONTRACTS v0.1

> 自研 RAG 工作台 + Agent 门面。前后端/引擎按此实现；改契约先改本文。

---

## 0. 已冻结决策

| # | 决策 |
|---|---|
| D1 | 单租户自用；预留 workspace_id 字段，不做多租户 |
| D2 | 知识库（KB）是数据边界；Agent 是知识库的对外门面 |
| D3 | 引擎可插拔：`keyword / vector / hybrid / tree / graph / rerank` 能力声明 |
| D4 | MVP 引擎：Postgres BM25/Trigram；ES 与向量为可选适配器 |
| D5 | 文档原件本地存储（`data/uploads`），后续可切 MinIO |
| D6 | 解析、清洗、切片、索引都是可重跑的流水线；产物版本化 |
| D7 | LLM 标注与人工标注并存：`source=llm/human`，人工可覆盖 |
| D8 | 召回测试必须展示每个阶段（清洗→切片→各引擎→融合→重排→上下文） |
| D9 | Agent 只用已发布的 KB 配置；会话绑定 Agent + KB 版本 |
| D10 | 端口：Web 7200 / API 7201 / Build Agent 7202 / PG 7210 / Redis 7211 / ES 7212 |

---

## 1. API（前缀 `/api`）

### 1.1 知识库

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/kbs` | 列表 |
| POST | `/kbs` | `{name, description?}` |
| GET | `/kbs/:id` | 详情 |
| GET | `/kbs/:id/agent` | 该知识库的问答 Agent（无则自动创建）；知识库即 Agent |
| PATCH | `/kbs/:id` | 改名/描述（同步 Agent 名） |
| DELETE | `/kbs/:id` | 删除（级联文档/chunk/label/agent/引擎索引与文件） |

创建知识库时会自动创建一个同名默认 Agent。

### 1.2 文档

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/kbs/:id/documents` | multipart `file`；支持 md/txt/pdf/docx/xlsx/pptx/html；返回 201 Document；单文件，zip 请用 batch |
| POST | `/kbs/:id/documents/batch` | multipart `files[]`；支持多文件/文件夹/zip；返回 `{files,created,duplicates,failed,documents,results}` |
| GET | `/kbs/:id/documents` | 列表（分页） |
| GET | `/documents/:id` | 详情（含原文/清洗文本/状态/错误） |
| DELETE | `/documents/:id` | 删除文档与索引 |
| POST | `/documents/:id/process` | 202；执行 解析→清洗→切片→索引 |
| GET | `/documents/:id/chunks` | chunk 列表 |
| PATCH | `/chunks/:id` | `{content?, metadata?}` 人工修改；重算 search_tokens/embedding 并同步引擎索引 |
| PATCH | `/documents/:id` | `{meta?}` 合并文档 metadata（例如 `{"acl":["team-a"]}`） |
| DELETE | `/chunks/:id` | 删除 chunk 并同步所有已启用引擎索引 |
| GET | `/documents/:id/clean-preview` | 清洗前后 diff |
| GET | `/documents/:id/versions` | 版本链（version desc） |

上传限制：
- 单文件上限 `MAX_UPLOAD_MB`（默认 1024，含 zip 包本身）；
- 文件夹/批量上传不按总量截断；
- zip 解压单文件同样受 `MAX_UPLOAD_MB` 限制，另有 `MAX_ARCHIVE_MB`（默认 4096）与 `MAX_ARCHIVE_ENTRIES`（默认 2000）防 zip bomb；
- zip 内仅解压 `.md .markdown .txt .pdf .docx`，跳过目录/隐藏文件/`__MACOSX`，拒绝路径穿越。

### 1.2.1 作业 / 版本

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/documents/:id/process` | 202 `{status, job_id, document_id, job_status, reused}` |
| GET | `/jobs/:id` | 作业状态/进度/结果/错误 |
| GET | `/jobs?status=` | 作业列表 |
| POST | `/jobs/:id/cancel` | 取消（阶段检查点生效） |
| GET | `/documents/:id/versions` | 版本链（version desc，含 is_latest） |

作业状态：`queued → running → succeeded | failed | cancelled`；并发 2，失败重试 2 次，重启恢复 queued。

文档版本：`version / parent_id / is_latest / content_hash`；同内容重复上传 409；改版生成新 version，旧版 `is_latest=false` 并清理旧索引。

### 1.3 标注

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/documents/:id/labels/auto` | LLM 自动标注（doc + chunks） |
| POST | `/chunks/:id/labels/auto` | 单 chunk 自动标注 |
| GET | `/labels?kb_id=&status=&target_type=` | 标注列表 |
| PATCH | `/labels/:id` | `{status, value?}` 人工接受/修改/驳回 |
| GET | `/labels/schema` | 可用标注类型与取值（含 version） |
| POST | `/documents/:id/labels/qa?max_chunks=3` | 按 chunk 生成 QA 对（target=chunk, key=qa_pairs） |
| POST | `/labels/bulk` | `{ids[], status, reviewer?}` 批量审核 |
| GET | `/labels/consistency?kb_id=` | 按 target/key 统计 approved/rejected/pending/conflicts |

### 1.4 引擎

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/engines` | 已注册引擎与 capabilities |
| GET | `/kbs/:id/engines` | 该库引擎配置 |
| PUT | `/kbs/:id/engines` | 保存引擎配置（可多个） |
| GET | `/kbs/:id/engines/health` | 各引擎健康检查 |

### 1.5 召回 / 编排测试

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/kbs/:id/retrieval/test` | `{query, top_k?, engines?, rewrite?, multi_query?, hyde?, compression?, min_score?, rerank?, rerank_top_n?, filters?, history?}` → 分阶段结果 |
| POST | `/kbs/:id/retrieval/runs` | 保存一次测试（配置+结果） |
| GET | `/kbs/:id/retrieval/runs` | 历史 |
| GET | `/retrieval/runs/:id` | 详情 |

返回结构：

```json
{
  "query": "...",
  "stages": {
    "clean": {"query": "..."},
    "chunk_hits": [{"engine": "pg_bm25", "hits": [...]}],
    "fused": [{"chunk_id": "...", "score": 0.82, "sources": ["pg_bm25"]}],
    "reranked": [...],
    "context": [{"index": 1, "chunk_id": "...", "chunk_ids": ["..."], "content": "...", "tokens": 42}],
    "context_meta": {"tokens": 420, "token_budget": 2400, "truncated": false, "documents": 2}
  },
  "latency_ms": 42,
  "refused": false,
  "rewrite": {"enabled": true, "queries": ["..."], "source": "llm"},
  "timings": {"rewrite_ms": 0, "engines": {"pg_bm25": 3}, "fusion_ms": 0, "total_ms": 42}
}
```

- `fused[].score` 是 [0,1] 相关度（用于 `min_score` 拒答），`fused[].rrf` 是 RRF 排序分；
- `stages.fusion` 额外返回 `requested_min_score / relative_floor / effective_min_score / top_score / weights`；
- `stages.context` 为合并后的上下文项（`chunk_ids` 可能包含多个相邻 chunk），`stages.context_meta` 为 token/截断统计；
- `refused=true` 表示没有达到 `effective_min_score` 的内容，Agent 应直接拒答，不调用 LLM。
- `stages.rerank`：`{enabled, applied, provider, model, candidates, error}`；`applied=true` 时 `fused[].rerank_score` 为精排分（[0,1]），`score` 取相关度与精排分较大值；
- `stages.filters`：`{document_ids, exclude_document_ids, labels, principals, allowed_chunks, filtered_out, acl_filtered}`；`filters.labels` 为 `[{"key","value","status"}]`（条件间 AND，`value` 可为列表；`status` 默认 `approved`，`any` 不限），支持 chunk 与 document 标注；`filters.principals` 按 `Document.meta.acl` 过滤（空/`public`/`*` 公开）；
- `stages.context_meta` 额外包含 `expand_parent / injection_flags`；Agent Chat 请求可用 `X-Principals` 头做文档 ACL；
- `history`：`[{role, content}]`，配合 `rewrite` 做多轮指代消解，`stages.rewrite.standalone` 为消解后的独立查询（失败时回退为「上一问 + 当前问」）；
- Agent Chat 请求体支持可选 `filters`，SSE `retrieval` 事件附带 `rewrite / rerank / filters`；`token` 事件为逐段流式 delta。

### 1.6 评测

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/kbs/:id/eval-sets` | `{name}` |
| POST | `/eval-sets/:id/cases` | `{question, expected_chunk_ids?, expected_answer?}` |
| POST | `/eval-sets/:id/run` | `{k?, config?}`；跑检索/答案指标，config 可传 rewrite/rerank/min_score/filters/answer_mode |
| GET | `/eval-sets/:id` | 用例与最近结果 |
| GET | `/eval-runs/:id` | 指标明细 |

指标：`hit@k`、`mrr`、`nDCG`；答案侧 `answer_relevancy`、`faithfulness`、`answer_f1`、`answer_exact`。每次 run 的 `details` 记录 `config / retrieval_config / answer_mode / cases`，可比较不同检索配置。

### 1.7 Agent

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/agents` | 列表 |
| POST | `/agents` | `{name, kb_id, prompt?, model?, top_k?}` |
| GET | `/agents/:id` | 详情 |
| PATCH | `/agents/:id` | 更新 |
| POST | `/agents/:id/chat` | SSE；`{message, conversation_id?}` |
| GET | `/agents/:id/conversations` | 历史会话 |
| GET | `/conversations/:id` | 消息与引用（assistant 含 usage/cost/延迟/mode） |
| DELETE | `/conversations/:id` | 删除会话（消息与反馈级联） |
| POST | `/agents/:id/key` | 生成 API Key（仅返回一次，库内只存 hash+hint） |
| DELETE | `/agents/:id/key` | 删除 Key（恢复匿名） |
| POST | `/messages/:id/feedback` | `{rating:-1|1, comment?}` |
| GET | `/agents/:id/feedback` | 反馈列表 |

### 1.8 Build Agent（R371-R377）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/kbs/:id/build-sessions` | 创建/复用 Build 会话 `{goal?, reuse?}` |
| GET | `/kbs/:id/build-sessions` | 会话列表 |
| GET | `/build-sessions/:id` | 会话详情 |
| GET | `/build-sessions/:id/status` | 9 步状态 + 阻塞 + 下一步 + 统计；`check_health=true` 检查引擎 |
| GET | `/build-sessions/:id/events` | 审计事件（执行/跳过/失败/聊天） |
| GET | `/build-sessions/:id/messages` | Build Chat 消息 |
| POST | `/build-sessions/:id/steps/:key/run` | 执行步骤 `{confirm?, params?}`；破坏性动作需 `confirm` |
| POST | `/build-sessions/:id/steps/:key/skip` | 跳过步骤 |
| POST | `/build-sessions/:id/steps/:key/reset` | 清除人工覆盖 |
| POST | `/build-sessions/:id/chat` | SSE 代理到 OpenCode sidecar |

步骤 key：`upload / process / chunks / labels / engines / retrieval / eval / agent / acceptance`。
状态：`done / running / pending / blocked / failed / skipped`。
未确认的破坏性动作返回 409 `CONFIRM_REQUIRED`。

Build Chat SSE 事件：`text / tool / usage / error / done`。

### 1.9 本地 bundle 导入

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/kbs/:id/imports` | multipart `file=kb.bundle.zip`；query `mode=bundle&dry_run=&prune=&with_embeddings=` |

返回 `{documents, chunks, created, skipped, failed, labels_created, pruned, indexed, errors}`。

bundle 结构：

```text
manifest.json
sources/<sha>.<ext>
documents.jsonl
chunks.jsonl
labels.jsonl
```

规则：按 `filename + sha256` 去重/版本化；旧版 chunk/索引清理；labels 用 `path + ordinal` 映射；`dry_run` 只校验；`prune` 删除 bundle 中不存在的服务器最新文档。

---

## 2. SSE（Agent Chat）

```text
event: metadata   data: {conversation_id, message_id, agent_id}
event: retrieval  data: {hits: [{chunk_id, document_id, score, content}]}
event: token      data: {delta}
event: citations  data: [{document_id, filename, chunk_id, snippet}]
event: done       data: {message_id, latency_ms, retrieval_ms, llm_ms, usage, cost, mode,
                        memory_messages, quota{monthly_quota_tokens,used_tokens,remaining_tokens}}
event: error      data: {code, message}
```

---

## 3. DB（PostgreSQL）

```text
kb(id, workspace_id null, name, description, created_at, updated_at)

document(id, kb_id fk, filename, mime, size, sha256, storage_path,
         status, raw_text, cleaned_text, error, metadata jsonb,
         version int, parent_id uuid null, is_latest bool, content_hash text,
         created_at, processed_at)

chunk(id, kb_id fk, document_id fk, ordinal, content, heading,
      tokens int, search_tokens text, embedding vector(512),
      metadata jsonb, created_at)

label(id, kb_id fk, target_type, target_id, key, value jsonb,
      source, confidence, status, schema_version text default '1',
      reviewed_by text null, created_at, updated_at)

label_history(id, label_id fk, action, actor, old_value jsonb,
              new_value jsonb, created_at)

engine_config(id, kb_id fk, engine, config jsonb, enabled bool,
              created_at, updated_at)

retrieval_run(id, kb_id fk, query, config jsonb, stages jsonb,
              latency_ms, created_at)

job(id, type, status, target_id, progress jsonb, payload jsonb, result jsonb,
    error text, attempts int, cancel_requested bool,
    created_at, started_at, finished_at)

eval_set(id, kb_id fk, name, created_at)
eval_case(id, eval_set_id fk, question, expected_chunk_ids jsonb,
          expected_answer, created_at)
eval_run(id, eval_set_id fk, status, metrics jsonb, details jsonb,
         created_at, finished_at)

agent(id, kb_id fk, name, prompt, model, top_k,
      api_key_hash text null, api_key_hint text null,
      monthly_quota_tokens int default 0, used_tokens int default 0,
      memory_window int default 8, created_at, updated_at)
conversation(id, agent_id fk, title, created_at)
message(id, conversation_id fk, role, content, citations jsonb,
        usage jsonb null, cost numeric(12,6) null,
        latency_ms int null, retrieval_ms int null, llm_ms int null,
        mode text null, created_at)

feedback(id, message_id fk, rating int, comment text, created_at)

build_session(id, kb_id fk, goal, status, current_step, data jsonb,
              created_at, updated_at)
build_step(id, session_id fk, key, status, data jsonb, error,
           updated_at, unique(session_id, key))
build_message(id, session_id fk, role, content, tool_calls jsonb, created_at)
build_event(id, session_id fk, type, message, data jsonb, created_at)
```

状态：

```text
document.status: uploaded → parsing → parsed → cleaning → chunked → indexing → ready
                                                              ↘ failed
label.status:   pending → approved | rejected
eval_run.status: queued → running → succeeded | failed
```

索引：

```text
ix_document_kb(kb_id, created_at desc)
ix_chunk_doc(document_id, ordinal)
ix_chunk_fts using gin(to_tsvector('simple', search_tokens))
ix_chunk_embedding using hnsw (embedding vector_cosine_ops)
ix_label_target(target_type, target_id)
```

---

## 4. Engine 接口

```python
class Capability(StrEnum):
    KEYWORD = "keyword"
    VECTOR = "vector"
    HYBRID = "hybrid"
    TREE = "tree"
    GRAPH = "graph"
    RERANK = "rerank"

@dataclass
class Hit:
    chunk_id: str
    document_id: str
    content: str
    score: float
    metadata: dict

class Engine(ABC):
    name: str
    capabilities: set[Capability]
    config_model: type[BaseModel]

    async def index(self, kb_id, chunks, config) -> IndexStats: ...
    async def search(self, kb_id, query, top_k, filters, config) -> list[Hit]: ...
    async def delete(self, kb_id, chunk_ids) -> None: ...
    async def health(self) -> Health: ...
```

注册：`@register_engine("pg_bm25")`；`GET /engines` 返回 `{name, capabilities, config_schema}`。

MVP 适配器：

- `pg_bm25`：Postgres FTS + pg_trgm + jieba
- `pg_vector`：pgvector + 本地 embedding
- `es_bm25`：Elasticsearch/OpenSearch
- `sag2`：SQLite FTS5 + BM25 + JEV
- `pageindex`：树索引 + LLM 导航
- `graph`：LightRAG/GraphRAG

---

## 5. 流水线

```text
upload → parse → clean → chunk → [auto-label] → index → ready
```

- 每一步可重跑；重跑生成新产物，旧索引删除后重建；
- `documents/:id/process` 默认串行执行；后续可拆 worker；
- 清洗规则与切片参数存 `metadata/config`，保证可复现。

---

## 6. 错误

```json
{"error":{"code":"VALIDATION_ERROR","message":"...","details":{},"request_id":"..."}}
```

`VALIDATION_ERROR / NOT_FOUND / CONFLICT / UNSUPPORTED_FILE / PARSE_FAILED / ENGINE_UNAVAILABLE / LLM_ERROR / UNAUTHORIZED`

---

## 7. 待定

- SAG2 的 JEV：OpenRouter 还是本地 reranker；
- PageIndex 许可证与索引格式；
- ES vs OpenSearch；
- 标注 schema 的完整字段；
- 多 KB Agent / 多租户；
- MinIO 切换时机。


---

## 8. Parsing meta

`document.meta` 解析元数据：

```json
{
  "pages": 2,
  "tables": 1,
  "ocr_used": false,
  "ocr_pages": [],
  "language": "mixed",
  "parser": "pymupdf"
}
```

- PDF：pymupdf 阅读顺序 + pdfplumber 表格（Markdown）；扫描页可 OCR。
- DOCX：段落 + 表格按正文顺序。
- `PARSE_FAILED` 422 表示解析失败。

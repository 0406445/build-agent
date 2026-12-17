# RAG Studio SDK & Webhooks（R368）

- REST API：`http://localhost:7201/api`（OpenAPI：`/openapi.json`）
- Web：`http://localhost:7200`
- 本目录包含：Python SDK、TypeScript SDK、出站 Webhook 约定。

字段名与后端 JSON 完全一致（`snake_case`），不做本地改名。

---

## 1. Python SDK

文件：`sdk/python/rag_studio.py`（单文件，仅依赖 API 已带的 `httpx`，无需安装依赖）。

```bash
# 用法一：直接放进项目 / PYTHONPATH
PYTHONPATH=/path/to/sdk/python python your_script.py
```

```python
from rag_studio import Client

with Client("http://localhost:7201/api") as client:
    kb = client.create_kb("demo", "示例库")

    # 单库引擎配置走 REST（SDK 暂未封装）：PUT /kbs/:id/engines
    doc = client.upload_document(kb["id"], "notes.md")
    job_id = client.process_document(doc["id"])     # -> job_id
    job = client.wait_job(job_id, timeout=180)      # 等到 succeeded/failed/cancelled
    print(job["status"], job["result"]["chunks"])

    result = client.retrieval_test(kb["id"], "怎么部署？", top_k=5, rewrite=False)
    for hit in result["stages"]["fused"]:
        print(round(hit["score"], 4), hit["chunk_id"])

    agent = client.create_agent("demo-agent", kb["id"], top_k=3)
    for event in client.chat(agent["id"], "怎么部署？"):
        if event.event == "token":
            print(event.data["delta"], end="", flush=True)
        elif event.event == "done":
            client.feedback(event.data["message_id"], 1, "很有帮助")
```

### 方法

| 方法 | 接口 |
|---|---|
| `list_kbs()` / `create_kb(name, description="")` / `get_kb(id)` / `delete_kb(id)` | `GET/POST /kbs`、`GET/DELETE /kbs/:id` |
| `list_documents(kb_id)` / `upload_document(kb_id, file_path)` | `GET/POST /kbs/:id/documents`（multipart `file`） |
| `get_document(id)` / `list_chunks(id)` / `delete_document(id)` | `/documents/:id`、`/documents/:id/chunks` |
| `process_document(doc_id) -> job_id` | `POST /documents/:id/process` |
| `get_job(id)` / `wait_job(id)` / `list_jobs(...)` / `cancel_job(id)` | `/jobs...` |
| `retrieval_test(kb_id, query, **opts)` | `POST /kbs/:id/retrieval/test` |
| `save_retrieval_run(kb_id, query, **opts)` | `POST /kbs/:id/retrieval/runs` |
| `list_agents()` / `create_agent(...)` / `get_agent(id)` / `update_agent(id, **fields)` / `delete_agent(id)` | `/agents...` |
| `chat(agent_id, message, conversation_id=None, api_key=None)` | `POST /agents/:id/chat`（SSE） |
| `conversation(id)` | `GET /conversations/:id` |
| `feedback(message_id, rating, comment=None)` | `POST /messages/:id/feedback`（`rating` 只能是 `-1` / `1`） |

`retrieval_test` / `save_retrieval_run` 只接受这些选项：`top_k`、`engines`、
`rewrite`、`multi_query`、`hyde`、`compression`、`min_score`（拼错会直接
`ValueError`，不发请求）。

### SSE

`chat()` 返回**惰性**迭代器（第一次迭代才发请求），每项是
`SSEEvent(event: str, data: Any)`，`data` 已按 JSON 解析：

| event | data |
|---|---|
| `metadata` | `{conversation_id, message_id, agent_id, memory_messages}` |
| `retrieval` | `{hits, timings, refused, rewrite}` |
| `token` | `{delta}` |
| `citations` | `[{document_id, filename, chunk_id, snippet}]` |
| `done` | `{message_id, latency_ms, retrieval_ms, llm_ms, usage, cost, mode, memory_messages, quota}` |
| `error` | `{code, message}` |

401 / 429 与其它错误一样抛 `RagStudioError`（带 `.status_code`、`.code`、
`.details`、`.request_id`），在开始迭代时抛出。

---

## 2. TypeScript SDK

文件：`sdk/typescript/rag-studio.ts`，零依赖（只用 `fetch` / `FormData` /
`ReadableStream`，浏览器与 Node 18+ 均可）。

```ts
import { Client } from "./sdk/typescript/rag-studio";

const client = new Client({ baseUrl: "http://localhost:7201/api" });

const kb = await client.createKb("demo");
const doc = await client.uploadDocument(kb.id, file);          // File 或 Blob + filename
const started = await client.processDocument(doc.id);
const job = await client.waitJob(started.job_id);
console.log(job.status, job.result);

const result = await client.retrievalTest(kb.id, "怎么部署？", { top_k: 5 });
console.log(result.stages.fused);

// ReadableStream<RagStudioEvent>
const stream = await client.chat(agentId, "怎么部署？");
for await (const event of client.chatEvents(agentId, "怎么部署？")) {
  if (event.event === "token") process.stdout.write(event.data.delta);
}
```

- 类型：`KB`、`DocumentOut`、`DocumentDetail`、`Chunk`、`Job`、
  `ProcessDocumentResponse`、`RetrievalResponse`、`RetrievalStages`、`Agent`、
  `Feedback`、`ConversationDetail`，SSE 事件为 discriminated union
  `RagStudioEvent`。
- 方法：`listKbs/createKb/getKb/deleteKb`、`listDocuments/uploadDocument/
  getDocument/deleteDocument/listChunks`、`processDocument`、`getJob/listJobs/
  cancelJob/waitJob`、`retrievalTest/saveRetrievalRun`、`listAgents/createAgent/
  getAgent/updateAgent/deleteAgent`、`chat/chatEvents`、`getConversation`、
  `feedback`。
- 401/429 在 `chat()` 返回流之前抛 `RagStudioError`（`.status/.code/.details`）。

类型检查（无 tsconfig 时）：

```bash
tsc --noEmit --strict --target es2022 --module esnext \
  --moduleResolution bundler --lib es2022,dom,dom.iterable \
  sdk/typescript/rag-studio.ts
```

---

## 3. 出站 Webhook

实现在 `apps/api/app/services/webhooks.py`，由流水线 / 评测在成功后调用
`emit(event, payload)`。

### 配置（环境变量，未配置即关闭）

| 变量 | 说明 |
|---|---|
| `RAG_WEBHOOK_URL` | 目标地址；为空则 `emit()` 直接返回 `False`，不发请求 |
| `RAG_WEBHOOK_SECRET` | 非空时对**原始 body** 做 HMAC-SHA256，写 `X-RAG-Signature` |

```bash
export RAG_WEBHOOK_URL="https://example.com/rag-hook"
export RAG_WEBHOOK_SECRET="your-secret"
```

### 请求

```http
POST <RAG_WEBHOOK_URL>
Content-Type: application/json
X-RAG-Event: document.ready
X-RAG-Signature: sha256=<hex hmac of raw body>
```

超时 5s；非 2xx、连接失败、超时都只写日志并返回 `False`，**不会影响**
文档流水线 / 评测结果。当前不做重试（接收端应幂等）。

### 事件

| event | 触发点 | payload |
|---|---|---|
| `document.ready` | `processing.process_document` 把文档置为 `ready` 并提交后 | `{kb_id, document_id, filename, version, chunks}` |
| `eval.completed` | `evaluation.run_eval` 把 run 置为 `succeeded` 并提交后 | `{eval_set_id, eval_run_id, metrics}` |

`metrics` 是 `{hit, mrr, ndcg}`（0–1，按用例数平均）。

### 校验签名

Python：

```python
import hashlib, hmac

def verify(secret: str, raw_body: bytes, header: str | None) -> bool:
    if not header:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header)
```

Node：

```ts
import { createHmac, timingSafeEqual } from "node:crypto";

function verify(secret: string, rawBody: Buffer, header?: string) {
  if (!header) return false;
  const expected = "sha256=" + createHmac("sha256", secret).update(rawBody).digest("hex");
  return header.length === expected.length && timingSafeEqual(Buffer.from(header), Buffer.from(expected));
}
```

注意：签名基于原始字节，先验签再做 `JSON.parse`。

---

## 4. 错误格式

所有 API 错误：

```json
{"error": {"code": "NOT_FOUND", "message": "...", "details": {}, "request_id": "..."}}
```

两个 SDK 都把它映射成 `RagStudioError`（`status_code`/`status`、`code`、
`details`、`request_id`/`requestId`）。

## 5. 已知限制 / 风险

- Webhook 在流水线协程里 `await`：接收端慢会拖慢作业（最长 5s），且失败不重试。
- Webhook 不做事件去重，重试作业（同一文档）会重复投递 `document.ready`，接收端需幂等。
- SDK 未封装引擎配置（`PUT /kbs/:id/engines`）、评测、标注等接口，需要时用 REST。
- Python SDK 是同步客户端（`httpx.Client`），异步项目请自行包一层线程池。
- TypeScript SDK 的事件 union 只覆盖已知事件；未知事件运行时会照常产出，类型上不可见。

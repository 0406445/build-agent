/**
 * RAG Studio TypeScript SDK（R368）。
 *
 * 零依赖：只用 `fetch` / `FormData` / `ReadableStream`（浏览器与 Node 18+ 均可）。
 * 字段名与后端 JSON 完全一致（snake_case）。
 *
 * ```ts
 * import { Client } from "./rag-studio";
 *
 * const client = new Client({ baseUrl: "http://localhost:7201/api" });
 * const kb = await client.createKb("demo");
 * const doc = await client.uploadDocument(kb.id, file);
 * const started = await client.processDocument(doc.id);
 * const job = await client.waitJob(started.job_id);
 * console.log(job.status, job.result);
 *
 * const result = await client.retrievalTest(kb.id, "部署步骤", { top_k: 5 });
 * console.log(result.stages.fused);
 *
 * const stream = await client.chat(agentId, "怎么部署？");
 * for await (const event of client.chatEvents(agentId, "怎么部署？")) {
 *   if (event.event === "token") process.stdout.write(event.data.delta);
 * }
 * ```
 */

// --------------------------------------------------------------------------- //
// 类型（对齐 CONTRACTS / pydantic schema）
// --------------------------------------------------------------------------- //

export interface KB {
  id: string;
  name: string;
  description: string;
  created_at: string;
  updated_at: string;
}

export type DocumentStatus =
  | "uploaded"
  | "parsing"
  | "parsed"
  | "cleaning"
  | "chunked"
  | "indexing"
  | "ready"
  | "failed";

export interface DocumentOut {
  id: string;
  kb_id: string;
  filename: string;
  mime: string;
  size: number;
  sha256: string;
  status: DocumentStatus | string;
  version: number;
  parent_id: string | null;
  is_latest: boolean;
  content_hash: string | null;
  error: string | null;
  meta: Record<string, unknown>;
  created_at: string;
  processed_at: string | null;
}

export interface DocumentDetail extends DocumentOut {
  raw_text: string | null;
  cleaned_text: string | null;
}

export interface Chunk {
  id: string;
  kb_id: string;
  document_id: string;
  ordinal: number;
  content: string;
  heading: string | null;
  tokens: number;
  meta: Record<string, unknown>;
}

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface Job {
  id: string;
  type: string;
  status: JobStatus;
  target_id: string | null;
  progress: Record<string, unknown>;
  payload: Record<string, unknown>;
  result: Record<string, unknown>;
  error: string | null;
  attempts: number;
  cancel_requested: boolean;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface ProcessDocumentResponse {
  status: string;
  job_id: string;
  document_id: string;
  job_status: JobStatus;
  reused: boolean;
}

export interface RetrievalRequest {
  query: string;
  top_k?: number;
  engines?: string[];
  rewrite?: boolean;
  multi_query?: boolean;
  hyde?: boolean;
  compression?: boolean;
  min_score?: number;
}

export interface RetrievalHit {
  chunk_id: string;
  document_id: string;
  score: number;
  content: string;
}

export interface RetrievalStages {
  clean?: { query?: string };
  chunk_hits?: Array<{ engine: string; hits: Array<Record<string, unknown>> }>;
  fused?: Array<{
    chunk_id: string;
    document_id?: string;
    score: number;
    rrf?: number;
    content?: string;
    sources?: string[];
  }>;
  reranked?: Array<Record<string, unknown>>;
  context?: Array<{ chunk_id: string; content: string }>;
  rewrite?: {
    enabled?: boolean;
    queries?: string[];
    source?: string;
  };
  timings?: {
    rewrite_ms?: number;
    engines?: Record<string, number>;
    fusion_ms?: number;
    total_ms?: number;
  };
  refused?: boolean;
  [key: string]: unknown;
}

export interface RetrievalResponse {
  query: string;
  stages: RetrievalStages;
  latency_ms: number;
}

export interface Agent {
  id: string;
  kb_id: string;
  name: string;
  prompt: string;
  model: string;
  top_k: number;
  created_at: string;
  updated_at: string;
  api_key_hint: string | null;
  monthly_quota_tokens: number;
  used_tokens: number;
  memory_window: number;
}

export interface AgentCreate {
  name: string;
  kb_id: string;
  prompt?: string;
  model?: string;
  top_k?: number;
  monthly_quota_tokens?: number;
  memory_window?: number;
}

export interface Feedback {
  id: string;
  message_id: string;
  rating: number;
  comment: string | null;
  created_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | string;
  content: string;
  citations: Citation[] | null;
  created_at: string;
  usage: Record<string, unknown> | null;
  cost: number | null;
  latency_ms: number | null;
  retrieval_ms: number | null;
  llm_ms: number | null;
  mode: string | null;
}

export interface ConversationDetail {
  conversation: {
    id: string;
    agent_id: string;
    title: string;
    created_at: string;
  };
  messages: Message[];
}

export interface Citation {
  document_id: string;
  filename: string;
  chunk_id: string;
  snippet: string;
}

// --- SSE 事件 --------------------------------------------------------------- //

export interface MetadataEventData {
  conversation_id: string;
  message_id: string;
  agent_id: string;
  memory_messages?: number;
}

export interface RetrievalEventData {
  hits: RetrievalHit[];
  timings?: Record<string, unknown>;
  refused?: boolean;
  rewrite?: { enabled?: boolean; queries?: string[]; source?: string };
}

export interface TokenEventData {
  delta: string;
}

export interface DoneEventData {
  message_id: string;
  latency_ms: number;
  retrieval_ms: number;
  llm_ms: number;
  usage: Record<string, number>;
  cost: number;
  mode: string;
  memory_messages: number;
  quota: {
    monthly_quota_tokens: number;
    used_tokens: number;
    remaining_tokens: number;
  };
}

export interface ErrorEventData {
  code: string;
  message: string;
}

export interface ChatEventMap {
  metadata: MetadataEventData;
  retrieval: RetrievalEventData;
  token: TokenEventData;
  citations: Citation[];
  done: DoneEventData;
  error: ErrorEventData;
}

/** 已知事件是带类型的 discriminated union；未知事件运行时会照常产出。 */
export type RagStudioEvent = {
  [K in keyof ChatEventMap]: { event: K; data: ChatEventMap[K] };
}[keyof ChatEventMap];

export interface ClientOptions {
  baseUrl?: string;
  apiKey?: string;
  /** 自定义 fetch（测试 / 代理用）。 */
  fetch?: typeof fetch;
}

export const DEFAULT_BASE_URL = "http://localhost:7201/api";
export const JOB_TERMINAL_STATUSES: readonly JobStatus[] = [
  "succeeded",
  "failed",
  "cancelled",
];

// --------------------------------------------------------------------------- //
// 错误
// --------------------------------------------------------------------------- //

export class RagStudioError extends Error {
  readonly status: number | null;
  readonly code: string | null;
  readonly details: Record<string, unknown>;
  readonly requestId: string | null;

  constructor(
    message: string,
    options: {
      status?: number | null;
      code?: string | null;
      details?: Record<string, unknown>;
      requestId?: string | null;
    } = {},
  ) {
    super(message);
    this.name = "RagStudioError";
    this.status = options.status ?? null;
    this.code = options.code ?? null;
    this.details = options.details ?? {};
    this.requestId = options.requestId ?? null;
  }

  static async fromResponse(response: Response): Promise<RagStudioError> {
    let message = response.statusText || `HTTP ${response.status}`;
    let code: string | null = null;
    let details: Record<string, unknown> = {};
    let requestId: string | null = null;
    try {
      const body = (await response.json()) as {
        error?: {
          code?: string;
          message?: string;
          details?: Record<string, unknown>;
          request_id?: string | null;
        };
      };
      if (body?.error) {
        code = body.error.code ?? null;
        message = body.error.message ?? message;
        details = body.error.details ?? {};
        requestId = body.error.request_id ?? null;
      }
    } catch {
      // 非 JSON 错误体：保留 HTTP 状态文本
    }
    return new RagStudioError(message, {
      status: response.status,
      code,
      details,
      requestId,
    });
  }

  toString(): string {
    const prefix = this.status ? `[${this.status} ${this.code ?? ""}] ` : "";
    return `${prefix}${this.message}`;
  }
}

// --------------------------------------------------------------------------- //
// SSE 解析
// --------------------------------------------------------------------------- //

function parseSSEData(raw: string): unknown {
  if (raw === "") return null;
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
}

/** 把 fetch 的字节流解码成 SSE 事件流。 */
export function createSSEStream(
  source: ReadableStream<Uint8Array>,
): ReadableStream<RagStudioEvent> {
  const decoder = new TextDecoder();
  return new ReadableStream<RagStudioEvent>({
    async start(controller) {
      const reader = source.getReader();
      let buffer = "";
      let event = "message";
      let dataLines: string[] = [];

      const dispatch = () => {
        if (dataLines.length === 0 && event === "message") return;
        const data = parseSSEData(dataLines.join("\n"));
        controller.enqueue({ event, data } as RagStudioEvent);
        event = "message";
        dataLines = [];
      };

      const consumeLine = (line: string) => {
        if (line === "") {
          dispatch();
          return;
        }
        if (line.startsWith(":")) return; // 注释 / 心跳
        const sep = line.indexOf(":");
        const field = sep === -1 ? line : line.slice(0, sep);
        let value = sep === -1 ? "" : line.slice(sep + 1);
        if (value.startsWith(" ")) value = value.slice(1);
        if (field === "event") event = value;
        else if (field === "data") dataLines.push(value);
      };

      try {
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          let index = buffer.indexOf("\n");
          while (index >= 0) {
            const line = buffer.slice(0, index).replace(/\r$/, "");
            buffer = buffer.slice(index + 1);
            consumeLine(line);
            index = buffer.indexOf("\n");
          }
        }
        buffer += decoder.decode();
        if (buffer.length > 0) {
          for (const line of buffer.split("\n")) {
            consumeLine(line.replace(/\r$/, ""));
          }
        }
        dispatch();
        controller.close();
      } catch (error) {
        controller.error(error);
      } finally {
        reader.releaseLock();
      }
    },
  });
}

// --------------------------------------------------------------------------- //
// 客户端
// --------------------------------------------------------------------------- //

export class Client {
  readonly baseUrl: string;
  readonly apiKey: string | null;
  private readonly fetchImpl: typeof fetch;

  constructor(options: ClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? DEFAULT_BASE_URL).replace(/\/+$/, "");
    this.apiKey = options.apiKey ?? null;
    this.fetchImpl = options.fetch ?? fetch;
  }

  // --- 内部 ------------------------------------------------------------ //

  private headers(extra: Record<string, string> = {}): Headers {
    const headers = new Headers(extra);
    headers.set("Accept", "application/json");
    if (this.apiKey) headers.set("X-API-Key", this.apiKey);
    return headers;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
      ...init,
      headers: this.headers(init.headers as Record<string, string> | undefined),
    });
    if (!response.ok) throw await RagStudioError.fromResponse(response);
    if (response.status === 204) return undefined as T;
    const text = await response.text();
    if (!text) return undefined as T;
    return JSON.parse(text) as T;
  }

  private jsonRequest<T>(
    method: string,
    path: string,
    body?: unknown,
  ): Promise<T> {
    return this.request<T>(path, {
      method,
      headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  }

  // --- 知识库 ---------------------------------------------------------- //

  listKbs(): Promise<KB[]> {
    return this.request<KB[]>("/kbs");
  }

  createKb(name: string, description = ""): Promise<KB> {
    return this.jsonRequest<KB>("POST", "/kbs", { name, description });
  }

  getKb(kbId: string): Promise<KB> {
    return this.request<KB>(`/kbs/${kbId}`);
  }

  deleteKb(kbId: string): Promise<void> {
    return this.request<void>(`/kbs/${kbId}`, { method: "DELETE" });
  }

  // --- 文档 ------------------------------------------------------------ //

  listDocuments(kbId: string): Promise<DocumentOut[]> {
    return this.request<DocumentOut[]>(`/kbs/${kbId}/documents`);
  }

  /** multipart 上传；浏览器可直接传 `File`，Node 传 `Blob` + 文件名。 */
  uploadDocument(
    kbId: string,
    file: Blob,
    filename?: string,
  ): Promise<DocumentOut> {
    const form = new FormData();
    const name =
      filename ??
      (typeof File !== "undefined" && file instanceof File
        ? file.name
        : "upload.bin");
    form.append("file", file, name);
    return this.request<DocumentOut>(`/kbs/${kbId}/documents`, {
      method: "POST",
      body: form,
    });
  }

  getDocument(documentId: string): Promise<DocumentDetail> {
    return this.request<DocumentDetail>(`/documents/${documentId}`);
  }

  deleteDocument(documentId: string): Promise<void> {
    return this.request<void>(`/documents/${documentId}`, { method: "DELETE" });
  }

  listChunks(documentId: string): Promise<Chunk[]> {
    return this.request<Chunk[]>(`/documents/${documentId}/chunks`);
  }

  // --- 处理 / 作业 ------------------------------------------------------ //

  processDocument(documentId: string): Promise<ProcessDocumentResponse> {
    return this.jsonRequest<ProcessDocumentResponse>(
      "POST",
      `/documents/${documentId}/process`,
    );
  }

  getJob(jobId: string): Promise<Job> {
    return this.request<Job>(`/jobs/${jobId}`);
  }

  listJobs(
    params: {
      status?: JobStatus;
      type?: string;
      target_id?: string;
      limit?: number;
    } = {},
  ): Promise<Job[]> {
    const search = new URLSearchParams();
    if (params.status) search.set("status", params.status);
    if (params.type) search.set("type", params.type);
    if (params.target_id) search.set("target_id", params.target_id);
    if (params.limit !== undefined) search.set("limit", String(params.limit));
    const query = search.toString();
    return this.request<Job[]>(`/jobs${query ? `?${query}` : ""}`);
  }

  cancelJob(jobId: string): Promise<Job> {
    return this.jsonRequest<Job>("POST", `/jobs/${jobId}/cancel`);
  }

  async waitJob(
    jobId: string,
    options: { timeoutMs?: number; intervalMs?: number } = {},
  ): Promise<Job> {
    const timeoutMs = options.timeoutMs ?? 600_000;
    const intervalMs = options.intervalMs ?? 500;
    const deadline = Date.now() + timeoutMs;
    for (;;) {
      const job = await this.getJob(jobId);
      if (JOB_TERMINAL_STATUSES.includes(job.status)) return job;
      if (Date.now() >= deadline) {
        throw new RagStudioError(`job ${jobId} not finished after ${timeoutMs}ms`, {
          code: "TIMEOUT",
          details: { job_id: jobId, status: job.status },
        });
      }
      await new Promise((resolve) => setTimeout(resolve, intervalMs));
    }
  }

  // --- 召回测试 -------------------------------------------------------- //

  retrievalTest(
    kbId: string,
    query: string,
    options: Omit<RetrievalRequest, "query"> = {},
  ): Promise<RetrievalResponse> {
    return this.jsonRequest<RetrievalResponse>(
      "POST",
      `/kbs/${kbId}/retrieval/test`,
      { query, ...options },
    );
  }

  saveRetrievalRun(
    kbId: string,
    query: string,
    options: Omit<RetrievalRequest, "query"> = {},
  ): Promise<RetrievalResponse & { id: string; kb_id: string; created_at: string }> {
    return this.jsonRequest("POST", `/kbs/${kbId}/retrieval/runs`, {
      query,
      ...options,
    });
  }

  // --- Agent ----------------------------------------------------------- //

  listAgents(): Promise<Agent[]> {
    return this.request<Agent[]>("/agents");
  }

  createAgent(payload: AgentCreate): Promise<Agent> {
    return this.jsonRequest<Agent>("POST", "/agents", payload);
  }

  getAgent(agentId: string): Promise<Agent> {
    return this.request<Agent>(`/agents/${agentId}`);
  }

  updateAgent(
    agentId: string,
    payload: Partial<Omit<AgentCreate, "kb_id">>,
  ): Promise<Agent> {
    return this.jsonRequest<Agent>("PATCH", `/agents/${agentId}`, payload);
  }

  deleteAgent(agentId: string): Promise<void> {
    return this.request<void>(`/agents/${agentId}`, { method: "DELETE" });
  }

  // --- Chat（SSE）------------------------------------------------------ //

  /**
   * 发起 chat 并返回解析后的 SSE 流。
   *
   * 401（缺 key） / 429（配额）在返回流之前抛出 `RagStudioError`。
   */
  async chat(
    agentId: string,
    message: string,
    conversationId?: string,
    init: { apiKey?: string } = {},
  ): Promise<ReadableStream<RagStudioEvent>> {
    const body: Record<string, unknown> = { message };
    if (conversationId) body.conversation_id = conversationId;
    const headers = this.headers({
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    });
    if (init.apiKey) headers.set("X-API-Key", init.apiKey);

    const response = await this.fetchImpl(`${this.baseUrl}/agents/${agentId}/chat`, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    });
    if (!response.ok) throw await RagStudioError.fromResponse(response);
    if (!response.body) {
      throw new RagStudioError("chat response has no body", { status: response.status });
    }
    return createSSEStream(response.body);
  }

  /** `chat()` 的 async generator 版本，方便 `for await`。 */
  async *chatEvents(
    agentId: string,
    message: string,
    conversationId?: string,
    init: { apiKey?: string } = {},
  ): AsyncGenerator<RagStudioEvent, void, void> {
    const stream = await this.chat(agentId, message, conversationId, init);
    const reader = stream.getReader();
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) return;
        yield value;
      }
    } finally {
      reader.releaseLock();
    }
  }

  getConversation(conversationId: string): Promise<ConversationDetail> {
    return this.request<ConversationDetail>(`/conversations/${conversationId}`);
  }

  // --- 反馈 ------------------------------------------------------------ //

  feedback(messageId: string, rating: -1 | 1, comment?: string): Promise<Feedback> {
    const body: Record<string, unknown> = { rating };
    if (comment !== undefined) body.comment = comment;
    return this.jsonRequest<Feedback>("POST", `/messages/${messageId}/feedback`, body);
  }
}

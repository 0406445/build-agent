/**
 * RAG Studio 共享类型（与 docs/CONTRACTS.md 同步）。
 */

export type UUID = string;
export type ISODateTime = string;

export type DocumentStatus =
  | "uploaded"
  | "parsing"
  | "parsed"
  | "cleaning"
  | "chunked"
  | "indexing"
  | "ready"
  | "failed";

export type LabelStatus = "pending" | "approved" | "rejected";
export type LabelSource = "llm" | "human";
export type LabelTarget = "document" | "chunk";
export type RunStatus = "queued" | "running" | "succeeded" | "failed";

export interface KnowledgeBase {
  id: UUID;
  name: string;
  description: string;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface Document {
  id: UUID;
  kb_id: UUID;
  filename: string;
  mime: string;
  size: number;
  sha256: string;
  status: DocumentStatus;
  error: string | null;
  metadata: Record<string, unknown>;
  created_at: ISODateTime;
  processed_at: ISODateTime | null;
}

export interface Chunk {
  id: UUID;
  kb_id: UUID;
  document_id: UUID;
  ordinal: number;
  content: string;
  heading: string | null;
  tokens: number;
  metadata: Record<string, unknown>;
}

export interface Label {
  id: UUID;
  kb_id: UUID;
  target_type: LabelTarget;
  target_id: UUID;
  key: string;
  value: unknown;
  source: LabelSource;
  confidence: number | null;
  status: LabelStatus;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export type EngineCapability =
  | "keyword"
  | "vector"
  | "hybrid"
  | "tree"
  | "graph"
  | "rerank";

export interface EngineInfo {
  name: string;
  capabilities: EngineCapability[];
  config_schema: Record<string, unknown>;
}

export interface Hit {
  chunk_id: UUID;
  document_id: UUID;
  content: string;
  score: number;
  metadata: Record<string, unknown>;
}

export interface RetrievalStage {
  engine?: string;
  hits?: Hit[];
}

export interface RetrievalResult {
  query: string;
  stages: {
    clean?: { query: string };
    chunk_hits?: Array<{ engine: string; hits: Hit[] }>;
    fused?: Array<{ chunk_id: UUID; score: number; sources: string[] }>;
    reranked?: Hit[];
    context?: Array<{ chunk_id: UUID; content: string }>;
  };
  latency_ms: number;
}

export interface Agent {
  id: UUID;
  kb_id: UUID;
  name: string;
  prompt: string;
  model: string;
  top_k: number;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface Conversation {
  id: UUID;
  agent_id: UUID;
  title: string;
  created_at: ISODateTime;
}

export interface Message {
  id: UUID;
  conversation_id: UUID;
  role: "user" | "assistant";
  content: string;
  citations: unknown | null;
  created_at: ISODateTime;
}

export interface ApiError {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
    request_id?: string;
  };
}

export type ChatEvent =
  | { event: "metadata"; data: { conversation_id: UUID; message_id: UUID; agent_id: UUID } }
  | { event: "retrieval"; data: { hits: Hit[] } }
  | { event: "token"; data: { delta: string } }
  | { event: "citations"; data: Array<Record<string, unknown>> }
  | { event: "done"; data: { message_id: UUID; latency_ms: number } }
  | { event: "error"; data: { code: string; message: string } };

/**
 * 契约共享类型（唯一来源）。
 * 修改必须先改 docs/CONTRACTS.md，再由 Contract/Integration 更新本文件。
 * 不要在这里引入运行时依赖。
 */

/* ------------------------------------------------------------------ */
/* 通用                                                                */
/* ------------------------------------------------------------------ */

export type UUID = string;
/** ISO-8601 UTC，例如 2026-12-14T09:00:00Z */
export type ISODateTime = string;

export interface Paginated<T> {
  items: T[];
  next_cursor: string | null;
}

export interface ApiError {
  error: {
    code: ErrorCode;
    message: string;
    details?: Record<string, unknown>;
    request_id?: string;
  };
}

export type ErrorCode =
  | "BUILD_FAILED"
  | "GRAPH_INVALID"
  | "RUNTIME_UNAVAILABLE"
  | "PUBLISH_REQUIRES_VALIDATION"
  | "VERSION_IMMUTABLE"
  | "TOOL_ERROR"
  | "NOT_FOUND"
  | "CONFLICT"
  | "VALIDATION_ERROR"
  | "UNAUTHORIZED";

/* ------------------------------------------------------------------ */
/* 状态枚举                                                            */
/* ------------------------------------------------------------------ */

export const VERSION_STATUSES = [
  "draft",
  "building",
  "draft_built",
  "draft_validated",
  "published",
  "archived",
  "build_failed",
] as const;
export type VersionStatus = (typeof VERSION_STATUSES)[number];

export const BUILD_STATUSES = ["queued", "running", "succeeded", "failed", "cancelled"] as const;
export type BuildStatus = (typeof BUILD_STATUSES)[number];

export const RUNTIME_STATUSES = ["starting", "ready", "unhealthy", "stopped", "failed"] as const;
export type RuntimeStatus = (typeof RUNTIME_STATUSES)[number];

export const RUN_STATUSES = [
  "pending",
  "running",
  "success",
  "error",
  "cancelled",
  "interrupted",
] as const;
export type RunStatus = (typeof RUN_STATUSES)[number];

export type RuntimeKind = "draft" | "prod";
export type CodeSourceKind = "local" | "zip" | "git";
export type MessageRole = "user" | "assistant" | "tool" | "system";

/* ------------------------------------------------------------------ */
/* 实体                                                                */
/* ------------------------------------------------------------------ */

export interface Agent {
  id: UUID;
  name: string;
  slug: string;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface Draft {
  id: UUID;
  agent_id: UUID;
  /** 服务端 workspace 相对路径，例如 workspaces/<agent_id> */
  workspace: string;
  /** 草稿基于的已发布版本，可空（从模板新建） */
  base_version_id: UUID | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface AgentVersion {
  id: UUID;
  agent_id: UUID;
  /** 自增序号，从 1 开始，用于 UI 展示 v1/v2 */
  number: number;
  status: VersionStatus;
  source: CodeSourceKind;
  /** 构建产物的镜像 digest，未构建为 null */
  image_digest: string | null;
  created_at: ISODateTime;
  built_at: ISODateTime | null;
  validated_at: ISODateTime | null;
}

export interface Build {
  id: UUID;
  agent_version_id: UUID;
  status: BuildStatus;
  image_digest: string | null;
  error: ApiError["error"] | null;
  created_at: ISODateTime;
  finished_at: ISODateTime | null;
  duration_ms: number | null;
}

export interface GraphNode {
  id: string;
  name: string;
  type: string;
  /** 业务可读名称，前端优先展示这个 */
  label?: string;
  /** 一句话说明这个步骤做什么 */
  description?: string;
  /** 子图命名空间，主图为 null */
  parent?: string | null;
}

export interface GraphEdge {
  source: string;
  target: string;
  conditional: boolean;
  /** 条件边标签 / 路由名 */
  data: string | null;
  /** 业务可读条件，例如「用户只发来算式时」 */
  label?: string | null;
  /** 条件补充说明 */
  description?: string | null;
}

export interface GraphJSON {
  nodes: GraphNode[];
  edges: GraphEdge[];
  subgraphs: Record<string, { nodes: GraphNode[]; edges: GraphEdge[] }>;
}

export interface GraphSnapshot {
  id: UUID;
  agent_version_id: UUID;
  graph_json: GraphJSON;
  mermaid: string;
  hash: string;
  created_at: ISODateTime;
}

export interface Release {
  id: UUID;
  agent_id: UUID;
  agent_version_id: UUID;
  active: boolean;
  note: string | null;
  published_at: ISODateTime;
}

export interface RuntimeInstance {
  id: UUID;
  agent_version_id: UUID;
  kind: RuntimeKind;
  container_id: string;
  base_url: string;
  status: RuntimeStatus;
  created_at: ISODateTime;
}

export interface BuilderProgress {
  phase?: string;
  last_handoff?: string;
  next?: string;
  updated_at?: ISODateTime;
  source?: string;
}

export interface BuilderSession {
  id: UUID;
  agent_id: UUID;
  title: string;
  status: "active" | "archived";
  external_session_id?: string | null;
  progress?: BuilderProgress | null;
  created_at: ISODateTime;
}

export interface BuilderMessage {
  id: UUID;
  session_id: UUID;
  role: MessageRole;
  content: string;
  tool_calls: unknown | null;
  created_at: ISODateTime;
  /** 该消息是否产生了可撤回的代码改动 */
  code_changed?: boolean;
  /** Builder 轮次是否仍在进行中（刷新后可续接） */
  streaming?: boolean;
}

export interface WorkspaceSnapshot {
  id: UUID;
  session_id: UUID;
  git_commit: string;
  diff: string;
  created_at: ISODateTime;
}

export interface ThreadMap {
  id: UUID;
  agent_id: UUID;
  agent_version_id: UUID;
  aegra_thread_id: string;
  title: string;
  created_at: ISODateTime;
}

export interface RunMap {
  id: UUID;
  thread_map_id: UUID;
  aegra_run_id: string;
  status: RunStatus;
  trace_id: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  tokens: number | null;
  cost: number | null;
  latency_ms: number | null;
  created_at: ISODateTime;
}

export interface OpenQuestion {
  text: string;
  resolved: boolean;
}

export interface Requirement {
  goal: string;
  constraints: string[];
  open_questions: OpenQuestion[];
  assumptions: string[];
  acceptance: string[];
  confirmed_at: ISODateTime | null;
}

export interface ToolInfo {
  name: string;
  description: string;
  args_schema: Record<string, unknown>;
}

export interface ToolTestResult {
  ok: boolean;
  result?: unknown;
  error?: string;
  latency_ms: number;
}

/* ------------------------------------------------------------------ */
/* 请求 / 响应                                                         */
/* ------------------------------------------------------------------ */

export interface CreateAgentRequest {
  name: string;
  slug?: string;
}

export interface UpdateAgentRequest {
  name?: string;
}

/** MVP 只支持 local：服务端把本机目录复制进 agent workspace */
export interface SetCodeSourceRequest {
  kind: "local";
  /** 绝对路径，必须位于 ALLOWED_CODE_ROOTS 白名单内 */
  path: string;
}

export interface CreateBuildRequest {
  /** 默认取当前 draft */
  agent_version_id?: UUID;
}

export interface PublishRequest {
  agent_version_id: UUID;
  note?: string;
}

export interface RollbackRequest {
  release_id: UUID;
}

export interface CreateThreadRequest {
  title?: string;
}

export interface RunStreamRequest {
  /** 用户消息；HITL resume 时为 null */
  input: { messages: Array<{ role: "user"; content: string }> } | null;
  /** HITL 中断恢复值 */
  resume?: unknown;
  /** 覆盖默认助手配置，MVP 留空 */
  config?: Record<string, unknown>;
  /** 本轮用户消息携带的附件 id */
  attachment_ids?: string[];
}

export interface RunTraceResponse {
  run_id: UUID;
  trace_id: string | null;
  langfuse_url: string | null;
}

export interface GraphResponse {
  agent_version_id: UUID;
  graph_json: GraphJSON;
  mermaid: string;
  hash: string;
}

/* ------------------------------------------------------------------ */
/* SSE                                                                 */
/* ------------------------------------------------------------------ */

export type SSEMetadataEvent = { event: "metadata"; data: { run_id: UUID; thread_id: UUID } };
export type SSEMessagesEvent = { event: "messages"; data: [unknown, unknown] };
export type SSEUpdatesEvent = { event: "updates"; data: Record<string, unknown> };
export type SSETasksEvent = { event: "tasks"; data: unknown };
export type SSEValuesEvent = { event: "values"; data: unknown };
export type SSECustomEvent = { event: "custom"; data: unknown };
export type SSEErrorEvent = {
  event: "error";
  data: { code: ErrorCode; message: string };
};
export type SSEEvent =
  | SSEMetadataEvent
  | SSEMessagesEvent
  | SSEUpdatesEvent
  | SSETasksEvent
  | SSEValuesEvent
  | SSECustomEvent
  | SSEErrorEvent;

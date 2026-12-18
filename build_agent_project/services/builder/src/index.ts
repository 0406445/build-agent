/**
 * Builder Runtime sidecar（真实版）。
 *
 * 职责：在 draft workspace 里用 OpenCode headless 跑一轮 coding agent，
 * 把 `opencode run --format json` 的事件流转成平台 SSE。
 *
 * 不负责：构建、发布、版本管理（那些在 Control Plane）。
 */

import { spawn, type ChildProcess } from "node:child_process";
import { cp, mkdir, readdir, realpath, rm, stat, writeFile } from "node:fs/promises";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import { tmpdir } from "node:os";
import {
  basename,
  dirname,
  join,
  relative,
  resolve as resolvePath,
  sep,
} from "node:path";

const PORT = Number(process.env.BUILDER_PORT ?? 7102);
const HOST = process.env.BUILDER_HOST ?? "127.0.0.1";
const VERSION = "0.2.0";
const OPENCODE_BIN = process.env.OPENCODE_BIN ?? "opencode";
const DEFAULT_MODEL = process.env.BUILDER_MODEL ?? "";
const DEFAULT_AGENT = process.env.BUILDER_AGENT ?? "";
const ALLOWED_ROOT = process.env.BUILDER_ALLOWED_ROOT ?? "";
const MAX_RUNTIME_MS = Number(process.env.BUILDER_MAX_RUNTIME_MS ?? 600_000);
const active = new Map<string, ChildProcess>();
const MAX_TOOL_OUTPUT = 8_000;
const ASSETS_DIR =
  process.env.BUILDER_ASSETS ?? resolvePath(process.cwd(), "../../builder-assets");
const IGNORE_DIRS = new Set([
  ".git",
  ".venv",
  "venv",
  "node_modules",
  "__pycache__",
  "dist",
  ".pytest_cache",
]);
// 新建 Agent 基于 agent-template-min；写作目录只从这里补 scripts/tests（存在才复制）
const TEMPLATE_DIR =
  process.env.BUILDER_TEMPLATE ?? resolvePath(process.cwd(), "../../agent-template-min");
// 这些是 Builder 的只读资产，不写回 Agent 工作区；工作区自己的 AGENTS.md 归 Agent
const ASSET_NAMES = new Set(["skills", "scripts", "tests", "opencode.json", ".attachments"]);
function terminateChild(child: ChildProcess): void {
  if (child.exitCode !== null) return;
  const signalGroup = (signal: NodeJS.Signals): void => {
    try {
      if (process.platform !== "win32" && child.pid) {
        process.kill(-child.pid, signal);
      } else {
        child.kill(signal);
      }
    } catch {
      try {
        child.kill(signal);
      } catch {
        /* already gone */
      }
    }
  };
  signalGroup("SIGTERM");
  const timer = setTimeout(() => {
    if (child.exitCode === null) signalGroup("SIGKILL");
  }, 4000);
  timer.unref?.();
  child.once("close", () => clearTimeout(timer));
}

function extractSelftestInput(command: string): string {
  const match = command.match(/--input(?:=|\s+)(?:"([^"]*)"|'([^']*)'|(\S+))/);
  return (match?.[1] ?? match?.[2] ?? match?.[3] ?? "").trim();
}

const ALLOWED_ORIGINS = (process.env.CORS_ORIGINS ?? "http://localhost:7100")
  .split(",")
  .map((s) => s.trim())
  .filter(Boolean);

type Json = Record<string, unknown>;

function cors(req: IncomingMessage, res: ServerResponse): void {
  const origin = req.headers.origin;
  if (origin && ALLOWED_ORIGINS.includes(origin)) {
    res.setHeader("access-control-allow-origin", origin);
    res.setHeader("vary", "origin");
  }
  res.setHeader("access-control-allow-headers", "content-type, x-api-key");
  res.setHeader("access-control-allow-methods", "GET, POST, OPTIONS");
}

async function readJson(req: IncomingMessage): Promise<Json | null> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req) {
    const buf = chunk as Buffer;
    size += buf.length;
    if (size > 2 * 1024 * 1024) return null;
    chunks.push(buf);
  }
  if (size === 0) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8")) as Json;
  } catch {
    return null;
  }
}

function sendJson(res: ServerResponse, status: number, body: Json): void {
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "content-length": Buffer.byteLength(payload),
  });
  res.end(payload);
}

async function assertWorkspace(path: string): Promise<string> {
  if (!path || !path.startsWith("/")) throw new Error("workspace must be absolute");
  const real = await realpath(path);
  if (ALLOWED_ROOT) {
    const root = await realpath(ALLOWED_ROOT);
    if (real !== root && !real.startsWith(root + sep)) {
      throw new Error(`workspace outside BUILDER_ALLOWED_ROOT: ${real}`);
    }
  }
  return real;
}

function sse(res: ServerResponse, event: string, data: Json): void {
  res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
}

function truncate(value: unknown): unknown {
  if (typeof value !== "string") return value;
  return value.length > MAX_TOOL_OUTPUT ? `${value.slice(0, MAX_TOOL_OUTPUT)}\n…[truncated]` : value;
}

function taskSignature(item: Json): string {
  return [
    String(item.title ?? ""),
    String(item.status ?? ""),
    String(item.detail ?? ""),
    String(item.archived_at ?? ""),
  ].join("|");
}

function allTasks(data: Json): Json[] {
  const active = Array.isArray(data.items) ? (data.items as Json[]) : [];
  const archived = Array.isArray(data.archived) ? (data.archived as Json[]) : [];
  return [...active, ...archived];
}


async function walk(root: string, current = ""): Promise<string[]> {
  const entries = await readdir(join(root, current), { withFileTypes: true });
  const files: string[] = [];
  for (const entry of entries) {
    const rel = current ? join(current, entry.name) : entry.name;
    if (entry.isDirectory()) {
      if (IGNORE_DIRS.has(entry.name)) continue;
      files.push(...(await walk(root, rel)));
    } else if (entry.isFile()) {
      files.push(rel);
    }
  }
  return files;
}

/** 把 Agent 工作区复制到稳定的「写作目录」，并注入 Builder 资产。 */
async function prepareAuthoring(workspace: string): Promise<string> {
  const dir = join(tmpdir(), "agent-builder-author", basename(workspace));
  await rm(dir, { recursive: true, force: true });
  await cp(workspace, dir, {
    recursive: true,
    filter: (source) => {
      if (source === workspace) return true;
      const parts = relative(workspace, source).split(sep);
      return !parts.some((part) => IGNORE_DIRS.has(part));
    },
  });
  // Builder 内部规则通过 opencode.json 的 instructions 加载，不覆盖工作区 AGENTS.md
  await writeFile(
    join(dir, "opencode.json"),
    JSON.stringify({ instructions: [join(ASSETS_DIR, "AGENTS.md")] }, null, 2),
    "utf8",
  );
  await cp(join(ASSETS_DIR, "skills"), join(dir, "skills"), { recursive: true });
  for (const name of ["scripts", "tests"]) {
    try {
      await cp(join(TEMPLATE_DIR, name), join(dir, name), { recursive: true });
    } catch {
      /* template 没有该目录时忽略 */
    }
  }
  // 平台工具脚本：自测 + 需求卡写入（不写回工作区）
  try {
    await mkdir(join(dir, "scripts"), { recursive: true });
    const toolsDir = join(ASSETS_DIR, "tools");
    for (const name of await readdir(toolsDir)) {
      if (!name.endsWith(".mjs")) continue;
      await cp(join(toolsDir, name), join(dir, "scripts", name));
    }
  } catch {
    /* 旧版 assets 没有 tools 目录时忽略 */
  }
  return dir;
}

/** 把写作目录里改过的代码同步回真实工作区；Builder 资产不落盘。 */
async function syncBack(from: string, to: string): Promise<void> {
  const files = await walk(from);
  const keep = new Set<string>();
  for (const file of files) {
    const parts = file.split(sep);
    if (ASSET_NAMES.has(parts[0])) continue;
    keep.add(file);
    const target = join(to, file);
    await mkdir(dirname(target), { recursive: true });
    await cp(join(from, file), target);
  }
  for (const file of await walk(to)) {
    const parts = file.split(sep);
    if (ASSET_NAMES.has(parts[0])) {
      await rm(join(to, file), { force: true });
      continue;
    }
    if (!keep.has(file)) {
      await rm(join(to, file), { force: true });
    }
  }
}

type TreeState = Map<string, string>;

/** 记录非 Builder 资产文件的大小与 mtime，用来判断本轮是否真的改了代码。 */
async function snapshotTree(root: string): Promise<TreeState> {
  const state: TreeState = new Map();
  for (const file of await walk(root)) {
    if (ASSET_NAMES.has(file.split(sep)[0])) continue;
    const info = await stat(join(root, file));
    state.set(file, `${info.size}:${info.mtimeMs}`);
  }
  return state;
}

function treeChanged(before: TreeState, after: TreeState): boolean {
  if (before.size !== after.size) return true;
  for (const [file, signature] of before) {
    if (after.get(file) !== signature) return true;
  }
  return false;
}

async function handleChat(req: IncomingMessage, res: ServerResponse): Promise<void> {
  const body = await readJson(req);
  if (body === null) {
    sendJson(res, 400, { error: { code: "VALIDATION_ERROR", message: "invalid JSON" } });
    return;
  }
  const message = typeof body.message === "string" ? body.message.trim() : "";
  const workspaceInput = typeof body.workspace === "string" ? body.workspace : "";
  if (!message || !workspaceInput) {
    sendJson(res, 400, {
      error: { code: "VALIDATION_ERROR", message: "workspace and message are required" },
    });
    return;
  }

  let workspace: string;
  try {
    workspace = await assertWorkspace(workspaceInput);
  } catch (err) {
    sendJson(res, 400, {
      error: { code: "VALIDATION_ERROR", message: err instanceof Error ? err.message : String(err) },
    });
    return;
  }

  const model = (typeof body.model === "string" && body.model) || DEFAULT_MODEL;
  const agent = (typeof body.agent === "string" && body.agent) || DEFAULT_AGENT;
  const sessionId = typeof body.session_id === "string" ? body.session_id : "";
  const requestId = typeof body.request_id === "string" ? body.request_id : "";

  let authoring: string;
  try {
    authoring = await prepareAuthoring(workspace);
  } catch (err) {
    sendJson(res, 500, {
      error: {
        code: "BUILDER_UNAVAILABLE",
        message: `cannot prepare authoring workspace: ${
          err instanceof Error ? err.message : String(err)
        }`,
      },
    });
    return;
  }
  const args = ["run", "--format", "json", "--auto"];
  if (model) args.push("-m", model);
  if (agent) args.push("--agent", agent);
  if (sessionId) args.push("--session", sessionId);

  res.writeHead(200, {
    "content-type": "text/event-stream; charset=utf-8",
    "cache-control": "no-cache",
    connection: "keep-alive",
    "x-accel-buffering": "no",
  });
  res.write(": connected\n\n");

  let child: ChildProcess | null = null;
  let finished = false;
  let externalSession = sessionId;
  let cost = 0;
  let tokens = 0;
  let exitCode: number | null = null;
  let stderr = "";
  const started = Date.now();
  const agentId = basename(workspace);
  const controlPlaneUrl =
    process.env.CONTROL_PLANE_URL ??
    (process.env.API_BASE_URL
      ? `${process.env.API_BASE_URL.replace(/\/+$/, "")}/api`
      : "http://localhost:7101/api");

  const controlPlaneHeaders: Record<string, string> = { accept: "application/json" };
  if (process.env.CONTROL_PLANE_TOKEN) {
    controlPlaneHeaders["x-api-key"] = process.env.CONTROL_PLANE_TOKEN;
  }

  // 需求摘要只作上下文参考，不再有确认门禁。
  let requirementCard: Json | null = null;
  try {
    const response = await fetch(`${controlPlaneUrl}/agents/${agentId}/requirement`, {
      headers: controlPlaneHeaders,
    });
    if (response.ok) {
      requirementCard = (await response.json()) as Json;
    }
  } catch {
    requirementCard = null;
  }

  // 需求摘要存在 DB 里、工作区没有对应文件：由平台注入到消息前缀，Builder 无需自己读
  const cardText = JSON.stringify({
    goal: requirementCard?.goal ?? "",
    constraints: requirementCard?.constraints ?? [],
    assumptions: requirementCard?.assumptions ?? [],
    acceptance: requirementCard?.acceptance ?? [],
    open_questions: requirementCard?.open_questions ?? [],
  });

  // 任务板同样存在 DB；只注入活跃任务（归档不注入），避免每轮重新 list
  let taskText = "[]";
  let archivedTaskCount = 0;
  let initialTaskState = new Map<string, string>();
  try {
    const response = await fetch(`${controlPlaneUrl}/agents/${agentId}/tasks`, {
      headers: controlPlaneHeaders,
    });
    if (response.ok) {
      const data = (await response.json()) as Json;
      const items = Array.isArray(data.items) ? (data.items as Json[]) : [];
      const archived = Array.isArray(data.archived) ? (data.archived as Json[]) : [];
      initialTaskState = new Map(
        allTasks(data).map((item) => [String(item.id), taskSignature(item)]),
      );
      taskText = JSON.stringify(items);
      archivedTaskCount = archived.length;
    }
  } catch {
    taskText = "[]";
  }

  const taskHint = [
    `[平台任务板] 当前活跃任务（id/title/status/detail；另有 ${archivedTaskCount} 条已归档，不注入）：`,
    taskText,
    "硬规则：任何修改代码/design.json/工作区 AGENTS.md 之前，必须在本轮通过 scripts/platform_tasks.mjs 把要做的事写进任务表：add 一条 todo 并 update 为 doing，或把已有任务 update 为 doing；没有本轮新建/更新的 doing 任务不得修改代码，禁止依赖上一轮遗留的 doing 当作本轮任务。",
    "本轮修改完成后必须把对应任务标 done 并写 --detail 结果；停止/失败未完成改回 todo 或 blocked（blocked 必须在 detail 写清卡点）；任务表必须在本轮发生实际新增或更新。",
    "待做(todo)上限 10 条，满了不能再加：先完成、remove 或 archive 旧任务，或 update --status blocked 归档为阻塞。",
    "已完成只保留最近 5 条活跃，更早的平台自动归档；不要按聊天轮次/提问建任务，只记录可交付的工作项。",
  ].join("\n");

  args.push(
    [
      "[平台上下文] 需求摘要（仅作背景参考，不需要用户点任何确认按钮）：",
      cardText,
      taskHint,
      "需求摘要只代表目前聊清楚的业务方向，不代表本轮可以自动修改代码。",
      "每次修改代码前在聊天里确认具体修改点：",
      "1) 只有用户本条消息明确说明要修改什么（对象、期望行为清晰），或明确确认了你上一轮提出的具体修改点，才允许修改代码/design.json/工作区 AGENTS.md；",
      "2) 如果用户是在提问、让解释/分析/评审、反馈现象，或说「优化一下 / 完善一下 / 继续 / 你看着办」等模糊指令，本轮只回答或列出 1-3 条具体修改点请用户确认，禁止修改任何文件；",
      "3) 禁止顺手修复用户没要求的问题；不确定时先问，不要动手；",
      "4) 若用户最新消息与需求摘要冲突，以用户最新消息为准，但改代码前仍按上述规则确认。",
      "要做的事直接写在聊天回复里；不要要求用户去点任何确认按钮。用户回复确认后，下一轮直接实施。",
      "每轮修改完代码/design.json/工作区 AGENTS.md 后，在回复最后按「本轮总结」格式做总结。",
      "",
      message,
    ].join("\n"),
  );

  const initialTree = await snapshotTree(authoring);

  const finish = (reason: string): void => {
    if (finished) return;
    finished = true;
    sse(res, "done", {
      session_id: externalSession,
      exit_code: exitCode,
      reason,
      cost,
      tokens,
      duration_ms: Date.now() - started,
      stderr: reason === "error" ? truncate(stderr.slice(-2000)) : undefined,
    });
    res.end();
  };

  const timer = setTimeout(() => {
    if (child) terminateChild(child);
  }, MAX_RUNTIME_MS);

  req.on("close", () => {
    if (!finished) {
      if (child) terminateChild(child);
      finished = true;
      clearTimeout(timer);
    }
  });

  try {
    child = spawn(OPENCODE_BIN, args, {
      cwd: authoring,
      env: {
        ...process.env,
        AGENT_ID: agentId,
        CONTROL_PLANE_URL: controlPlaneUrl,
        CONTROL_PLANE_TOKEN: process.env.CONTROL_PLANE_TOKEN ?? "",
        WORKSPACE_PATH: workspace,
      },
      stdio: ["ignore", "pipe", "pipe"],
      detached: process.platform !== "win32",
    });
    if (requestId) active.set(requestId, child);
  } catch (err) {
    clearTimeout(timer);
    sse(res, "error", {
      code: "BUILDER_UNAVAILABLE",
      message: err instanceof Error ? err.message : String(err),
    });
    finish("error");
    return;
  }

  let buffer = "";
  child.stdout?.on("data", (chunk: Buffer) => {
    buffer += chunk.toString("utf8");
    let index = buffer.indexOf("\n");
    while (index >= 0) {
      const line = buffer.slice(0, index).trim();
      buffer = buffer.slice(index + 1);
      index = buffer.indexOf("\n");
      if (!line) continue;
      let event: Json;
      try {
        event = JSON.parse(line) as Json;
      } catch {
        continue;
      }
      if (typeof event.sessionID === "string" && event.sessionID) {
        externalSession = event.sessionID;
      }
      const type = event.type;
      const part = (event.part ?? {}) as Json;
      if (type === "text" && typeof part.text === "string") {
        sse(res, "text", { delta: part.text });
      } else if (type === "tool_use") {
        const state = (part.state ?? {}) as Json;
        sse(res, "tool", {
          name: part.tool,
          status: state.status,
          input: truncate(state.input),
          output: truncate(state.output),
          title: state.title,
        });
        // Builder 跑平台自测脚本时，把实时结果同步给前端（仅记录，不自动弹调试抽屉）
        const command =
          state.input && typeof (state.input as Json).command === "string"
            ? String((state.input as Json).command)
            : "";
        if (/(?:^|&&|;|\|\|)\s*node\s+[^\n]*platform_selftest\.mjs/.test(command)) {
          sse(res, "self_test", {
            status: state.status,
            input: extractSelftestInput(command),
            output: truncate(state.output),
          });
        }
        // Builder 调用 tasks 脚本更新任务表时，通知前端立即刷新任务面板
        if (/(?:^|&&|;|\|\|)\s*node\s+[^\n]*platform_tasks\.mjs/.test(command)) {
          sse(res, "tasks_updated", { status: state.status, at: Date.now() });
        }
      } else if (type === "step_finish") {
        const stepCost = typeof event.part === "object" ? Number((part.cost as number) ?? 0) : 0;
        const stepTokens = Number(((part.tokens as Json)?.output as number) ?? 0);
        if (Number.isFinite(stepCost)) cost += stepCost;
        if (Number.isFinite(stepTokens)) tokens += stepTokens;
        sse(res, "usage", { cost, tokens });
      } else if (type === "error") {
        sse(res, "error", {
          code: "BUILDER_ERROR",
          message: String(part.text ?? part.error ?? "opencode error"),
        });
      }
    }
  });

  child.stderr?.on("data", (chunk: Buffer) => {
    stderr += chunk.toString("utf8");
  });

  child.on("error", (err) => {
    clearTimeout(timer);
    sse(res, "error", { code: "BUILDER_UNAVAILABLE", message: err.message });
    finish("error");
  });

  child.on("close", async (code) => {
    clearTimeout(timer);
    if (requestId && active.get(requestId) === child) active.delete(requestId);
    const finalTree = await snapshotTree(authoring);
    const codeChanged = treeChanged(initialTree, finalTree);
    if (codeChanged) {
      try {
        await syncBack(authoring, workspace);
      } catch (err) {
        stderr += `\nsync back failed: ${err instanceof Error ? err.message : String(err)}`;
      }
      // 改代码前必须先进入任务表：只认本轮实际新增/更新的任务，旧 doing 不能算通过
      try {
        const taskResponse = await fetch(`${controlPlaneUrl}/agents/${agentId}/tasks`, {
          headers: controlPlaneHeaders,
        });
        if (taskResponse.ok) {
          const taskData = (await taskResponse.json()) as Json;
          const afterItems = Array.isArray(taskData.items)
            ? (taskData.items as Json[])
            : [];
          const touchedNow = afterItems.filter(
            (item) =>
              initialTaskState.get(String(item.id)) !== taskSignature(item),
          );
          const progressedNow = touchedNow.some((item) =>
            ["doing", "done", "blocked"].includes(String(item.status)),
          );
          if (touchedNow.length === 0) {
            sse(res, "text", {
              delta:
                "\n\n> 平台提醒：本轮修改了代码，但任务表没有发生任何新增或更新（旧的 doing 也不算本轮更新）。必须在本轮通过 `node scripts/platform_tasks.mjs add/update` 登记任务并标为 doing，完成后标 done 并写 --detail。",
            });
          } else if (!progressedNow) {
            sse(res, "text", {
              delta:
                "\n\n> 平台提醒：本轮任务表只新增/修改了 todo，没有本轮进行的 doing / done / blocked 任务状态。请在本轮通过 `node scripts/platform_tasks.mjs update <id> --status doing/done/blocked` 更新任务进度。",
            });
          }
        }
      } catch {
        /* 任务检查失败不阻断本轮 */
      }
    }
    exitCode = code;
    if (buffer.trim()) {
      try {
        const event = JSON.parse(buffer.trim()) as Json;
        if (typeof event.sessionID === "string" && event.sessionID) externalSession = event.sessionID;
      } catch {
        /* ignore partial line */
      }
    }
    finish(code === 0 ? "complete" : "error");
  });
}

const server = createServer(async (req, res) => {
  cors(req, res);
  if (req.method === "OPTIONS") {
    res.writeHead(204);
    res.end();
    return;
  }
  const url = new URL(req.url ?? "/", `http://${req.headers.host ?? "localhost"}`);

  if (req.method === "GET" && url.pathname === "/health") {
    sendJson(res, 200, {
      status: "ok",
      service: "builder-sidecar",
      version: VERSION,
      opencode: OPENCODE_BIN,
      allowed_root: ALLOWED_ROOT || null,
    });
    return;
  }

  if (req.method === "POST" && url.pathname === "/chat/stream") {
    await handleChat(req, res);
    return;
  }

  if (req.method === "POST" && url.pathname === "/cancel") {
    const body = await readJson(req);
    const requestId = body && typeof body.request_id === "string" ? body.request_id : "";
    const child = requestId ? active.get(requestId) : undefined;
    if (child) {
      terminateChild(child);
      active.delete(requestId);
      sendJson(res, 200, { cancelled: true });
    } else {
      sendJson(res, 200, { cancelled: false });
    }
    return;
  }

  sendJson(res, 404, { error: { code: "NOT_FOUND", message: `no route ${req.method} ${url.pathname}` } });
});

server.listen(PORT, HOST, () => {
  console.log(
    `builder-sidecar listening on http://${HOST}:${PORT} (opencode=${OPENCODE_BIN}, allowed_root=${
      ALLOWED_ROOT || "any"
    })`,
  );
  void resolvePath;
});

function shutdown(signal: string): void {
  console.log(`builder-sidecar received ${signal}`);
  server.close(() => process.exit(0));
}

process.on("SIGINT", () => shutdown("SIGINT"));
process.on("SIGTERM", () => shutdown("SIGTERM"));

#!/usr/bin/env node
/**
 * 维护 Builder 页「需求/设计」里的任务表（要做 / 在做 / 做完）。
 * 面板只读；Builder 用本脚本自动维护。
 *
 * 规则：
 * - 活跃「待做(todo)」最多 10 条；满了先完成/remove/archive，或 update 为 blocked；
 * - 活跃「已完成(done)」保留最近 5 条，更早的自动归档；
 * - 改代码前必须先把任务建好并标 doing。
 *
 * 用法（由 Builder sidecar 注入到 scripts/，不写回 Agent 工作区）：
 *   node scripts/platform_tasks.mjs list
 *   node scripts/platform_tasks.mjs set <<'JSON'
 *   {"tasks":[{"id":"可选","title":"...","status":"todo","detail":"..."}]}
 *   JSON
 *   node scripts/platform_tasks.mjs add "标题" --detail "说明" [--status todo|doing|done|blocked]
 *   node scripts/platform_tasks.mjs update <id> [--title "新标题"] [--status done] [--detail "结果"]
 *   node scripts/platform_tasks.mjs done <id> [--detail "结果"]
 *   node scripts/platform_tasks.mjs archive <id>
 *   node scripts/platform_tasks.mjs remove <id>
 *
 * 环境变量（sidecar 注入）：
 *   AGENT_ID            当前 Agent id
 *   CONTROL_PLANE_URL   Control Plane API 根地址
 *   CONTROL_PLANE_TOKEN 可选，X-API-Key
 */

import process from "node:process";

const BASE = (process.env.CONTROL_PLANE_URL ?? "http://localhost:7101/api").replace(/\/+$/, "");
const AGENT_ID = process.env.AGENT_ID ?? "";
const TOKEN = process.env.CONTROL_PLANE_TOKEN ?? "";
const STATUSES = new Set(["todo", "doing", "done", "blocked"]);
const MAX_ACTIVE_TODO = 10;

function fail(message, details) {
  console.error(JSON.stringify({ ok: false, error: message, details }));
  process.exit(1);
}

function headers() {
  const value = { "content-type": "application/json", accept: "application/json" };
  if (TOKEN) value["x-api-key"] = TOKEN;
  return value;
}

async function call(method, path, body) {
  const response = await fetch(`${BASE}/agents/${AGENT_ID}${path}`, {
    method,
    headers: headers(),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  if (!response.ok) {
    let message = `任务表请求失败: HTTP ${response.status}`;
    try {
      const data = JSON.parse(text);
      if (data?.error?.message) message = String(data.error.message);
    } catch {
      /* keep default */
    }
    fail(message, text.slice(0, 800));
  }
  return text ? JSON.parse(text) : null;
}

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString("utf8").trim();
}

function flag(args, name) {
  const index = args.indexOf(name);
  if (index < 0) return undefined;
  const value = args[index + 1];
  if (value === undefined) fail(`缺少 ${name} 的值`);
  args.splice(index, 2);
  return value;
}

function toInput(item) {
  return {
    id: item.id,
    title: item.title,
    status: item.status ?? "todo",
    detail: item.detail ?? "",
    source: item.source === "user" ? "user" : "builder",
    archived: Boolean(item.archived || item.archived_at),
  };
}

function normalizeTask(raw, index) {
  if (!raw || typeof raw !== "object") fail(`tasks[${index}] 不是对象`);
  const title = typeof raw.title === "string" ? raw.title.trim() : "";
  if (!title) fail(`tasks[${index}].title 不能为空`);
  const status = raw.status === undefined ? "todo" : String(raw.status);
  if (!STATUSES.has(status)) fail(`tasks[${index}].status 必须是 todo/doing/done/blocked`);
  return {
    id: typeof raw.id === "string" && raw.id.trim() ? raw.id.trim() : undefined,
    title,
    status,
    detail: typeof raw.detail === "string" ? raw.detail : "",
    source: raw.source === "user" ? "user" : "builder",
    archived: Boolean(raw.archived || raw.archived_at),
  };
}

async function loadBoard() {
  const data = await call("GET", "/tasks");
  const active = Array.isArray(data.items) ? data.items : [];
  const archived = Array.isArray(data.archived) ? data.archived : [];
  return { active, archived, all: [...active, ...archived] };
}

async function saveTasks(tasks) {
  return call("PUT", "/tasks", { tasks: tasks.map(toInput) });
}

function summarize(data) {
  const active = data.items ?? [];
  const archived = data.archived ?? [];
  const count = (status) => active.filter((item) => item.status === status).length;
  return {
    ok: true,
    active: active.length,
    todo: count("todo"),
    doing: count("doing"),
    blocked: count("blocked"),
    done: count("done"),
    archived: archived.length,
  };
}

function assertTodoCapacity(items) {
  const todo = items.filter(
    (item) => !item.archived && !item.archived_at && item.status === "todo",
  ).length;
  if (todo >= MAX_ACTIVE_TODO) {
    fail(
      `待做任务已达上限 ${MAX_ACTIVE_TODO} 条：请先完成、remove 或 archive 旧任务，或把暂不做的 update 为 blocked（带 --detail 说明卡点）`,
    );
  }
}

if (!AGENT_ID) fail("缺少 AGENT_ID");
const argv = process.argv.slice(2);
const command = argv.shift() ?? "list";

if (command === "list") {
  const board = await loadBoard();
  console.log(
    JSON.stringify({
      ok: true,
      items: board.active,
      archived: board.archived,
      limits: { todo: MAX_ACTIVE_TODO },
    }),
  );
  process.exit(0);
}

if (command === "set") {
  const raw = await readStdin();
  if (!raw) fail("stdin 需要一段 JSON（{\"tasks\":[...]} 或 [...]）");
  let payload;
  try {
    payload = JSON.parse(raw);
  } catch (error) {
    fail("stdin 不是合法 JSON", String(error));
  }
  const list = Array.isArray(payload) ? payload : payload.tasks;
  if (!Array.isArray(list)) fail("JSON 需要是数组或 {\"tasks\": [...]}");
  const tasks = list.map(normalizeTask);
  const data = await saveTasks(tasks);
  console.log(JSON.stringify(summarize(data)));
  process.exit(0);
}

if (command === "add") {
  const status = flag(argv, "--status") ?? "todo";
  const detail = flag(argv, "--detail") ?? "";
  const title = argv.join(" ").trim();
  if (!title) fail('用法: node scripts/platform_tasks.mjs add "标题" [--detail "说明"]');
  if (!STATUSES.has(status)) fail("--status 必须是 todo/doing/done/blocked");
  const board = await loadBoard();
  if (status === "todo") assertTodoCapacity(board.all);
  const beforeIds = new Set(board.all.map((item) => String(item.id)));
  const next = [
    ...board.all,
    { title, status, detail, source: "builder", archived: false },
  ];
  const data = await saveTasks(next);
  const allAfter = [...(data.items ?? []), ...(data.archived ?? [])];
  const saved =
    allAfter.find((item) => !beforeIds.has(String(item.id))) ??
    allAfter.find((item) => item.title === title && item.status === status);
  console.log(JSON.stringify({ ...summarize(data), task: saved ?? null }));
  process.exit(0);
}

if (command === "update" || command === "done") {
  const id = argv.shift();
  if (!id) fail(`用法: node scripts/platform_tasks.mjs ${command} <id> [--status ...] [--detail ...]`);
  const status = command === "done" ? "done" : flag(argv, "--status");
  const title = flag(argv, "--title");
  const detail = flag(argv, "--detail");
  if (!status && title === undefined && detail === undefined) {
    fail("至少要指定 --status/--title/--detail 之一");
  }
  if (status && !STATUSES.has(status)) {
    fail("--status 必须是 todo/doing/done/blocked");
  }
  const board = await loadBoard();
  const index = board.all.findIndex((item) => String(item.id) === id);
  if (index < 0) fail(`任务不存在: ${id}（先用 list 查看 id）`);
  const next = [...board.all];
  const current = next[index];
  next[index] = {
    ...current,
    ...(title !== undefined ? { title: title.trim() } : {}),
    ...(status ? { status } : {}),
    ...(detail !== undefined ? { detail } : {}),
  };
  if (status === "todo" && current.status !== "todo") {
    assertTodoCapacity(next);
  }
  const data = await saveTasks(next);
  const saved = (data.items ?? []).find((item) => String(item.id) === id);
  console.log(JSON.stringify({ ...summarize(data), task: saved ?? null }));
  process.exit(0);
}

if (command === "archive") {
  const id = argv.shift();
  if (!id) fail("用法: node scripts/platform_tasks.mjs archive <id>");
  const board = await loadBoard();
  const index = board.all.findIndex((item) => String(item.id) === id);
  if (index < 0) fail(`任务不存在: ${id}（先用 list 查看 id）`);
  const next = [...board.all];
  next[index] = { ...next[index], archived: true };
  const data = await saveTasks(next);
  console.log(JSON.stringify({ ...summarize(data), archived: id }));
  process.exit(0);
}

if (command === "remove" || command === "delete") {
  const id = argv.shift();
  if (!id) fail("用法: node scripts/platform_tasks.mjs remove <id>");
  const board = await loadBoard();
  const next = board.all.filter((item) => String(item.id) !== id);
  if (next.length === board.all.length) fail(`任务不存在: ${id}（先用 list 查看 id）`);
  const data = await saveTasks(next);
  console.log(JSON.stringify({ ...summarize(data), removed: id }));
  process.exit(0);
}

fail(`未知命令: ${command}`);

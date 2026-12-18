#!/usr/bin/env node
/**
 * 维护 Builder 页「需求/设计」里的任务表（要做 / 在做 / 做完）。
 * 面板只读；Builder 用本脚本自动维护。
 *
 * 用法（由 Builder sidecar 注入到 scripts/，不写回 Agent 工作区）：
 *   node scripts/platform_tasks.mjs list
 *   node scripts/platform_tasks.mjs set <<'JSON'
 *   {"tasks":[{"id":"可选","title":"...","status":"todo","detail":"..."}]}
 *   JSON
 *   node scripts/platform_tasks.mjs add "标题" --detail "说明" [--status todo|doing|done|blocked]
 *   node scripts/platform_tasks.mjs update <id> [--title "新标题"] [--status done] [--detail "结果"]
 *   node scripts/platform_tasks.mjs done <id> [--detail "结果"]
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
    fail(`任务表请求失败: HTTP ${response.status}`, text.slice(0, 800));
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
  };
}

async function loadTasks() {
  const data = await call("GET", "/tasks");
  return data.items ?? [];
}

async function saveTasks(tasks) {
  return call("PUT", "/tasks", { tasks: tasks.map(toInput) });
}

function summarize(items) {
  const list = items ?? [];
  return {
    ok: true,
    count: list.length,
    todo: list.filter((item) => item.status === "todo").length,
    doing: list.filter((item) => item.status === "doing").length,
    done: list.filter((item) => item.status === "done").length,
  };
}

if (!AGENT_ID) fail("缺少 AGENT_ID");
const argv = process.argv.slice(2);
const command = argv.shift() ?? "list";

if (command === "list") {
  const items = await loadTasks();
  console.log(JSON.stringify({ ok: true, items }));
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
  console.log(JSON.stringify(summarize(data.items)));
  process.exit(0);
}

if (command === "add") {
  const status = flag(argv, "--status") ?? "todo";
  const detail = flag(argv, "--detail") ?? "";
  const title = argv.join(" ").trim();
  if (!title) fail('用法: node scripts/platform_tasks.mjs add "标题" [--detail "说明"]');
  if (!STATUSES.has(status)) fail("--status 必须是 todo/doing/done/blocked");
  const items = await loadTasks();
  const next = [...items, { title, status, detail, source: "builder" }];
  const data = await saveTasks(next);
  const saved = data.items[data.items.length - 1] ?? null;
  console.log(JSON.stringify({ ...summarize(data.items), task: saved }));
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
  const items = await loadTasks();
  const index = items.findIndex((item) => String(item.id) === id);
  if (index < 0) fail(`任务不存在: ${id}（先用 list 查看 id）`);
  const updated = {
    ...items[index],
    ...(title !== undefined ? { title: title.trim() } : {}),
    ...(status ? { status } : {}),
    ...(detail !== undefined ? { detail } : {}),
  };
  const next = [...items];
  next[index] = updated;
  const data = await saveTasks(next);
  const saved = data.items.find((item) => String(item.id) === id) ?? updated;
  console.log(JSON.stringify({ ...summarize(data.items), task: saved }));
  process.exit(0);
}

if (command === "remove" || command === "delete") {
  const id = argv.shift();
  if (!id) fail("用法: node scripts/platform_tasks.mjs remove <id>");
  const items = await loadTasks();
  const next = items.filter((item) => String(item.id) !== id);
  if (next.length === items.length) fail(`任务不存在: ${id}（先用 list 查看 id）`);
  const data = await saveTasks(next);
  console.log(JSON.stringify({ ...summarize(data.items), removed: id }));
  process.exit(0);
}

fail(`未知命令: ${command}`);

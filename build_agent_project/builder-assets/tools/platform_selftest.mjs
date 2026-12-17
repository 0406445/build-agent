#!/usr/bin/env node
/**
 * 平台自测：Build 草稿 -> 起 draft 运行时 -> 跑一条消息 -> 打印 SSE 结果。
 *
 * 这个脚本由 Builder sidecar 注入到 `scripts/`，只用于 Builder 自测，
 * 不会同步回 Agent 工作区。
 *
 * 用法：
 *   node scripts/platform_selftest.mjs --input "我要报销 800 元"
 *   node scripts/platform_selftest.mjs --input "..." --no-build
 *   node scripts/platform_selftest.mjs --input "..." --version <version-id>
 *   node scripts/platform_selftest.mjs --resume true --thread <thread-id>
 *
 * 环境变量（sidecar 注入）：
 *   AGENT_ID           当前工作区对应的 Agent id
 *   CONTROL_PLANE_URL  Control Plane API 根地址，如 http://localhost:7101/api
 *   CONTROL_PLANE_TOKEN 可选，X-API-Key
 *
 * 退出码：0 成功 / 2 等待人工审批 / 1 失败
 */

import { cp, mkdir, readdir, rm } from "node:fs/promises";
import { dirname, join, relative } from "node:path";
import process from "node:process";

const BASE = (process.env.CONTROL_PLANE_URL ?? "http://localhost:7101/api").replace(/\/+$/, "");
const AGENT_ID = process.env.AGENT_ID ?? "";
const TOKEN = process.env.CONTROL_PLANE_TOKEN ?? "";

function parseArgs(argv) {
  const options = {
    input: "",
    thread: "",
    version: "",
    resume: undefined,
    build: true,
    sync: true,
    timeout: 300,
  };
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    const next = () => {
      index += 1;
      return argv[index] ?? "";
    };
    if (arg === "--input") options.input = next();
    else if (arg.startsWith("--input=")) options.input = arg.slice(8);
    else if (arg === "--thread") options.thread = next();
    else if (arg.startsWith("--thread=")) options.thread = arg.slice(9);
    else if (arg === "--version") options.version = next();
    else if (arg.startsWith("--version=")) options.version = arg.slice(10);
    else if (arg === "--resume") options.resume = parseResume(next());
    else if (arg.startsWith("--resume=")) options.resume = parseResume(arg.slice(9));
    else if (arg === "--no-build") options.build = false;
    else if (arg === "--no-sync") options.sync = false;
    else if (arg === "--timeout") options.timeout = Number(next()) || options.timeout;
  }
  return options;
}

function parseResume(raw) {
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
}

function headers() {
  const result = { "content-type": "application/json", accept: "application/json" };
  if (TOKEN) result["x-api-key"] = TOKEN;
  return result;
}

async function request(path, init = {}) {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { ...headers(), ...(init.headers ?? {}) },
  });
  const text = await response.text();
  let body = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = { raw: text };
  }
  return { status: response.status, body, text };
}

function fail(message) {
  console.error(`self-test failed: ${message}`);
  process.exit(1);
}

const SKIP = new Set([
  ".git",
  ".venv",
  "venv",
  "node_modules",
  "__pycache__",
  ".pytest_cache",
  "dist",
  "skills",
  "scripts",
  "tests",
  "opencode.json",
  ".data",
]);

async function walk(dir, base, out) {
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    if (SKIP.has(entry.name)) continue;
    const full = join(dir, entry.name);
    if (entry.isDirectory()) await walk(full, base, out);
    else out.push(relative(base, full));
  }
  return out;
}

/**
 * 把 Builder 当前写作目录同步到平台草稿工作区。
 *
 * opencode 一轮结束时 sidecar 才 syncBack，而自测发生在这一轮中间；
 * 不同步的话构建会拿到上一轮的旧代码。
 */
async function syncWorkspace() {
  const target = process.env.WORKSPACE_PATH;
  if (!target) {
    console.log("sync: WORKSPACE_PATH missing, skip");
    return;
  }
  const source = process.cwd();
  if (target === source) return;
  const files = await walk(source, source, []);
  for (const rel of files) {
    const to = join(target, rel);
    await mkdir(dirname(to), { recursive: true });
    await cp(join(source, rel), to);
  }
  const existing = await walk(target, target, []);
  const keep = new Set(files);
  for (const rel of existing) {
    if (!keep.has(rel)) await rm(join(target, rel), { force: true });
  }
  console.log(`sync: ${files.length} files -> ${target}`);
}

async function buildDraft() {
  console.log("build: creating draft build ...");
  const created = await request(`/agents/${AGENT_ID}/builds`, {
    method: "POST",
    body: JSON.stringify({}),
  });
  if (created.status === 409) {
    fail(
      `build rejected (${created.body?.error?.code ?? 409}): ` +
        `${created.body?.error?.message ?? created.text.slice(0, 300)}`,
    );
  }
  if (created.status >= 400) {
    fail(`build rejected: ${created.status} ${created.text.slice(0, 400)}`);
  }
  const buildId = created.body?.id;
  if (!buildId) fail("build response has no id");
  console.log(`build: id=${buildId}`);

  const deadline = Date.now() + 10 * 60 * 1000;
  while (Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    const current = await request(`/builds/${buildId}`);
    if (current.status >= 400) fail(`poll build: ${current.status} ${current.text.slice(0, 300)}`);
    const status = current.body?.status;
    if (status === "succeeded") {
      console.log(`build: succeeded version=${current.body?.agent_version_id ?? "?"}`);
      return current.body?.agent_version_id ?? "";
    }
    if (status === "failed") {
      const detail = JSON.stringify(current.body?.error ?? {}).slice(0, 1200);
      fail(`build failed: ${detail}`);
    }
    process.stdout.write(`build: ${String(status)}...\r`);
  }
  fail("build timeout");
}

async function stream(path, body) {
  const response = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { ...headers(), accept: "text/event-stream" },
    body: JSON.stringify(body),
  });
  if (!response.ok || !response.body) {
    const text = await response.text();
    fail(`stream rejected: ${response.status} ${text.slice(0, 500)}`);
  }

  const decoder = new TextDecoder();
  let buffer = "";
  let event = "message";
  let threadId = "";
  let status = "success";
  let interrupted = false;

  const emit = (name, data) => {
    if (name === "metadata") {
      threadId = data.thread_id ?? threadId;
      if (threadId) console.log(`thread: ${threadId}`);
      return;
    }
    if (name === "updates" && data && typeof data === "object") {
      for (const node of Object.keys(data)) {
        if (!node.startsWith("__")) console.log(`node: ${node}`);
      }
      return;
    }
    if (name === "messages" && data) {
      const chunk = Array.isArray(data) ? data[0] : data;
      if (chunk && typeof chunk.content === "string" && chunk.content.trim()) {
        console.log(`assistant: ${chunk.content.trim()}`);
      }
      return;
    }
    if (name === "values" && data && data.__interrupt__) {
      const list = data.__interrupt__;
      if (Array.isArray(list) && list.length > 0) {
        interrupted = true;
        const first = list[0];
        const value = first && typeof first === "object" && "value" in first ? first.value : first;
        console.log(`interrupt: ${JSON.stringify(value)}`);
      }
      return;
    }
    if (name === "error") {
      console.error(`error: ${JSON.stringify(data).slice(0, 800)}`);
      return;
    }
    if (name === "done") {
      status = data?.status ?? status;
      console.log(`done: status=${status}`);
    }
  };

  for await (const chunk of response.body) {
    buffer += decoder.decode(chunk, { stream: true }).replace(/\r\n/g, "\n");
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) {
        try {
          emit(event, JSON.parse(data));
        } catch {
          emit(event, data);
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
  }

  return { threadId, status, interrupted };
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  if (!AGENT_ID) fail("AGENT_ID is missing (sidecar should inject it)");

  if (options.sync) await syncWorkspace();

  let versionId = options.version;
  if (options.build && !versionId) {
    versionId = await buildDraft();
  }
  if (options.resume !== undefined) {
    if (!options.thread) fail("--thread is required with --resume");
    console.log(`resume: thread=${options.thread}`);
    const result = await stream(`/agents/${AGENT_ID}/debug/threads/${options.thread}/resume/stream`, {
      resume: options.resume,
      ...(versionId ? { version_id: versionId } : {}),
    });
    return result;
  }

  if (!options.input.trim()) fail("--input is required");
  console.log(`input: ${options.input}`);
  const result = await stream(`/agents/${AGENT_ID}/debug/runs/stream`, {
    input: { messages: [{ role: "user", content: options.input }] },
    ...(versionId ? { version_id: versionId } : {}),
  });
  if (result.interrupted) {
    console.log(
      `approval: waiting for human decision; rerun with --thread ${result.threadId} --resume true`,
    );
  }
  return result;
}

let outcome = { interrupted: false };
try {
  outcome = await main();
} catch (error) {
  fail(error instanceof Error ? error.message : String(error));
}
const status = outcome?.status ?? "success";
if (outcome?.interrupted) process.exit(2);
process.exit(status === "success" ? 0 : 1);

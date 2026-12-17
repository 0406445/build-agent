#!/usr/bin/env node
/**
 * 把 Builder 已经聊清楚的需求写入「需求卡」（不确认）。
 *
 * 用法（由 Builder sidecar 注入到 scripts/，不写回 Agent 工作区）：
 *   node scripts/platform_requirement.mjs <<'JSON'
 *   {"goal":"...","constraints":[],"assumptions":[],"acceptance":[],"open_questions":[]}
 *   JSON
 *
 * 环境变量（sidecar 注入）：
 *   AGENT_ID            当前 Agent id
 *   CONTROL_PLANE_URL   Control Plane API 根地址
 *   CONTROL_PLANE_TOKEN 可选，X-API-Key
 *
 * 只写需求卡，不调用 /confirm；确认必须由用户在 UI 点击。
 */

import process from "node:process";

const BASE = (process.env.CONTROL_PLANE_URL ?? "http://localhost:7101/api").replace(/\/+$/, "");
const AGENT_ID = process.env.AGENT_ID ?? "";
const TOKEN = process.env.CONTROL_PLANE_TOKEN ?? "";

function fail(message, details) {
  console.error(JSON.stringify({ ok: false, error: message, details }));
  process.exit(1);
}

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString("utf8").trim();
}

const raw = await readStdin();
if (!raw) fail("stdin 需要一段 requirement JSON");
if (!AGENT_ID) fail("缺少 AGENT_ID");

let payload;
try {
  payload = JSON.parse(raw);
} catch (error) {
  fail("stdin 不是合法 JSON", String(error));
}
if (typeof payload.goal !== "string" || !payload.goal.trim()) {
  fail("requirement.goal 不能为空");
}

const headers = { "content-type": "application/json", accept: "application/json" };
if (TOKEN) headers["x-api-key"] = TOKEN;

const response = await fetch(`${BASE}/agents/${AGENT_ID}/requirement`, {
  method: "PUT",
  headers,
  body: JSON.stringify({
    goal: payload.goal,
    constraints: Array.isArray(payload.constraints) ? payload.constraints : [],
    assumptions: Array.isArray(payload.assumptions) ? payload.assumptions : [],
    acceptance: Array.isArray(payload.acceptance) ? payload.acceptance : [],
    open_questions: Array.isArray(payload.open_questions) ? payload.open_questions : [],
  }),
});

const text = await response.text();
if (!response.ok) fail(`需求卡写入失败: HTTP ${response.status}`, text.slice(0, 800));

const data = JSON.parse(text);
console.log(
  JSON.stringify({
    ok: true,
    goal: data.goal,
    confirmed_at: data.confirmed_at ?? null,
    open_questions: (data.open_questions ?? []).filter((item) => !item.resolved).length,
  }),
);

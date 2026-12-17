#!/usr/bin/env node
/**
 * 管理当前 Agent 的运行时环境变量（env）。
 *
 * 用法（由 Builder sidecar 注入到 scripts/，不写回 Agent 工作区）：
 *   node scripts/platform_env.mjs list
 *   node scripts/platform_env.mjs set KEY VALUE [KEY2 VALUE2 ...]
 *   node scripts/platform_env.mjs set --json '{"KEY":"VALUE","KEY2":"VALUE2"}'
 *   node scripts/platform_env.mjs delete KEY
 *
 * 环境变量（sidecar 注入）：
 *   AGENT_ID            当前 Agent id
 *   CONTROL_PLANE_URL   Control Plane API 根地址
 *   CONTROL_PLANE_TOKEN 可选，X-API-Key
 *
 * 值会加密存储；list 只返回 masked，不会打印明文。
 * 修改后平台会停止旧运行时，下次运行/自测时以新 env 启动。
 */

import process from "node:process";

const BASE = (process.env.CONTROL_PLANE_URL ?? "http://localhost:7101/api").replace(/\/+$/, "");
const AGENT_ID = process.env.AGENT_ID ?? "";
const TOKEN = process.env.CONTROL_PLANE_TOKEN ?? "";

function fail(message, details) {
  console.error(JSON.stringify({ ok: false, error: message, details }));
  process.exit(1);
}

function headers() {
  const result = { "content-type": "application/json", accept: "application/json" };
  if (TOKEN) result["x-api-key"] = TOKEN;
  return result;
}

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString("utf8").trim();
}

async function api(path, init = {}) {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { ...headers(), ...(init.headers ?? {}) },
  });
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { raw: text };
    }
  }
  if (!response.ok) {
    fail(`请求失败: HTTP ${response.status} ${path}`, data ?? text.slice(0, 800));
  }
  return data;
}

if (!AGENT_ID) fail("缺少 AGENT_ID");

const [command, ...rest] = process.argv.slice(2);
const agentBase = `/agents/${AGENT_ID}/env`;

if (command === "list") {
  const data = await api(agentBase);
  console.log(JSON.stringify({ ok: true, env: data }));
} else if (command === "set") {
  let entries = [];
  if (rest[0] === "--json") {
    const raw = rest[1] ?? (await readStdin());
    if (!raw) fail("--json 需要一段 JSON，或从 stdin 传入");
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (error) {
      fail("env JSON 不合法", String(error));
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      fail("env JSON 需要是对象，例如 {\"API_KEY\":\"xxx\"}");
    }
    entries = Object.entries(parsed).map(([key, value]) => [String(key), String(value ?? "")]);
  } else {
    if (rest.length < 2 || rest.length % 2 !== 0) {
      fail("用法: node scripts/platform_env.mjs set KEY VALUE [KEY2 VALUE2 ...]");
    }
    for (let index = 0; index < rest.length; index += 2) {
      entries.push([rest[index], rest[index + 1]]);
    }
  }
  if (entries.length === 0) fail("没有要设置的 env");
  for (const [name, value] of entries) {
    if (!name || !value) fail(`env ${name || "(空)"} 的名称和值都不能为空`);
  }
  const updated = [];
  for (const [name, value] of entries) {
    updated.push(
      await api(agentBase, {
        method: "POST",
        body: JSON.stringify({ name, value }),
      }),
    );
  }
  console.log(
    JSON.stringify({
      ok: true,
      updated,
      note: "旧运行时已停止；下次运行/自测会用新环境变量启动。",
    }),
  );
} else if (command === "delete") {
  const name = rest[0];
  if (!name) fail("用法: node scripts/platform_env.mjs delete KEY");
  await api(`${agentBase}/${encodeURIComponent(name)}`, { method: "DELETE" });
  console.log(JSON.stringify({ ok: true, deleted: name }));
} else {
  fail("用法: node scripts/platform_env.mjs <list|set|delete> ...");
}

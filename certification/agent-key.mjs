#!/usr/bin/env node
// The one agent key of a certification run. The admin credential creates and revokes it; only the key reaches /mcp.
import { appendFileSync, realpathSync } from "node:fs";
import { fileURLToPath } from "node:url";

const KEY_ROUTE = "/api/v1/admin/api-keys";
const AGENT_GRANTS = ["agent", "admin:read", "admin:write", "read:*"];
const LIFETIME_MS = 2 * 60 * 60 * 1000;
const REQUEST_TIMEOUT_MS = 20_000;
const MANAGED_KEY = /^hnua_[A-Za-z0-9_-]{43}$/;

/** The credential for /mcp. The admin credential and any value that is not a managed key are refused. */
export function mcpAgentKey(env = process.env) {
  const key = env.HONUA_MCP_AGENT_KEY;
  if (!key) throw new Error("HONUA_MCP_AGENT_KEY is missing: /mcp needs the run's agent key");
  if (key === env.HONUA_MCP_API_KEY || !MANAGED_KEY.test(key)) {
    throw new Error("HONUA_MCP_AGENT_KEY is not a managed key: the admin credential must not reach /mcp");
  }
  return key;
}

async function adminPost(server, path, body) {
  const response = await fetch(new URL(path, server.baseUrl), {
    method: "POST", redirect: "error", signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    headers: { "X-API-Key": server.adminCredential, "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!response.ok) throw new Error(`POST ${path} returned HTTP ${response.status}`);
  return (await response.json()).data;
}

export async function createAgentKey(server, name, now = Date.now()) {
  const created = await adminPost(server, KEY_ROUTE, { name, kind: "agent", permissions: AGENT_GRANTS,
    expiresAt: new Date(now + LIFETIME_MS).toISOString() });
  const { id, kind } = created?.apiKey ?? {};
  if (typeof id !== "string" || kind !== "agent" || !MANAGED_KEY.test(created.key ?? "")) {
    throw new Error("the server did not create an agent key");
  }
  return { id, key: created.key };
}

export async function revokeAgentKey(server, id) {
  const revoked = await adminPost(server, `${KEY_ROUTE}/${encodeURIComponent(id)}/revoke`);
  if (revoked?.id !== id || revoked.status !== "revoked") throw new Error("the server did not revoke the agent key");
}

async function main([command]) {
  const server = { baseUrl: process.env.HONUA_BASE_URL, adminCredential: process.env.HONUA_MCP_API_KEY };
  if (command === "create") {
    const { id, key } = await createAgentKey(server, process.env.AGENT_KEY_NAME);
    console.log(`::add-mask::${key}`);
    appendFileSync(process.env.GITHUB_OUTPUT, `id=${id}\nkey=${key}\n`);
  } else if (command === "revoke") {
    await revokeAgentKey(server, process.env.AGENT_KEY_ID);
  } else {
    throw new Error("usage: agent-key.mjs create|revoke");
  }
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) await main(process.argv.slice(2));

import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { createAgentKey, mcpAgentKey, revokeAgentKey } from "../agent-key.mjs";

const ADMIN_CREDENTIAL = "test-admin-credential";
const AGENT_KEY = `hnua_${"k".repeat(43)}`;
const KEY_ID = "0d9f0c52-3c0b-4f0e-9d3a-0c6a4b1f7e21";
const WORKFLOW = readFileSync(new URL("../../.github/workflows/protocol-certification.yml", import.meta.url), "utf8");
const AGENT_KEY_LINE = "HONUA_MCP_AGENT_KEY: ${{ steps.agent-key.outputs.key }}";

async function withServer(reply, run) {
  const requests = [];
  const listener = createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    requests.push({ method: request.method, path: request.url, credential: request.headers["x-api-key"],
      body: chunks.length ? JSON.parse(Buffer.concat(chunks)) : undefined });
    const { status = 200, data } = reply;
    response.writeHead(status, { "Content-Type": "application/json" }).end(JSON.stringify({ data }));
  });
  await new Promise((resolve) => listener.listen(0, "127.0.0.1", resolve));
  try {
    return await run({ baseUrl: `http://127.0.0.1:${listener.address().port}`, adminCredential: ADMIN_CREDENTIAL }, requests);
  } finally { await new Promise((resolve) => listener.close(resolve)); }
}

test("the run creates an agent key that expires within hours", async () => {
  const now = Date.parse("2027-01-01T00:00:00Z");
  await withServer({ status: 201, data: { apiKey: { id: KEY_ID, kind: "agent" }, key: AGENT_KEY } }, async (server, requests) => {
    assert.deepEqual(await createAgentKey(server, "run-1", now), { id: KEY_ID, key: AGENT_KEY });
    assert.deepEqual(requests, [{ method: "POST", path: "/api/v1/admin/api-keys", credential: ADMIN_CREDENTIAL,
      body: { name: "run-1", kind: "agent", permissions: ["agent", "admin:read", "admin:write", "read:*"],
        expiresAt: "2027-01-01T02:00:00.000Z" } }]);
  });
});

test("a refused creation, a key of another kind and a malformed key are errors", async () => {
  for (const reply of [{ status: 403 }, { data: { apiKey: { id: KEY_ID, kind: "standard" }, key: AGENT_KEY } },
    { data: { apiKey: { id: KEY_ID, kind: "agent" }, key: "short" } }, { data: { apiKey: { kind: "agent" }, key: AGENT_KEY } }]) {
    await withServer(reply, (server) => assert.rejects(createAgentKey(server, "run-1")));
  }
});

test("revocation names the key and requires the server to report it revoked", async () => {
  await withServer({ data: { id: KEY_ID, status: "revoked" } }, async (server, requests) => {
    await revokeAgentKey(server, KEY_ID);
    assert.equal(requests[0].path, `/api/v1/admin/api-keys/${KEY_ID}/revoke`);
  });
  for (const reply of [{ status: 404 }, { data: { id: KEY_ID, status: "active" } }]) {
    await withServer(reply, (server) => assert.rejects(revokeAgentKey(server, KEY_ID)));
  }
});

test("only a managed key other than the admin credential may reach /mcp", () => {
  assert.equal(mcpAgentKey({ HONUA_MCP_AGENT_KEY: AGENT_KEY, HONUA_MCP_API_KEY: ADMIN_CREDENTIAL }), AGENT_KEY);
  assert.throws(() => mcpAgentKey({ HONUA_MCP_API_KEY: ADMIN_CREDENTIAL }), /missing/);
  assert.throws(() => mcpAgentKey({ HONUA_MCP_AGENT_KEY: ADMIN_CREDENTIAL }), /must not reach \/mcp/);
  assert.throws(() => mcpAgentKey({ HONUA_MCP_AGENT_KEY: AGENT_KEY, HONUA_MCP_API_KEY: AGENT_KEY }), /must not reach \/mcp/);
});

test("both client runners stop before the first request when the admin credential is their only key", () => {
  const directory = mkdtempSync(join(tmpdir(), "mcp-admin-credential-"));
  try {
    for (const runner of ["run-sdk.mjs", "run-inspector.mjs"]) {
      const result = spawnSync(process.execPath, [new URL(`../${runner}`, import.meta.url).pathname],
        { encoding: "utf8", env: { PATH: process.env.PATH, HONUA_MCP_AGENT_KEY: ADMIN_CREDENTIAL, CERT_RESULTS: join(directory, "results.json") } });
      assert.notEqual(result.status, 0);
      assert.match(result.stderr, /must not reach \/mcp/);
      assert.equal(result.stderr.includes(ADMIN_CREDENTIAL), false);
    }
    assert.deepEqual(readdirSync(directory), []);
  } finally { rmSync(directory, { recursive: true, force: true }); }
});

// Steps that hold the admin credential, and why none of them sends it to /mcp.
const ADMIN_STEPS = {
  "Verify observed deployment mode and durable job substrate": "reads two REST routes",
  "Seed and probe the candidate's local geocoder and pgRouting fixture": "seeds over REST",
  "Provision authored render fixture through verified release-owned bootstrap": "publishes over REST",
  "Create the run's short-lived agent key": "creates the key over REST",
  "Run canonical planning disclosure and hand-authored validation": "creates and revokes its own agent keys",
  "Run grounded intent, clarification and declared status with both distributed clients": "creates and revokes its own agent keys",
  "Run canonical style application and persisted rendered readback": "creates the styles over REST",
  "Run canonical findings and event reads with both distributed clients": "creates and revokes its own agent keys",
  "Revoke the run's agent key": "revokes the key over REST",
  "Provision the authored fixture on the owned authorization candidate": "publishes over REST",
  "Cancel an actual Running owned job through both canonical clients": "creates and revokes its own agent keys",
  "Run complete original deployment workspace two-client cohort": "creates and revokes its own agent keys",
};
const AGENT_STEPS = ["Exercise MCP through the real official SDK", "Exercise MCP through the real Inspector",
  "Run canonical ingest publish and persisted restart readback", "Run canonical style application and persisted rendered readback",
  "Run canonical plan execution replay and durable result readback", "Run genuine worker result publication and durable fresh readback"];

function credentialProblems(workflow) {
  const literal = readFileSync(new URL("../start-candidate.sh", import.meta.url), "utf8").match(/HONUA_ADMIN_PASSWORD="([^"]+)"/)[1];
  const steps = workflow.split("\n      - ").slice(1).map((text) => ({ name: text.match(/^name: (.+)/)?.[1], text }));
  const problems = steps.filter(({ name, text }) => text.includes(literal) && !Object.hasOwn(ADMIN_STEPS, name))
    .map(({ name }) => `'${name}' holds the admin credential`);
  if (workflow.split("\n    steps:\n")[0].includes(literal)) problems.push("every step holds the admin credential");
  for (const name of AGENT_STEPS) {
    if (!steps.find((step) => step.name === name)?.text.includes(AGENT_KEY_LINE)) problems.push(`'${name}' has no agent key`);
  }
  for (const { name, text } of steps) {
    if (text.includes("HONUA_MCP_AGENT_KEY:") && !AGENT_STEPS.includes(name)) problems.push(`'${name}' does not need the agent key`);
  }
  return problems;
}

test("the workflow keeps the admin credential away from every step that calls /mcp with the run's key", () => {
  assert.deepEqual(credentialProblems(WORKFLOW), []);
  const [literal] = WORKFLOW.match(/(?<=HONUA_MCP_API_KEY: )\S+/);
  assert.match(credentialProblems(WORKFLOW.replace(AGENT_KEY_LINE, `HONUA_MCP_AGENT_KEY: ${literal}`)).join(),
    /'Exercise MCP through the real official SDK' holds the admin credential/);
  assert.match(credentialProblems(WORKFLOW.replace("\nenv:\n", `\nenv:\n  HONUA_MCP_API_KEY: ${literal}\n`)).join(), /every step holds/);
});

// Each of these bridges hands the admin credential to a release-owned journey that creates its own agent keys.
const ADMIN_CREDENTIAL_READERS = ["agent-key.mjs", "deployment-workspace-validation.mjs", "direct-cancel-validation.mjs",
  "grounding-status-validation.mjs", "ops-events-validation.mjs", "planning-validation.mjs"];

test("only the listed bridges read the admin credential, and every other caller of /mcp reads the run's key through the check", () => {
  const directory = new URL("../", import.meta.url);
  const readersOf = (variable) => readdirSync(directory).filter((name) => name.endsWith(".mjs")
    && readFileSync(new URL(name, directory), "utf8").includes(variable)).sort();
  assert.deepEqual(readersOf("HONUA_MCP_API_KEY"), ADMIN_CREDENTIAL_READERS);
  assert.deepEqual(readersOf("HONUA_MCP_AGENT_KEY"), ["agent-key.mjs"]);
});

test("the workflow revokes the key also after a failure, while the server that issued it still runs", () => {
  const revoke = WORKFLOW.indexOf("- name: Revoke the run's agent key\n");
  assert.ok(revoke > WORKFLOW.lastIndexOf(AGENT_KEY_LINE));
  assert.ok(revoke < WORKFLOW.indexOf("docker stop honua-server"));
  const step = WORKFLOW.slice(revoke).split("\n      - ")[0];
  assert.match(step, /if: always\(\) && steps\.agent-key\.outputs\.id != ''/);
  assert.doesNotMatch(step, /continue-on-error/);
});

async function runCommand(command, server, env, script = new URL("../agent-key.mjs", import.meta.url).pathname) {
  const child = spawn(process.execPath, [script, command], { stdio: ["ignore", "pipe", "inherit"],
    env: { PATH: process.env.PATH, HONUA_BASE_URL: server.baseUrl, HONUA_MCP_API_KEY: ADMIN_CREDENTIAL, ...env } });
  let stdout = "";
  child.stdout.on("data", (chunk) => { stdout += chunk; });
  const [status] = await once(child, "close");
  return { status, stdout };
}

test("the command prints the key only as a mask and hands it to later steps", async () => {
  const directory = mkdtempSync(join(tmpdir(), "mcp-agent-key-"));
  const output = join(directory, "output");
  try {
    await withServer({ status: 201, data: { apiKey: { id: KEY_ID, kind: "agent" }, key: AGENT_KEY } }, async (server) => {
      assert.deepEqual(await runCommand("create", server, { AGENT_KEY_NAME: "run-1", GITHUB_OUTPUT: output }),
        { status: 0, stdout: `::add-mask::${AGENT_KEY}\n` });
      assert.equal(readFileSync(output, "utf8"), `id=${KEY_ID}\nkey=${AGENT_KEY}\n`);
    });
  } finally { rmSync(directory, { recursive: true, force: true }); }
});

test("the command revokes the key, also when it is started through a link", async () => {
  const directory = mkdtempSync(join(tmpdir(), "mcp-agent-key-"));
  const link = join(directory, "agent-key.mjs");
  symlinkSync(new URL("../agent-key.mjs", import.meta.url).pathname, link);
  try {
    await withServer({ data: { id: KEY_ID, status: "revoked" } }, async (server, requests) => {
      assert.equal((await runCommand("revoke", server, { AGENT_KEY_ID: KEY_ID }, link)).status, 0);
      assert.deepEqual(requests.map(({ path }) => path), [`/api/v1/admin/api-keys/${KEY_ID}/revoke`]);
    });
  } finally { rmSync(directory, { recursive: true, force: true }); }
});

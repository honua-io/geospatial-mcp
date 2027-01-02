import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";

const CREDENTIAL = `hnua_${"framing-secret-canary-key".padEnd(43, "0")}`;

const MALFORMED_CASES = [
  {
    name: "truncated-json",
    handle(_request, response) {
      response.writeHead(200, { "content-type": "application/json" });
      response.end('{"jsonrpc":"2.0","id":1,"res');
    },
  },
  {
    name: "wrong-jsonrpc-version",
    handle(body, response) {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({
        jsonrpc: "1.0",
        id: body.id ?? 1,
        result: {
          protocolVersion: "2025-06-18",
          capabilities: { tools: {} },
          serverInfo: { name: "malformed-peer", version: "0.0.0" },
        },
      }));
    },
  },
  {
    name: "wrong-content-type-200",
    handle(_body, response) {
      response.writeHead(200, { "content-type": "text/html; charset=utf-8" });
      response.end("<html><body>not json-rpc</body></html>");
    },
  },
  {
    name: "html-502-proxy-error",
    handle(_body, response) {
      response.writeHead(502, { "content-type": "text/html; charset=utf-8" });
      response.end("<html><body><h1>502 Bad Gateway</h1></body></html>");
    },
  },
  {
    name: "protocol-version-mismatch",
    handle(body, response) {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({
        jsonrpc: "2.0",
        id: body.id ?? 1,
        result: {
          protocolVersion: "1999-01-01",
          capabilities: { tools: {} },
          serverInfo: { name: "malformed-peer", version: "0.0.0" },
        },
      }));
    },
  },
  {
    name: "http-429-non-json",
    handle(_body, response) {
      response.writeHead(429, { "content-type": "text/plain; charset=utf-8" });
      response.end("Too Many Requests");
    },
  },
];

function createFramingServer(framingCase, received) {
  return createServer(async (request, response) => {
    if (request.method !== "POST") {
      response.writeHead(405).end();
      return;
    }
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    let body = {};
    try { body = JSON.parse(Buffer.concat(chunks).toString("utf8")); } catch { /* ignore */ }
    received.push({ method: body.method, hasKey: request.headers["x-api-key"] === CREDENTIAL });
    framingCase.handle(body, response);
  });
}

async function readResults(destination) {
  try {
    const raw = await readFile(destination, "utf8");
    return { raw, result: JSON.parse(raw) };
  } catch (error) {
    if (error.code === "ENOENT") return { raw: null, result: null };
    throw error;
  }
}

async function runRunnerChild(runner, env) {
  const child = spawn(process.execPath, [new URL(`../run-${runner}.mjs`, import.meta.url).pathname], {
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  let stdout = "";
  let stderr = "";
  child.stdout.on("data", (chunk) => { stdout += chunk; });
  child.stderr.on("data", (chunk) => { stderr += chunk; });
  let killedByWatchdog = false;
  const timeout = setTimeout(() => {
    killedByWatchdog = true;
    child.kill("SIGKILL");
  }, 15_000);
  const [code, signal] = await new Promise((resolve) => child.on("close", (c, s) => resolve([c, s])));
  clearTimeout(timeout);
  return { code, signal, killedByWatchdog, stdout, stderr };
}

async function runMalformed(runner, framingCase) {
  const directory = await mkdtemp(join(tmpdir(), "mcp-framing-"));
  const seedPath = join(directory, "seed.sql");
  const idsPath = join(directory, "ids.json");
  await writeFile(seedPath, "'test_service', 'Test Feature Service'\n");
  await writeFile(idsPath, JSON.stringify([{ name: "alpha", id: 21 }]));
  const received = [];
  const listener = createFramingServer(framingCase, received);
  try {
    await new Promise((resolve, reject) => {
      listener.once("error", reject);
      listener.listen(0, "127.0.0.1", resolve);
    });
    const destination = join(directory, "results.json");
    const env = {
      PATH: process.env.PATH,
      MCP_AUTO_OPEN_ENABLED: "false",
      MCP_STORAGE_DIR: directory,
      MCP_CATALOG_PATH: join(directory, "catalog.json"),
      MCP_INSPECTOR_SECRET_STORE: "file",
      MCP_INSPECTOR_SECRET_FILE: join(directory, "secrets.json"),
      HONUA_MCP_SEED_SQL: seedPath,
      HONUA_MCP_FIXTURE_IDS: idsPath,
      HONUA_MCP_SEED_SOURCE_SHA: "a".repeat(40),
      HONUA_MCP_SERVER_SOURCE_SHA: "a".repeat(40),
      HONUA_MCP_URL: `http://127.0.0.1:${listener.address().port}/mcp`,
      HONUA_MCP_AGENT_KEY: CREDENTIAL,
      CERT_RESULTS: destination,
    };
    const processOutcome = await runRunnerChild(runner, env);
    const { raw, result } = await readResults(destination);
    return { ...processOutcome, raw, result, received };
  } finally {
    listener.closeAllConnections();
    await new Promise((resolve) => listener.close(resolve));
    await rm(directory, { recursive: true, force: true });
  }
}

for (const runner of ["sdk", "inspector"]) {
  for (const framingCase of MALFORMED_CASES) {
    test(`${runner} fails closed with no credential leak on ${framingCase.name}`, async () => {
      const outcome = await runMalformed(runner, framingCase);
      assert.equal(outcome.killedByWatchdog, false, `${runner}/${framingCase.name} hung past watchdog: ${outcome.stderr}`);
      assert.equal(outcome.signal, null, `${runner}/${framingCase.name} terminated by signal ${outcome.signal}`);
      assert.notEqual(outcome.code, 0, `${runner}/${framingCase.name} must exit non-zero`);
      assert.ok(outcome.received.length > 0, `${runner}/${framingCase.name} must have attempted initialize`);
      assert.ok(outcome.result, `${runner}/${framingCase.name} must write results.json: ${outcome.stderr}`);
      assert.equal(outcome.result.checks.initialize.result, "fail",
        `${runner}/${framingCase.name} must fail initialize, got: ${JSON.stringify(outcome.result.checks.initialize)}`);
      for (const [surface, content] of [["results.json", outcome.raw], ["stdout", outcome.stdout], ["stderr", outcome.stderr]]) {
        assert.equal(content.includes(CREDENTIAL), false, `${runner}/${framingCase.name} leaked credential in ${surface}`);
      }
    });
  }
}

const TIMEOUT_BOUNDED_SDK_CASES = [
  {
    name: "mismatched JSON-RPC response id",
    handle(body, response) {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({
        jsonrpc: "2.0",
        id: typeof body.id === "number" ? body.id + 999 : "wrong-id",
        result: {
          protocolVersion: "2025-06-18",
          capabilities: { tools: {} },
          serverInfo: { name: "malformed-peer", version: "0.0.0" },
        },
      }));
    },
  },
  {
    name: "partial SSE stream (flushed headers and truncated frame)",
    handle(_body, response) {
      response.writeHead(200, { "content-type": "text/event-stream" });
      response.flushHeaders();
      response.write('event: message\ndata: {"jsonrpc":"2.0","id":1,"res', () => {
        response.destroy();
      });
    },
  },
];

// Streamable HTTP drops unmatched ids and truncated SSE frames rather than failing
// synchronously, so bound client.connect() to 1s instead of waiting for the 60s default.
for (const framingCase of TIMEOUT_BOUNDED_SDK_CASES) {
  test(`sdk rejects ${framingCase.name} without accepting initialize or leaking credentials`, async () => {
    const received = [];
    const listener = createFramingServer(framingCase, received);
    const client = new Client({ name: "geospatial-mcp-framing-control", version: "1.0.0" });
    try {
      await new Promise((resolve, reject) => {
        listener.once("error", reject);
        listener.listen(0, "127.0.0.1", resolve);
      });
      const transport = new StreamableHTTPClientTransport(
        new URL(`http://127.0.0.1:${listener.address().port}/mcp`),
        { requestInit: { headers: { "X-API-Key": CREDENTIAL } } },
      );
      await assert.rejects(
        () => client.connect(transport, { timeout: 1_000 }),
        (error) => {
          assert.equal(String(error).includes(CREDENTIAL), false, "error leaked credential");
          assert.match(String(error), /timed out/i);
          return true;
        },
      );
      assert.ok(received.some((entry) => entry.method === "initialize"));
    } finally {
      await client.close().catch(() => {});
      listener.closeAllConnections();
      await new Promise((resolve) => listener.close(resolve));
    }
  });
}

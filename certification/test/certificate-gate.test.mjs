import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { CLIENTS, OPERATIONS } from "../requirements.mjs";

const REPOSITORY = fileURLToPath(new URL("../..", import.meta.url));
const WORKFLOW = readFileSync(join(REPOSITORY, ".github/workflows/protocol-certification.yml"), "utf8");
const FRAGMENT_PATH = "artifacts/mcp/protocol-certification-fragment.json";

const row = (client, operation, overrides = {}) => ({
  canonical_client: client, operation, required_tier: "nightly", result: "pass", skip_reason: null,
  evidence_receipt: { result: "pass" }, ...overrides,
});
const completeRows = () => Object.values(CLIENTS).flatMap(({ canonicalClient }) =>
  OPERATIONS.map(([, operation]) => row(canonicalClient, operation)));
const fragment = (observations, operationScope = { complete: true }) => JSON.stringify({
  schema: "honua.protocol-certification-fragment/v1", operation_scope: operationScope, observations });
const INCOMPLETE = { complete: false };
const withRow = (operation, overrides) => completeRows().map((entry) =>
  entry.operation === operation && entry.canonical_client === CLIENTS.sdk.canonicalClient ? { ...entry, ...overrides } : entry);
const skipped = { result: "skip", skip_reason: "no authority proof", evidence_receipt: null };

function runCertificateStep(content, tier = "nightly") {
  const step = WORKFLOW.split("- name: Require a complete certificate\n")[1]?.split("\n      - name:")[0];
  assert.ok(step, "the workflow must check the certificate it wrote");
  assert.match(step, /^\s+if: always\(\)$/m);
  assert.doesNotMatch(step, /continue-on-error/);
  const directory = mkdtempSync(join(tmpdir(), "certificate-gate-"));
  try {
    const path = join(directory, "fragment.json");
    if (content !== undefined) writeFileSync(path, content);
    const command = step.match(/run: (.+)/)[1].replace(FRAGMENT_PATH, path);
    return spawnSync("bash", ["-c", command], { cwd: REPOSITORY, encoding: "utf8", env: { ...process.env, EXECUTED_TIER: tier } });
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
}

test("a complete certificate passes", () => {
  const { status, stdout } = runCertificateStep(fragment(completeRows()));
  assert.equal(status, 0, stdout);
});

test("a skipped, failed or unreceipted row fails the job and is named", () => {
  for (const overrides of [skipped, { result: "fail", evidence_receipt: null }, { evidence_receipt: null }]) {
    const { status, stdout } = runCertificateStep(fragment(withRow("tools/call:list_layers", overrides), INCOMPLETE));
    assert.equal(status, 1);
    assert.match(stdout, /::error title=MCP certificate incomplete::Official MCP TypeScript SDK tools\/call:list_layers: /);
  }
});

test("an absent, repeated or unclaimed row fails the job", () => {
  const rows = completeRows();
  assert.match(runCertificateStep(fragment(rows.slice(1))).stdout, /initialize: 0 rows instead of 1/);
  assert.match(runCertificateStep(fragment([...rows, rows[0]])).stdout, /initialize: 2 rows instead of 1/);
  assert.match(runCertificateStep(fragment(rows, INCOMPLETE)).stdout, /operation_scope\.complete is not true/);
  assert.equal(runCertificateStep(fragment([])).status, 1);
});

test("a missing, unreadable or foreign file fails the job", () => {
  for (const content of [undefined, "", "{", "null", "[]", "{}"]) {
    const { status, stdout } = runCertificateStep(content);
    assert.equal(status, 1, String(content));
    assert.match(stdout, /::error/);
  }
});

test("a pull request run defers only the rows that need a higher tier", () => {
  const deferred = completeRows().map((entry) => ({ ...entry, ...skipped }));
  const allowed = runCertificateStep(fragment(deferred, INCOMPLETE), "pr");
  assert.equal(allowed.status, 0, allowed.stdout);
  assert.match(allowed.stdout, /::warning title=No MCP certificate::70 rows need a higher tier/);
  assert.equal(runCertificateStep(fragment(deferred, INCOMPLETE), "nightly").status, 1);
  assert.equal(runCertificateStep(fragment(deferred, INCOMPLETE), "").status, 1);
  assert.equal(runCertificateStep(fragment(withRow("ping", { ...skipped, required_tier: "pr" }), INCOMPLETE), "pr").status, 1);
  assert.equal(runCertificateStep(fragment(withRow("ping", { result: "fail", evidence_receipt: null }), INCOMPLETE), "pr").status, 1);
});

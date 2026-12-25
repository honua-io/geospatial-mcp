import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { prepareOwnedAuthorizationConfiguration, candidateEnvironments } from "../deployment-workspace-validation.mjs";

const vector = JSON.parse(readFileSync(new URL("./fixtures/offline-deployment-workspace-oracle-vector.json", import.meta.url)));
const pins = JSON.parse(readFileSync(new URL("../deployment-workspace-validation-pins.json", import.meta.url)));

test("initial boot posture derives the exact protected configuration and preserves default-policy limits", () => {
  const declared = prepareOwnedAuthorizationConfiguration();
  assert.deepEqual(declared.environment, vector.proof.identityCohort.configuration.environment);
  assert.equal(declared.protectedSourceSha, pins.sourceSha);
  assert.equal(declared.configurationHelperSha256, "sha256:" + pins.sha256["certification/installed-clients/mcp_deployment_identity_configuration.py"]);
  assert.equal(declared.nonDefaultOwnedFixture, true);
  assert.equal(declared.candidateQualified, false);
  assert.equal(declared.environment.MultiTenancy__MultiTenantAdminRoles__0, "admin");
});

test("only the owned authorization candidate leaves the install defaults", () => {
  const control = { ControlPlane__Enabled: "true", ControlPlane__DeclaredVersion: "2026.1=a" };
  const unchanged = structuredClone(control), result = candidateEnvironments(control);
  const options = lines => {
    const pairs = lines.map(line => { const index = line.indexOf("="); return [line.slice(0, index), line.slice(index + 1)]; });
    assert.equal(new Set(pairs.map(([key]) => key)).size, pairs.length);
    return Object.fromEntries(pairs);
  };
  assert.deepEqual(options(result.installDefaults), control);
  assert.deepEqual(options(result.ownedAuthorization), { ...control, ...vector.proof.identityCohort.configuration.environment });
  assert.deepEqual(control, unchanged);
  assert.deepEqual(result.declaration, prepareOwnedAuthorizationConfiguration());
});

test("unsafe or aliased options cannot extend the owned authorization posture", () => {
  for (const value of [null, [], {}, { controlplane__Enabled: "true" }, { MultiTenancy__Enabled: "false" },
    { ControlPlane__Enabled: true }, { ControlPlane__Enabled: "true\nMultiTenancy__Enabled=false" },
    { ControlPlane__Enabled: "true\0" }, { "ControlPlane__Enabled=other": "true" }]) {
    assert.throws(() => candidateEnvironments(value), /ControlPlane environment/);
  }
});

test("the workflow runs only the journeys that need several tenants on the owned authorization candidate", () => {
  const workflow = readFileSync(new URL("../../.github/workflows/protocol-certification.yml", import.meta.url), "utf8");
  const position = text => { const index = workflow.indexOf(text); assert.ok(index > 0, text); return index; };
  const defaultBoot = position('certification/start-candidate.sh "${HONUA_MCP_OPS_ENV_FILE}"');
  const ownedBoot = position('certification/start-candidate.sh "${HONUA_MCP_OWNED_AUTHORIZATION_ENV_FILE}"');
  assert.ok(position("writeFileSync(process.env.HONUA_MCP_OPS_ENV_FILE, installDefaults") < defaultBoot);
  assert.ok(position("writeFileSync(process.env.HONUA_MCP_OWNED_AUTHORIZATION_ENV_FILE, ownedAuthorization") < defaultBoot);
  const journeys = [...workflow.matchAll(/run: (?:.*&& )?node (run-[a-z-]+\.mjs)$/gm)];
  const onOwnedCandidate = journeys.filter(({ index }) => index > ownedBoot).map(([, script]) => script);
  assert.ok(journeys.every(({ index }) => index > defaultBoot));
  assert.deepEqual(onOwnedCandidate, ["run-direct-cancel.mjs", "run-deployment-workspace.mjs"]);
  assert.equal(journeys.length, 11);
  assert.match(workflow, /certification\/artifacts\/owned-authorization-declaration\.json/);
  assert.match(workflow, /certification\/artifacts\/deployment-workspace-results\.json\*/);
});

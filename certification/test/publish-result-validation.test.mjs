import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { pathToFileURL } from "node:url";
import { verifiedFixtureSource } from "../render-validation.mjs";
import { verifyPublishResultProof } from "../publish-result-validation.mjs";

const pins = JSON.parse(readFileSync(new URL("../render-validation-pins.json", import.meta.url), "utf8"));
const OWNED_DEPS = [
  "fixture.v1.json",
  "mcp_candidate_wire.mjs",
  "mcp_execute_plan_state.py",
  "mcp_execute_plan_validation.mjs",
  "mcp_execute_plan_validation.py",
  "mcp_fixed_client_launcher.mjs",
  "mcp_fixed_client_manifest.v1.json",
  "mcp_fixed_sdk_runner.mjs",
  "mcp_ingest_publish_state.py",
  "mcp_ingest_publish_validation.mjs",
  "mcp_ingest_publish_validation.py",
  "mcp_map_package_validation.mjs",
  "mcp_map_package_validation.py",
  "mcp_plan_validation.py",
  "mcp_render_bootstrap.py",
  "mcp_render_validation.mjs",
  "mcp_render_validation.py",
  "mcp_style_state.py",
  "mcp_style_validation.mjs",
  "mcp_style_validation.py",
  "oracles.py",
  "regression.py",
  "render_png.py",
  "mcp_publish_result_validation.mjs",
  "mcp_publish_result_validation.py",
  "mcp_publish_result_state.py",
  "mcp_publish_result_setup.py",
];
const digest = (bytes) => createHash("sha256").update(bytes).digest("hex");

function isolateBridge() {
  const source = verifiedFixtureSource();
  const directory = mkdtempSync(join(tmpdir(), "mcp-publish-result-bridge-"));
  const bundle = join(directory, ".render-validation");
  mkdirSync(bundle);
  for (const file of ["publish-result-validation.mjs", "render-validation.mjs", "render-validation-pins.json"]) {
    copyFileSync(new URL(`../${file}`, import.meta.url), join(directory, file));
  }
  for (const path of Object.keys(pins.sha256)) {
    const name = path.split("/").at(-1);
    copyFileSync(join(source.directory, name), join(bundle, name));
  }
  copyFileSync(join(source.directory, "source-binding.json"), join(bundle, "source-binding.json"));
  return {
    directory,
    bundle,
    close: () => rmSync(directory, { recursive: true, force: true }),
  };
}

test("publish-result bridge dependencies are all pinned with matching source bindings", () => {
  const source = verifiedFixtureSource();
  const binding = JSON.parse(readFileSync(join(source.directory, "source-binding.json"), "utf8"));
  assert.equal(binding.repository, pins.repository);
  assert.equal(binding.sourceSha, pins.sourceSha);
  for (const name of OWNED_DEPS) {
    const key = `certification/installed-clients/${name}`;
    assert.match(pins.sha256[key] ?? "", /^[a-f0-9]{64}$/, `missing pin for ${key}`);
    assert.equal(binding.files[key]?.sha256, pins.sha256[key], `binding mismatch for ${key}`);
    assert.equal(digest(readFileSync(join(source.directory, name))), pins.sha256[key], `byte mismatch for ${key}`);
  }
});

test("publish-result verifier fails closed on missing, mismatched, and forged proofs", () => {
  const sourceSha = "a".repeat(40);
  const imageDigest = `sha256:${"b".repeat(64)}`;
  for (const proof of [
    undefined,
    null,
    {},
    { candidateImage: `ghcr.io/honua-io/honua-server@sha256:${"0".repeat(64)}` },
    { positive: true, negative: true, mediaSchema: true, candidateImage: `ghcr.io/honua-io/honua-server@${imageDigest}` },
  ]) {
    assert.equal(
      verifyPublishResultProof(proof, sourceSha, imageDigest, "tools/call:publish_result", "Official MCP TypeScript SDK", "1.32.1"),
      false,
    );
  }
});

test("publish-result bridge rejects tampered dependency bytes and source-binding mutations", async () => {
  const control = isolateBridge();
  try {
    const render = await import(pathToFileURL(join(control.directory, "render-validation.mjs")).href);
    const bridge = await import(pathToFileURL(join(control.directory, "publish-result-validation.mjs")).href);
    const target = join(control.bundle, "mcp_publish_result_validation.mjs");
    const original = readFileSync(target);
    try {
      writeFileSync(target, "unreviewed changed bytes");
      assert.throws(() => render.verifiedFixtureSource(), /bytes differ from reviewed pins/);
      assert.equal(
        bridge.verifyPublishResultProof(
          { candidateImage: `img@sha256:${"b".repeat(64)}` },
          pins.sourceSha,
          `sha256:${"b".repeat(64)}`,
          "tools/call:publish_result",
          "Official MCP TypeScript SDK",
          "1.32.1",
        ),
        false,
      );
      assert.throws(() => bridge.publishResultScenarios(() => {}, "Official MCP TypeScript SDK", "1.32.1", "out.json"), /bytes differ from reviewed pins/);
    } finally {
      writeFileSync(target, original);
    }
    const bindingPath = join(control.bundle, "source-binding.json");
    const originalBinding = readFileSync(bindingPath);
    try {
      const binding = JSON.parse(originalBinding);
      binding.sourceSha = "0".repeat(40);
      writeFileSync(bindingPath, JSON.stringify(binding));
      assert.throws(() => render.verifiedFixtureSource(), /exact reviewed binding/);
      assert.throws(() => bridge.publishResultScenarios(() => {}, "Official MCP TypeScript SDK", "1.32.1", "out.json"), /exact reviewed binding/);
    } finally {
      writeFileSync(bindingPath, originalBinding);
    }
  } finally {
    control.close();
  }
});

test("publish-result bridge refuses to load when source-binding.json is absent", async () => {
  const control = isolateBridge();
  try {
    rmSync(join(control.bundle, "source-binding.json"));
    await assert.rejects(
      () => import(pathToFileURL(join(control.directory, "publish-result-validation.mjs")).href),
      /shared render source missing/,
    );
  } finally {
    control.close();
  }
});

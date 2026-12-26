import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const REPO_ROOT = fileURLToPath(new URL("../..", import.meta.url));
const CERT_WORKFLOW = readFileSync(join(REPO_ROOT, ".github/workflows/protocol-certification.yml"), "utf8");
const SOURCE_CONTROLS_WORKFLOW = readFileSync(
  join(REPO_ROOT, ".github/workflows/mcp-producer-source-controls.yml"),
  "utf8",
);

function extractStepBlock(workflow, stepName) {
  const marker = `- name: ${stepName}\n`;
  const after = workflow.split(marker)[1];
  assert.ok(after, `missing step '${stepName}'`);
  return after.split("\n      - name:")[0];
}

function extractRunScript(workflow, stepName) {
  const block = extractStepBlock(workflow, stepName);
  const runMatch = block.match(/run: \|\n([\s\S]*)$/);
  assert.ok(runMatch, `step '${stepName}' must have a block run script`);
  return runMatch[1].replace(/^ {10}/gm, "");
}

function runRosterStep({ curlScript, sha = "a".repeat(40) }) {
  const temp = mkdtempSync(join(tmpdir(), "mcp-roster-step-"));
  try {
    const binDir = join(temp, "bin");
    const workDir = join(temp, "work");
    const outputFile = join(temp, "github-output");
    const summaryFile = join(temp, "github-summary");
    writeFileSync(outputFile, "");
    writeFileSync(summaryFile, "");
    mkdirSync(binDir, { recursive: true });
    mkdirSync(join(workDir, "certification"), { recursive: true });
    mkdirSync(join(workDir, "spec/schemas"), { recursive: true });
    copyFileSync(
      join(REPO_ROOT, "certification/check-roster-parity.mjs"),
      join(workDir, "certification/check-roster-parity.mjs"),
    );
    copyFileSync(
      join(REPO_ROOT, "spec/schemas/index.json"),
      join(workDir, "spec/schemas/index.json"),
    );
    const curlPath = join(binDir, "curl");
    writeFileSync(curlPath, curlScript);
    chmodSync(curlPath, 0o755);

    const script = extractRunScript(CERT_WORKFLOW, "Check MCP tool roster parity against the server source SHA");
    const result = spawnSync("bash", ["-c", script], {
      cwd: workDir,
      encoding: "utf8",
      env: {
        ...process.env,
        PATH: `${binDir}:${process.env.PATH}`,
        SERVER_SOURCE_SHA: sha,
        GITHUB_OUTPUT: outputFile,
        GITHUB_STEP_SUMMARY: summaryFile,
      },
    });
    return {
      status: result.status,
      stdout: result.stdout,
      stderr: result.stderr,
      output: readFileSync(outputFile, "utf8"),
      summary: readFileSync(summaryFile, "utf8"),
    };
  } finally {
    rmSync(temp, { recursive: true, force: true });
  }
}

function matchingRosterJson() {
  const index = JSON.parse(readFileSync(join(REPO_ROOT, "spec/schemas/index.json"), "utf8"));
  const names = index.tools
    .filter((tool) => tool.implementationStatus === "implemented")
    .map((tool) => tool.referenceToolName);
  return JSON.stringify({ serverSha: "a".repeat(40), static: names, projectedAdmin: [] });
}

function runEnforceStep(overrides = {}) {
  let script = extractRunScript(CERT_WORKFLOW, "Enforce MCP certification failure semantics");
  script = script.replace(/\$\{\{ steps\.([a-z0-9-]+)\.outcome \}\}/g, (_match, id) => {
    return overrides[id] ?? "success";
  });
  script = script.replace(/\$\{\{ steps\.roster\.outputs\.status \}\}/g, () => {
    return "rosterStatus" in overrides ? overrides.rosterStatus : "pass";
  });
  return spawnSync("bash", ["-c", script], { encoding: "utf8" });
}

function assertUploadArtifactFailClosed(workflow) {
  const block = extractStepBlock(workflow, "Retain source-only control provenance");
  assert.doesNotMatch(block, /^\s+continue-on-error:\s*true\b/m, "upload step must not swallow errors");
  assert.match(block, /^\s+if-no-files-found:\s*error\b/m, "upload step must fail on empty artifact matches");
}

test("roster step exits nonzero and records blocked on HTTP 404", () => {
  const res = runRosterStep({
    curlScript: "#!/usr/bin/env bash\nprintf '404'\n",
  });
  assert.notEqual(res.status, 0);
  assert.match(res.stdout, /::error title=MCP roster parity blocked::/);
  assert.match(res.output, /status=blocked/);
  assert.match(res.summary, /blocked: roster not published/);
});

test("roster step exits nonzero on crashed curl or empty HTTP code or empty body", () => {
  const crashed = runRosterStep({ curlScript: "#!/usr/bin/env bash\nexit 22\n" });
  assert.notEqual(crashed.status, 0);

  const emptyCode = runRosterStep({ curlScript: "#!/usr/bin/env bash\ntrue\n" });
  assert.notEqual(emptyCode.status, 0);

  const emptyBody = runRosterStep({
    curlScript: "#!/usr/bin/env bash\nout=''\nwhile [[ $# -gt 0 ]]; do [[ $1 == -o ]] && { out=$2; shift 2; } || shift; done\n: > \"$out\"\nprintf '200'\n",
  });
  assert.notEqual(emptyBody.status, 0);
});

test("roster step passes on HTTP 200 with matching roster", () => {
  const roster = matchingRosterJson();
  const res = runRosterStep({
    curlScript: `#!/usr/bin/env bash\nout=''\nwhile [[ $# -gt 0 ]]; do [[ $1 == -o ]] && { out=$2; shift 2; } || shift; done\ncat <<'EOF' > "$out"\n${roster}\nEOF\nprintf '200'\n`,
  });
  assert.equal(res.status, 0, `${res.stdout}\n${res.stderr}`);
  assert.match(res.output, /status=pass/);
});

test("enforce step fails when roster is skipped, failed, blocked, or empty", () => {
  assert.equal(runEnforceStep().status, 0);
  assert.notEqual(runEnforceStep({ roster: "skipped" }).status, 0);
  assert.notEqual(runEnforceStep({ roster: "failure" }).status, 0);
  assert.notEqual(runEnforceStep({ rosterStatus: "blocked" }).status, 0);
  assert.notEqual(runEnforceStep({ rosterStatus: "" }).status, 0);
});

test("source controls upload step fails closed on missing files and rejects weakened variants", () => {
  assertUploadArtifactFailClosed(SOURCE_CONTROLS_WORKFLOW);
  assert.throws(() => assertUploadArtifactFailClosed("jobs:\n  x:\n    steps:\n"));
  assert.throws(() => assertUploadArtifactFailClosed(
    SOURCE_CONTROLS_WORKFLOW.replace("if-no-files-found: error", "if-no-files-found: warn"),
  ));
  assert.throws(() => assertUploadArtifactFailClosed(
    SOURCE_CONTROLS_WORKFLOW.replace(
      "if: always()",
      "if: always()\n        continue-on-error: true",
    ),
  ));
});

test("broken close-external-prs workflow is removed", () => {
  assert.equal(existsSync(join(REPO_ROOT, ".github/workflows/close-external-prs.yml")), false);
});

function triggerPaths(workflow, event) {
  const block = workflow.match(new RegExp(`^  ${event}:\\n((?:    .*\\n)+)`, "m"))?.[1] ?? "";
  return [...block.matchAll(/^ {6}- "?([^"\n]+)"?$/gm)].map(([, path]) => path);
}

test("source controls run for every file their controls read", () => {
  for (const event of ["pull_request", "push"]) {
    const paths = triggerPaths(SOURCE_CONTROLS_WORKFLOW, event);
    for (const required of ["certification/**", "conformance/**", "spec/**", ".github/workflows/protocol-certification.yml", ".github/workflows/docs.yml",
      ".github/workflows/mcp-producer-source-controls.yml", ".github/requirements/mcp-ops.lock"]) {
      assert.ok(paths.includes(required), `${event} does not run for ${required}`);
    }
  }
});

test("the always-run conformance job checks the content tree pins", () => {
  const docs = readFileSync(join(REPO_ROOT, ".github/workflows/docs.yml"), "utf8");
  assert.deepEqual(triggerPaths(docs, "pull_request"), []);
  assert.match(extractStepBlock(docs, "Check content tree pins"), /node --test certification\/test\/corpus-trees\.test\.mjs/);
});

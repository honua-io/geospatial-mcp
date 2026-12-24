import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import test from "node:test";

const workflow = readFileSync(new URL("../../.github/workflows/protocol-certification.yml", import.meta.url), "utf8");
const identityStep = workflow.split("- name: Resolve tier and exact candidate identity\n")[1].split("\n      - ")[0];
const tierSelection = identityStep.split("        run: |\n")[1].split('          image="${INPUT_IMAGE')[0];

const selectTier = (environment) => spawnSync("bash", ["-c", `${tierSelection}\necho "selected=\${tier}"`], { encoding: "utf8",
  env: { PATH: process.env.PATH, EVENT_NAME: "workflow_dispatch", INPUT_TIER: "", NIGHTLY_DISPATCH_ID: "", ...environment } });

test("a nightly dispatch cannot select the tier that certifies nothing", () => {
  assert.match(identityStep, /NIGHTLY_DISPATCH_ID: \$\{\{ inputs\.nightly_dispatch_id \}\}/);
  for (const INPUT_TIER of ["pr", ""]) {
    const { status, stdout } = selectTier({ INPUT_TIER, NIGHTLY_DISPATCH_ID: "nightly-certification-1-1" });
    assert.equal(status, 1);
    assert.match(stdout, /::error::A nightly dispatch must select/);
  }
});

test("every other combination selects its tier", () => {
  for (const [environment, tier] of [
    [{ INPUT_TIER: "release", NIGHTLY_DISPATCH_ID: "nightly-certification-1-1" }, "release"],
    [{ INPUT_TIER: "nightly", NIGHTLY_DISPATCH_ID: "nightly-certification-1-1" }, "nightly"],
    [{ INPUT_TIER: "pr" }, "pr"],
    [{ EVENT_NAME: "schedule" }, "nightly"],
    [{ EVENT_NAME: "pull_request" }, "pr"],
  ]) {
    const { status, stdout } = selectTier(environment);
    assert.equal(status, 0);
    assert.match(stdout, new RegExp(`selected=${tier}$`, "m"));
  }
});

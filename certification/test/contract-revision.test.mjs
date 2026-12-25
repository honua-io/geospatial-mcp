import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { contractRevisionProblems } from "../contract-revision.mjs";

function withRepository(run) {
  const root = mkdtempSync(join(tmpdir(), "contract-revision-"));
  const git = (...args) => execFileSync("git", ["-c", "user.name=test", "-c", "user.email=test@example.invalid", ...args],
    { cwd: root, encoding: "utf8" }).trim();
  const commit = (files) => {
    for (const [path, content] of Object.entries(files)) {
      mkdirSync(join(root, path, ".."), { recursive: true });
      writeFileSync(join(root, path), content);
    }
    git("add", ".");
    git("commit", "-q", "--no-verify", "-m", "change");
    return git("rev-parse", "HEAD");
  };
  try {
    git("init", "-q");
    run({ root, commit });
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

test("a named revision with the tested folders passes, also when other files changed later", () => {
  withRepository(({ root, commit }) => {
    const named = commit({ "spec/a.md": "one", "conformance/b.json": "{}" });
    assert.deepEqual(contractRevisionProblems(named, root), []);
    commit({ "README.md": "later" });
    assert.deepEqual(contractRevisionProblems(named, root), []);
  });
});

test("a named revision with another contract or corpus, or an unknown one, is a problem", () => {
  withRepository(({ root, commit }) => {
    const named = commit({ "spec/a.md": "one", "conformance/b.json": "{}" });
    commit({ "spec/a.md": "two" });
    assert.match(contractRevisionProblems(named, root).join(), /^spec\/ is .+ but receipts name/);
    commit({ "conformance/b.json": "[]" });
    assert.equal(contractRevisionProblems(named, root).length, 2);
    assert.equal(contractRevisionProblems("0".repeat(40), root).length, 2);
  });
});

test("every run that can issue receipts checks the revision they name", () => {
  const workflow = readFileSync(new URL("../../.github/workflows/protocol-certification.yml", import.meta.url), "utf8");
  const step = workflow.split("- name: Require that receipts name the tested contract\n")[1]?.split("\n      - name:")[0];
  assert.ok(step);
  assert.match(step, /if: always\(\) && steps\.identity\.outputs\.tier != 'pr'/);
  assert.match(step, /node certification\/check-contract-revision\.mjs/);
  assert.doesNotMatch(step, /continue-on-error/);
});

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, rmSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const SCRIPTS = ["requirements.mjs", "certificate-review.mjs", "check-certificate.mjs",
  "contract-revision.mjs", "check-contract-revision.mjs"];

test("a check that is started through a symbolic link still fails", () => {
  const root = mkdtempSync(join(tmpdir(), "symlinked-checks-"));
  try {
    mkdirSync(join(root, "real folder"));
    for (const script of SCRIPTS)
      cpSync(fileURLToPath(new URL(`../${script}`, import.meta.url)), join(root, "real folder", script));
    symlinkSync(join(root, "real folder"), join(root, "link"));
    for (const [script, message] of [["check-certificate.mjs", /missing or unreadable/], ["check-contract-revision.mjs", /cannot be compared/]]) {
      for (const options of [[], ["--preserve-symlinks", "--preserve-symlinks-main"]]) {
        const { status, stdout } = spawnSync(process.execPath, [...options, join(root, "link", script), join(root, "absent.json"), "nightly"], { encoding: "utf8" });
        assert.equal(status, 1, script);
        assert.match(stdout, message);
      }
    }
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

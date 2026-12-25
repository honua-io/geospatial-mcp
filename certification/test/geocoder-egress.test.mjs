import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const SCRIPT = fileURLToPath(new URL("../check-geocoder-egress.sh", import.meta.url));
const PUBLIC_CALL = "echo 'Start processing HTTP request GET https://nominatim.openstreetmap.org/search'";
const CLEAN = "echo 'Now listening on: http://[::]:8080'";
const SEVERAL_MEGABYTES = "yes 'Request finished HTTP/1.1 POST http://localhost:8080/mcp' | head -c 4000000";

function checkEgress(logs) {
  const directory = mkdtempSync(join(tmpdir(), "geocoder-egress-"));
  process.on("exit", () => rmSync(directory, { recursive: true, force: true }));
  const cases = Object.entries(logs).map(([name, body]) => `${name}) ${body} ;;`).join("\n");
  writeFileSync(join(directory, "docker"),
    `#!/usr/bin/env bash\nset -e\ncase "$2" in\n${cases}\n*) echo "No such container: $2" >&2; exit 1 ;;\nesac\n`, { mode: 0o755 });
  return (...containers) => spawnSync(SCRIPT, containers,
    { encoding: "utf8", env: { ...process.env, PATH: `${directory}:${process.env.PATH}` } });
}

test("a public geocoder call fails the check however much log follows it", () => {
  const { status, stdout } = checkEgress({ candidate: `${PUBLIC_CALL}; ${SEVERAL_MEGABYTES}` })("candidate");
  assert.equal(status, 1);
  assert.match(stdout, /candidate contacted a public geocoder/);
});

test("a call that is logged on the error stream fails the check", () => {
  assert.equal(checkEgress({ candidate: `${PUBLIC_CALL} >&2` })("candidate").status, 1);
});

test("a log that cannot be read or is empty fails the check", () => {
  for (const log of ["exit 1", `${CLEAN}; exit 1`, "true"]) {
    const { status, stdout } = checkEgress({ candidate: log })("candidate");
    assert.equal(status, 1);
    assert.match(stdout, /cannot be read/);
  }
  assert.notEqual(checkEgress({})().status, 0);
});

test("a clean log passes, and every named candidate is checked", () => {
  const check = checkEgress({ clean: `${CLEAN}; ${SEVERAL_MEGABYTES}`, calling: PUBLIC_CALL });
  assert.equal(check("clean").status, 0);
  assert.equal(check("clean", "calling").status, 1);
  assert.match(check("absent", "calling").stdout, /calling contacted a public geocoder/);
});

test("the workflow checks the logs of both candidates", () => {
  const workflow = readFileSync(new URL("../../.github/workflows/protocol-certification.yml", import.meta.url), "utf8");
  const step = workflow.split("- name: Refuse any public geocoder egress\n")[1].split("\n      - name:")[0];
  assert.match(step, /if: always\(\)/);
  assert.match(step, /check-geocoder-egress\.sh honua-server-install-defaults honua-server$/m);
});

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const readme = read("README.md");
const pins = JSON.parse(read("requirements-pins.json"));

test("the README describes the default catalog as it is pinned", () => {
  assert.match(readme, /The default catalog is the one that\n`requirements-pins\.json` names/);
  const shortCommits = [...readme.matchAll(/`([0-9a-f]{7,39})`/g)].map(([, commit]) => commit);
  assert.deepEqual(shortCommits, [], "a shortened commit cannot be checked against a pin");
  const revisions = [...readme.matchAll(/`(\d{4}-\d{2}-\d{2}-complete\.\d+)`/g)].map(([, revision]) => revision);
  assert.deepEqual(revisions.filter((revision) => revision !== pins.requirementsRevision), []);
});

test("the README gives the size of the render bundle as it is pinned", () => {
  const { sha256 } = JSON.parse(read("render-validation-pins.json"));
  const sizes = [...readme.matchAll(/(?:complete |all)(\d+)[ -](?:file shared scenario|source bytes)/g)].map(([, size]) => Number(size));
  assert.deepEqual(sizes, [Object.keys(sha256).length, Object.keys(sha256).length]);
  assert.doesNotMatch(readme, /twenty-three files/);
});

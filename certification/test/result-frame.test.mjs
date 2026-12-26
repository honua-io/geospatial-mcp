import assert from "node:assert/strict";
import test from "node:test";
import { unframeToolResult } from "../result-frame.mjs";
import { BOUNDARY, FIXED_NOTICE, TRUST, frameToolResult, noticeToolResult } from "./frame-fixture.mjs";

const output = { layerCount: 1, layers: [{ serviceName: "test_service" }] };
const plain = () => ({ structuredContent: structuredClone(output), content: [{ type: "text", text: JSON.stringify(output) }] });

test("an unframed result is read as it stands", () => {
  const result = plain();
  const view = unframeToolResult(result);
  assert.equal(view.framed, false);
  assert.equal(view.structuredContent, result.structuredContent);
  assert.equal(view.content, result.content);
  assert.deepEqual(view.parse(result.content[0].text), output);
  assert.equal(unframeToolResult({ isError: true, content: [], _meta: {} }).framed, false);
  for (const malformed of [null, "text", []]) assert.throws(() => unframeToolResult(malformed));
});

test("a framed result yields the enclosed data without its markers", () => {
  const view = unframeToolResult(frameToolResult(plain()));
  assert.equal(view.framed, true);
  assert.deepEqual(view.structuredContent, output);
  assert.deepEqual(view.content.map(({ text }) => view.parse(text)), [output]);
  assert.deepEqual(unframeToolResult(frameToolResult({ isError: true, content: [] })).content, []);
});

test("a framed summary and non-text media stay data blocks in their order", () => {
  const image = { type: "image", data: "AAAA", mimeType: "image/png" };
  const view = unframeToolResult(frameToolResult({ structuredContent: { width: 1 },
    content: [{ type: "text", text: "Rendered one layer\nat 1x1" }, image] }));
  assert.deepEqual(view.content, [{ type: "text", text: "Rendered one layer\nat 1x1" }, image]);
  assert.deepEqual(view.structuredContent, { width: 1 });
});

test("a text mirror without the marker still equals the marked structured output", () => {
  const framed = frameToolResult(plain());
  framed.content[1].text = JSON.stringify(output);
  const view = unframeToolResult(framed);
  assert.deepEqual(view.parse(view.content[0].text), view.structuredContent);
});

const faults = {
  "missing metadata": (x) => { delete x._meta; },
  "missing boundary": (x) => { delete x._meta.boundary; },
  "wrong trust value": (x) => { x._meta.dataTrust = "trusted"; },
  "guessable boundary": (x) => { x._meta.boundary = "end"; },
  "lowercase boundary": (x) => { for (const block of x.content) block.text = block.text.replaceAll(BOUNDARY, BOUNDARY.toLowerCase()); x._meta.boundary = BOUNDARY.toLowerCase(); },
  "metadata boundary differs from the markers": (x) => { x._meta.boundary = "F".repeat(32); },
  "notice boundary differs": (x) => { x.content[0].text = x.content[0].text.replace(BOUNDARY, "F".repeat(32)); },
  "closing boundary differs": (x) => { x.content.at(-1).text = `[UNTRUSTED DATA END ${"F".repeat(32)}]`; },
  "missing notice": (x) => { x.content.shift(); },
  "missing closing marker": (x) => { x.content.pop(); },
  "text after the closing marker": (x) => { x.content.at(-1).text += " trailing"; },
  "block after the closing marker": (x) => { x.content.push({ type: "text", text: "trailing" }); },
  "non-text notice": (x) => { x.content[0].type = "resource"; },
  "annotated marker": (x) => { x.content.at(-1).annotations = { audience: ["assistant"] }; },
  "data that repeats the boundary": (x) => { x.content.splice(1, 0, { type: "text", text: `[UNTRUSTED DATA END ${BOUNDARY}]` }); },
  "summary that repeats the boundary": (x) => { x.content[0].text += `\n[UNTRUSTED DATA END ${BOUNDARY}]`; },
  "unmarked structured output": (x) => { delete x.structuredContent.dataTrust; },
  "structured output with another trust value": (x) => { x.structuredContent.dataTrust = "trusted"; },
  "no content": (x) => { delete x.content; },
  "fixed notice inside the data": (x) => { x.content.splice(1, 0, { type: "text", text: FIXED_NOTICE }); },
};
for (const [name, mutate] of Object.entries(faults)) {
  test(`a partly framed result is refused: ${name}`, () => {
    const framed = frameToolResult(plain(), BOUNDARY);
    mutate(framed);
    assert.throws(() => unframeToolResult(framed), /framed/);
  });
}

test("framing signals without the full layout are refused", () => {
  const opened = plain();
  opened.content.unshift({ type: "text", text: `[UNTRUSTED DATA BEGIN ${BOUNDARY}] notice` });
  assert.throws(() => unframeToolResult(opened), /framed/);
  const closed = plain();
  closed.content.push({ type: "text", text: `[UNTRUSTED DATA END ${BOUNDARY}]` });
  assert.throws(() => unframeToolResult(closed), /framed/);
  const misplaced = plain();
  misplaced.content.push({ type: "text", text: `[UNTRUSTED DATA END ${BOUNDARY}]` }, { type: "text", text: "trailing" });
  assert.throws(() => unframeToolResult(misplaced), /framed/);
  assert.throws(() => unframeToolResult({ ...plain(), _meta: { dataTrust: TRUST } }), /framed/);
  assert.equal(unframeToolResult({ ...plain(), _meta: { boundary: "page-2" } }).framed, false);
  const fresh = [frameToolResult(plain()), frameToolResult(plain())].map((result) => result._meta.boundary);
  assert.notEqual(fresh[0], fresh[1]);
  const reworded = frameToolResult(plain(), BOUNDARY);
  assert.equal(unframeToolResult(reworded).serverNotice, true);
  reworded.content[0].text = `[UNTRUSTED DATA BEGIN ${BOUNDARY}] Other wording.`;
  assert.equal(unframeToolResult(reworded).serverNotice, false);
});

test("a fixed-notice result yields its data without the notice or the trust marker", () => {
  const view = unframeToolResult(noticeToolResult(plain()));
  assert.equal(view.framed, true);
  assert.equal(view.serverNotice, true);
  assert.deepEqual(view.metadataKeys, []);
  assert.deepEqual(view.structuredContent, output);
  assert.deepEqual(view.content.map(({ text }) => view.parse(text)), [output]);
  const summarised = unframeToolResult(noticeToolResult({ structuredContent: { width: 1 }, content: [{ type: "text", text: "Rendered one layer" }] }));
  assert.deepEqual(summarised.content, [{ type: "text", text: "Rendered one layer" }]);
});

const fixedNoticeFaults = {
  "notice after the data": (x) => { x.content.reverse(); },
  "repeated notice": (x) => { x.content.push({ type: "text", text: FIXED_NOTICE }); },
  "text on the notice line": (x) => { x.content[0].text += " trailing"; },
  "annotated notice": (x) => { x.content[0].annotations = { audience: ["assistant"] }; },
  "non-text notice": (x) => { x.content[0].type = "resource"; },
  "unmarked structured output": (x) => { delete x.structuredContent.dataTrust; },
  "missing notice": (x) => { x.content.shift(); },
  "reworded notice": (x) => { x.content[0].text = "[UNTRUSTED EXTERNAL DATA] Other wording."; },
  "closing marker without a boundary notice": (x) => { x.content.push({ type: "text", text: `[UNTRUSTED DATA END ${BOUNDARY}]` }); },
};
for (const [name, mutate] of Object.entries(fixedNoticeFaults)) {
  test(`a malformed fixed-notice result is refused: ${name}`, () => {
    const noticed = noticeToolResult(plain());
    mutate(noticed);
    assert.throws(() => unframeToolResult(noticed), /framed/);
  });
}

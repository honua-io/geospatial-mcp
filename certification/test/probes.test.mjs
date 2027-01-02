import assert from "node:assert/strict";
import test from "node:test";
import { BOUNDARY, TRUST, frameToolResult, noticeToolResult } from "./frame-fixture.mjs";
import { authenticationDenial, assertToolRoster, collectPages, inspectorServerToolError, missingTool, MISSING_TOOL, INSPECTOR_SERVER_ERROR_TOOL } from "../probes.mjs";

const call = (result) => ({ callTool: async () => result });
const errorResult = (code, extra = {}) => ({ isError: true, structuredContent: { status: "error", code, ...extra } });

test("unknown tool requires the typed protocol failure and never catches its own success sentinel", async () => {
  for (const result of [{ content: [] }, { isError: false, structuredContent: {} }, errorResult("unauthenticated"), errorResult("internal")]) {
    await assert.rejects(missingTool(call(result)));
  }
  for (const error of [new Error("network down"), { code: -32602, data: { code: "invalid_argument" }, message: "other argument" }]) {
    await assert.rejects(missingTool({ callTool: async () => { throw error; } }));
  }
  const client = { callTool: async () => { throw { code: -32602, data: { code: "invalid_argument" }, message: `Unknown MCP tool '${MISSING_TOOL}'` }; } };
  assert.deepEqual(await missingTool(client), { rejected: true, protocolCode: -32602, code: "invalid_argument" });
});

test("unknown tool accepts a server-worded message that carries the name in marked detail", async () => {
  const failure = (data) => ({ callTool: async () => { throw { code: -32602, message: "The request failed (invalid_argument).", data }; } });
  const detail = `Unknown MCP tool '${MISSING_TOOL}'.`;
  assert.deepEqual(await missingTool(failure({ code: "invalid_argument", detail, dataTrust: TRUST })),
    { rejected: true, protocolCode: -32602, code: "invalid_argument" });
  for (const data of [{ code: "invalid_argument", detail: "other argument", dataTrust: TRUST },
    { code: "invalid_argument", detail: [MISSING_TOOL] }, { code: "invalid_argument", detail }, { code: "invalid_argument", detail, dataTrust: "trusted" },
    { code: "internal", detail, dataTrust: TRUST }]) {
    await assert.rejects(missingTool(failure(data)));
  }
});

const serverQueryError = () => {
  const output = {
    status: "error", code: "invalid_argument", message: "'serviceId' is required.",
    error: { kind: "ValidationFailed", message: "'serviceId' is required.", stepId: null, violations: null },
  };
  return {
    exitCode: 5,
    stdout: JSON.stringify({ isError: true, structuredContent: output, content: [{ type: "text", text: JSON.stringify(output) }] }),
    stderr: JSON.stringify({ error: { code: "tool_is_error", message: `Tool '${INSPECTOR_SERVER_ERROR_TOOL}' returned isError:true.` } }),
  };
};

test("Inspector server tool error rejects a local name refusal and requires the incomplete query", () => {
  const local = { exitCode: 5, stdout: "", stderr: JSON.stringify({ error: { code: "tool_not_found", message: `Tool '${MISSING_TOOL}' not found on server.` } }) };
  assert.throws(() => inspectorServerToolError(local), /locally/);
  const stuffed = { ...local, stdout: serverQueryError().stdout };
  assert.throws(() => inspectorServerToolError(stuffed), /locally/);
  const passed = serverQueryError();
  assert.deepEqual(inspectorServerToolError(passed), { rejected: true, code: "invalid_argument", tool: INSPECTOR_SERVER_ERROR_TOOL, serverOrigin: true });
  const wrapped = serverQueryError();
  wrapped.stdout = JSON.stringify({ result: JSON.parse(wrapped.stdout) });
  assert.deepEqual(inspectorServerToolError(wrapped), { rejected: true, code: "invalid_argument", tool: INSPECTOR_SERVER_ERROR_TOOL, serverOrigin: true });
  const framed = serverQueryError();
  framed.stdout = JSON.stringify({ result: frameToolResult(JSON.parse(framed.stdout)) });
  assert.deepEqual(inspectorServerToolError(framed), { rejected: true, code: "invalid_argument", tool: INSPECTOR_SERVER_ERROR_TOOL, serverOrigin: true });
  for (const mutate of [(result) => { result.content[1].text = JSON.stringify({ status: "error", code: "invalid_argument", message: "other" }); },
    (result) => { result.content.pop(); }, (result) => { result._meta.boundary = "F".repeat(32); },
    (result) => { result.content.splice(1, 1); }]) {
    const broken = serverQueryError();
    const result = frameToolResult(JSON.parse(broken.stdout));
    mutate(result);
    broken.stdout = JSON.stringify(result);
    assert.throws(() => inspectorServerToolError(broken));
  }
  for (const mutate of [
    (value) => { value.exitCode = 0; },
    (value) => { value.stderr = JSON.stringify({ error: { code: "tool_is_error", message: "Tool 'honua_list_layers' returned isError:true." } }); },
    (value) => { value.stdout = JSON.stringify({ isError: false, structuredContent: { features: [] } }); },
    (value) => {
      const output = { status: "error", code: "not_found", message: "missing", error: { kind: "NotFound", message: "missing" } };
      value.stdout = JSON.stringify({ isError: true, structuredContent: output, content: [{ type: "text", text: JSON.stringify(output) }] });
    },
    (value) => {
      const parsed = JSON.parse(value.stdout);
      parsed.content[0].text = JSON.stringify({ status: "error", code: "invalid_argument", message: "other" });
      value.stdout = JSON.stringify(parsed);
    },
    (value) => {
      const parsed = JSON.parse(value.stdout);
      parsed.structuredContent.features = [{ id: 1 }];
      parsed.content[0].text = JSON.stringify(parsed.structuredContent);
      value.stdout = JSON.stringify(parsed);
    },
  ]) {
    const broken = serverQueryError();
    mutate(broken);
    assert.throws(() => inspectorServerToolError(broken));
  }
});

test("auth probe invokes a protected tool and requires typed denial with no data", async () => {
  let request;
  const denied = errorResult("unauthenticated", { requiresReauthentication: true });
  assert.equal((await authenticationDenial({ callTool: async (value) => { request = value; return denied; } })).rejected, true);
  assert.equal(request.name, "honua_list_layers");
  for (const result of [{ isError: false, structuredContent: { layers: [] } }, errorResult("permission_denied"),
    errorResult("unauthenticated", { requiresReauthentication: true, layers: [{ id: 1 }] }),
    { ...denied, isError: "true" }, errorResult("unauthenticated", { requiresReauthentication: false })]) {
    await assert.rejects(authenticationDenial(call(result)));
  }
});

test("auth refusal cannot conceal data in nested, secondary or metadata channels", async () => {
  const output = { status: "error", code: "unauthenticated", message: "Authentication required", requiresReauthentication: true,
    resourceUri: null, error: { kind: "unauthenticated", message: "Authentication required", stepId: null, violations: null } };
  const valid = { isError: true, structuredContent: output, content: [{ type: "text", text: JSON.stringify(output) }] };
  assert.equal((await authenticationDenial(call(valid))).rejected, true);
  for (const mutate of [(x) => { x.structuredContent.data = { layers: [{ id: 1 }] }; },
    (x) => { x.structuredContent.error.data = { features: [1] }; }, (x) => { x._meta = { privateData: [1] }; },
    (x) => { x.privateData = [1]; }, (x) => { x.content.push({ type: "text", text: "private data" }); },
    (x) => { x.content[0] = { type: "text", text: JSON.stringify({ ...output, layers: [1] }) }; },
    (x) => { x.content[0] = { type: "image", data: "private", mimeType: "image/png" }; },
    (x) => { x.structuredContent.proposalId = "private-proposal"; }]) {
    const leaked = structuredClone(valid); mutate(leaked);
    await assert.rejects(authenticationDenial(call(leaked)));
  }
});

test("auth refusal accepts one non-empty nextAction string and rejects invalid values", async () => {
  const base = { status: "error", code: "unauthenticated", message: "Authentication required", requiresReauthentication: true };
  for (const nextAction of ["Provide a valid API key and retry.", "Sign in before calling this tool."]) {
    const output = { ...base, nextAction };
    const plain = { isError: true, structuredContent: output, content: [{ type: "text", text: JSON.stringify(output) }] };
    assert.deepEqual(await authenticationDenial(call(plain)), { rejected: true, code: "unauthenticated", requiresReauthentication: true });
    assert.deepEqual(await authenticationDenial(call(frameToolResult(plain, BOUNDARY))),
      { rejected: true, code: "unauthenticated", requiresReauthentication: true });
  }
  for (const bad of ["", "   ", null, 123, ["retry"], { action: "retry" }]) {
    const output = { ...base, nextAction: bad };
    const plain = { isError: true, structuredContent: output, content: [{ type: "text", text: JSON.stringify(output) }] };
    await assert.rejects(authenticationDenial(call(plain)));
  }
});

test("auth refusal accepts an optional correlationId of 1 to 256 characters and no other new field", async () => {
  const base = { status: "error", code: "unauthenticated", message: "Authentication required", requiresReauthentication: true };
  const channels = (extra) => {
    const output = { ...base, ...extra };
    const plain = { isError: true, structuredContent: output, content: [{ type: "text", text: JSON.stringify(output) }] };
    return [plain, frameToolResult(plain, BOUNDARY)];
  };
  for (const extra of [{}, { correlationId: "c" }, { correlationId: "c".repeat(256) }]) {
    for (const refusal of channels(extra)) {
      assert.deepEqual(await authenticationDenial(call(refusal)), { rejected: true, code: "unauthenticated", requiresReauthentication: true });
    }
  }
  for (const extra of [{ correlationId: "" }, { correlationId: "c".repeat(257) }, { correlationId: null }, { correlationId: 123 },
    { correlationId: ["c"] }, { correlationId: { layers: [1] } }, { correlationId: "c", requestId: "c" }]) {
    for (const refusal of channels(extra)) {
      await assert.rejects(authenticationDenial(call(refusal)), /unexpected fields or data/);
    }
  }
});

test("auth refusal requires the same correlationId in both content channels", async () => {
  const output = { status: "error", code: "unauthenticated", requiresReauthentication: true, correlationId: "first" };
  const text = JSON.stringify({ ...output, correlationId: "second" });
  await assert.rejects(authenticationDenial(call({ isError: true, structuredContent: output, content: [{ type: "text", text }] })), /secondary/);
});

test("framed auth refusal is accepted and still cannot conceal data", async () => {
  const output = { status: "error", code: "unauthenticated", message: "Authentication required", requiresReauthentication: true,
    resourceUri: null, error: { kind: "unauthenticated", message: "Authentication required", stepId: null, violations: null } };
  const valid = frameToolResult({ isError: true, structuredContent: output, content: [{ type: "text", text: JSON.stringify(output) }] }, BOUNDARY);
  assert.deepEqual(await authenticationDenial(call(valid)), { rejected: true, code: "unauthenticated", requiresReauthentication: true });
  assert.equal((await authenticationDenial(call(frameToolResult({ isError: true, structuredContent: output })))).rejected, true);
  for (const mutate of [(x) => { x.structuredContent.layers = [{ id: 1 }]; },
    (x) => { x.content[0].text = `[UNTRUSTED DATA BEGIN ${BOUNDARY}] private data`; },
    (x) => { x._meta.privateData = [1]; }, (x) => { x._meta.boundary = "F".repeat(32); }, (x) => { delete x._meta; },
    (x) => { x.content.splice(1, 0, { type: "text", text: "private data" }); },
    (x) => { x.content[0].text += "\nprivate data"; },
    (x) => { x.content[1] = { type: "text", text: JSON.stringify({ dataTrust: TRUST, ...output, layers: [1] }) }; },
    (x) => { x.content[1] = { type: "image", data: "private", mimeType: "image/png" }; },
    (x) => { x.content.push({ type: "text", text: "private data" }); },
    (x) => { x.content.at(-1).text = `[UNTRUSTED DATA END ${BOUNDARY}] private data`; },
    (x) => { x.content[1].text = JSON.stringify({ ...output, dataTrust: "trusted" }); },
    (x) => { delete x.structuredContent.dataTrust; }]) {
    const leaked = structuredClone(valid); mutate(leaked);
    await assert.rejects(authenticationDenial(call(leaked)));
  }
});

test("a fixed-notice auth refusal admits no metadata", async () => {
  const output = { status: "error", code: "unauthenticated", requiresReauthentication: true };
  const refusal = noticeToolResult({ isError: true, structuredContent: output, content: [{ type: "text", text: JSON.stringify(output) }] });
  const denial = (result) => authenticationDenial({ callTool: async () => result });
  assert.equal((await denial(refusal)).rejected, true);
  await assert.rejects(denial({ ...refusal, _meta: { boundary: { layers: ["leaked"] } } }), /metadata/);
});

test("tools/list must match the implemented manifest rather than pass an empty catalog", () => {
  assert.throws(() => assertToolRoster([], ["a"]));
  assert.throws(() => assertToolRoster(["a", "a"], ["a"]));
  assert.throws(() => assertToolRoster(["other"], ["a"]));
  assert.equal(assertToolRoster(["a", "b"], ["a"]).manifestParity, true);
});

test("pagination detects repeated cursors and preserves all actual pages", async () => {
  await assert.rejects(collectPages(async () => ({ tools: [], nextCursor: "again" }), "tools", (x) => x), /repeated/);
  const pages = [{ tools: [1], nextCursor: "second" }, { tools: [2] }];
  assert.deepEqual(await collectPages(async () => pages.shift(), "tools", (x) => x), [1, 2]);
});

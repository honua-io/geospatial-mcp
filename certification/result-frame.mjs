// A server may enclose tool data between an opening notice block and a closing marker block. Both carry one
// per-response boundary, which _meta repeats beside the dataTrust marker. A result with no part of that layout
// is read as it stands; a result with only some of it is refused.
export const DATA_TRUST = "untrusted_external_data";

const OPENING = "[UNTRUSTED DATA BEGIN ";
const CLOSING = "[UNTRUSTED DATA END ";
const BOUNDARY = /^[0-9A-Fa-f]{32,}$/;

const object = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const require = (condition, message) => { if (!condition) throw new Error(message); };
const markerText = (block, prefix) => object(block) && block.type === "text" && typeof block.text === "string"
  && block.text.startsWith(prefix);
const onlyText = (block) => Object.keys(block).every((key) => ["type", "text"].includes(key));

function withoutTrustMarker(value) {
  if (!object(value) || value.dataTrust !== DATA_TRUST) return value;
  const { dataTrust: _marker, ...data } = value;
  return data;
}

function isFramed(result) {
  const meta = result._meta;
  const content = Array.isArray(result.content) ? result.content : [];
  return (object(meta) && (Object.hasOwn(meta, "dataTrust") || Object.hasOwn(meta, "boundary")))
    || markerText(content[0], OPENING) || markerText(content.at(-1), CLOSING);
}

export function unframeToolResult(result) {
  require(object(result), "malformed MCP tool result");
  if (!isFramed(result)) {
    return { framed: false, structuredContent: result.structuredContent, content: result.content, parse: JSON.parse };
  }
  const { _meta: meta, content, structuredContent } = result;
  require(object(meta) && meta.dataTrust === DATA_TRUST && typeof meta.boundary === "string" && BOUNDARY.test(meta.boundary),
    "framed tool result has no valid trust metadata");
  const opening = `${OPENING}${meta.boundary}]`;
  const closing = `${CLOSING}${meta.boundary}]`;
  require(Array.isArray(content) && content.length >= 2, "framed tool result has no notice and closing marker");
  const first = content[0];
  const last = content.at(-1);
  require(markerText(first, opening) && onlyText(first), "framed tool result does not open with its boundary notice");
  require(markerText(last, closing) && last.text === closing && onlyText(last),
    "framed tool result does not close with its boundary marker");
  const summaryStart = first.text.indexOf("\n");
  const data = [...(summaryStart < 0 ? [] : [{ type: "text", text: first.text.slice(summaryStart + 1) }]), ...content.slice(1, -1)];
  require(data.every((block) => object(block) && !(typeof block.text === "string" && block.text.includes(meta.boundary))),
    "framed tool data repeats the response boundary");
  if (structuredContent !== undefined) {
    require(!object(structuredContent) || structuredContent.dataTrust === DATA_TRUST,
      "framed structured output is missing its trust marker");
  }
  return { framed: true, structuredContent: withoutTrustMarker(structuredContent), content: data,
    parse: (text) => withoutTrustMarker(JSON.parse(text)) };
}

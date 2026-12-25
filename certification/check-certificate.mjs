#!/usr/bin/env node
import { readFileSync } from "node:fs";
import { reviewCertificate } from "./certificate-review.mjs";

function main([path, executedTier]) {
  let fragment;
  try { fragment = JSON.parse(readFileSync(path, "utf8")); }
  catch (error) {
    console.log(`::error title=MCP certificate missing or unreadable::${error.message}`);
    return 1;
  }
  const { unproven, deferred } = reviewCertificate(fragment, executedTier);
  for (const row of unproven) console.log(`::error title=MCP certificate incomplete::${row}`);
  if (deferred.length) {
    console.log(`::warning title=No MCP certificate::${deferred.length} rows need a higher tier than '${executedTier}'. This run certifies nothing.`);
  }
  return unproven.length ? 1 : 0;
}

process.exitCode = main(process.argv.slice(2));

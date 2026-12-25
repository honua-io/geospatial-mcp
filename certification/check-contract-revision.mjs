#!/usr/bin/env node
import { fileURLToPath } from "node:url";
import { contractRevisionProblems } from "./contract-revision.mjs";
import { CORPUS_SHA } from "./requirements.mjs";

const problems = contractRevisionProblems(CORPUS_SHA, fileURLToPath(new URL("..", import.meta.url)));
for (const problem of problems) console.log(`::error title=Receipts name another contract revision::${problem}`);
if (problems.length) process.exitCode = 1;

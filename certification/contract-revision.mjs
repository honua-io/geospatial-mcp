import { execFileSync } from "node:child_process";

const CONTRACT_FOLDERS = ["spec", "conformance"];

/** Receipts name `revision` as the contract and corpus they certify, so its folders must equal the tested ones. */
export function contractRevisionProblems(revision, repositoryRoot) {
  const tree = (commit, folder) => execFileSync("git", ["rev-parse", "--verify", "--end-of-options", `${commit}:${folder}`],
    { cwd: repositoryRoot, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }).trim();
  return CONTRACT_FOLDERS.flatMap((folder) => {
    try {
      const [named, tested] = [tree(revision, folder), tree("HEAD", folder)];
      return named === tested ? [] : [`${folder}/ is ${tested} in this run, but receipts name ${revision}, where it is ${named}`];
    } catch (error) {
      return [`${folder}/ cannot be compared with ${revision}: ${String(error.stderr || error.message).trim()}`];
    }
  });
}

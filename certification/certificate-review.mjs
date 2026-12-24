import { CLIENTS, OPERATIONS } from "./requirements.mjs";

const TIERS = ["pr", "nightly", "release"];
const isProven = (row) => row.result === "pass" && row.evidence_receipt?.result === "pass";

export function operationScopeComplete(observations) {
  return observations.length > 0 && observations.every(isProven);
}

/** Splits the rows without proof into those this run had to prove and those a higher tier has to prove. */
export function reviewCertificate(fragment, executedTier) {
  const observations = fragment?.observations;
  if (fragment?.schema !== "honua.protocol-certification-fragment/v1" || !Array.isArray(observations)) {
    return { unproven: ["the file is not a certification fragment"], deferred: [] };
  }
  if (!TIERS.includes(executedTier)) return { unproven: [`unknown certification tier '${executedTier}'`], deferred: [] };
  const unproven = [];
  const deferred = [];
  for (const row of observations.filter((observation) => !isProven(observation))) {
    const isDeferred = row.result === "skip" && TIERS.indexOf(row.required_tier) > TIERS.indexOf(executedTier);
    (isDeferred ? deferred : unproven).push(
      `${row.canonical_client} ${row.operation}: ${row.result} (${row.skip_reason ?? "no passing receipt"})`);
  }
  for (const { canonicalClient } of Object.values(CLIENTS)) {
    for (const [, operation] of OPERATIONS) {
      const count = observations.filter((row) => row.canonical_client === canonicalClient && row.operation === operation).length;
      if (count !== 1) unproven.push(`${canonicalClient} ${operation}: ${count} rows instead of 1`);
    }
  }
  if (!unproven.length && !deferred.length && fragment.operation_scope?.complete !== true) {
    unproven.push("operation_scope.complete is not true");
  }
  return { unproven, deferred };
}

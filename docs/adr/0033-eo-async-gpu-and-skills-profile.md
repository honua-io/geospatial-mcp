# ADR-0033: Earth Observation Async GPU Packs and Portable Skills Profile (`eo-gpu`)

## Status

Proposed (2026-12-10). Standalone additive standard decision defining the optional
`eo-gpu` conformance profile. Planned as a backward-compatible **MINOR**
(`SPEC_VERSION 1.1`) addition: no `base`-, `mutation`-, `analysis`-, or
`interactivity`-conformant server or client is broken.

## Context

Foundation-model Earth Observation (EO) workloads — such as pre/post Sentinel-2
change detection, wildfire burn-scar mapping, flood inundation segmentation, and
NVIDIA GeoNeMo embedding inference — share operational traits that differ from
in-memory vector geoprocessing:

1. **Release-pinned GPU execution:** Jobs run inside digest-pinned container
   images on scale-to-zero GPU queues (e.g., AWS Batch Managed EC2 GPU Spot).
   Compute sizing (`gpuCount`, `vcpus`, `memoryMib`, `maxTimeoutSeconds`) is an
   operator/release invariant, never a caller-controlled override.
2. **Pack-agnostic invocation:** Minting bespoke MCP tool names per EO model
   pack bloats LLM tool tables and couples clients to a single catalog. A single
   generic `start_process` verb driven by the server's process catalog and
   immutable `skill://` guidance scales cleanly to dozens of domain packs while
   preserving `execute_plan` for multi-step DAGs.
3. **Bounded STAC scene discovery:** Agents need read-only, host-allowlisted
   STAC search (`search_stac_catalog`) to verify exact scene identifiers,
   acquisition dates, and cloud cover before invoking a GPU run.
4. **Hard cost ceilings & server-stamped provenance:** Admission must bound
   area-of-interest size, estimated tile count, STAC host allowlists, and
   per-tenant GPU concurrency uniformly across MCP, OGC API Processes, and
   GeoServices `GPServer`. Provenance (`releaseLockDigest`,
   `runtimeImageDigest`, `weightsSha256`) must be stamped by the server from the
   active release lock rather than trusted from self-reported worker output.

## Decision

Introduce an optional **`eo-gpu`** conformance profile comprising:

1. **`start_process` tool** (reference name: `honua_start_process`,
   input schema: `spec/schemas/tools/start_process.schema.json`,
   result schema: `spec/schemas/tools/start_process.result.schema.json`):
   - Inputs: `{ processId, inputs, idempotencyKey? }` (`additionalProperties: false`).
   - **No `resourceHints` argument:** GPU count, vCPU/memory, and timeout ceiling
     are fixed/clamped by the server's active release lock.
   - Returns the canonical `ExecutionJob` handle plus deterministic estimation
     metadata (`estimatedTiles`, `estimatedGpuMinutes`) and supports a structured
     `HeavyOperationConfirmation` proposal receipt when an operator threshold is
     exceeded (also previewable via `dry_run_plan.result.schema.json`).
   - Reuses existing `cancel_job` and job result resources (`honua://jobs/{job_id}/results`,
     the reference job-keyed projection alongside the normative
     `honua://results/{result_package_id}/provenance` URI) and promotes outputs to
     published layers strictly through `publish_result` (approval-gated
     `ServicePublish` proposal).
2. **`search_stac_catalog` tool** (reference name: `honua_search_stac`,
   input schema: `spec/schemas/tools/search_stac_catalog.schema.json`,
   result schema: `spec/schemas/tools/search_stac_catalog.result.schema.json`):
   - Read-only, bounded (`limit <= 20`) STAC item discovery over internal and
     operator-allowlisted external STAC endpoints (never arbitrary caller URLs),
     returning `id`, `collection`, `datetime`, `cloudCover`, `selfHref`, `bbox`,
     and `assetKeys`.
3. **Server-stamped provenance fields** (additive on
   `spec/schemas/resources/provenance.schema.json`):
   - Optional `releaseLockDigest`, `runtimeImageDigest`, `weightsSha256`, and
     `computeDevice` properties stamped from the admitted release binding, with
     `sources[].sourceId` aligned to upstream `McpProvenanceSource`.
4. **Immutable portable skills (`skill://{name}/SKILL.md`):**
   - Domain EO skills live in `skills/catalog.json` (Apache-2.0) and are served
     by reference implementations strictly as immutable release-embedded
     `skill://` resources — never mutable operator-uploaded text.

## Consequences

- **Additive compatibility:** Existing `base`, `mutation`, `analysis`, and
  `interactivity` manifests and clients remain valid with zero changes.
- **Cost & security posture:** Removing `resourceHints` and enforcing host
  allowlists + AOI/tile caps at admission prevents runaway GPU spend and SSRF
  uniformly across MCP, OGC API Processes, and GeoServices `GPServer`.
- **Single skills delivery contract:** Reference servers reuse their existing
  immutable `skill://` resource handler rather than introducing a parallel
  mutable skill registry.

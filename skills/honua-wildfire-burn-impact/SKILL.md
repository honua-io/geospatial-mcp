---
name: honua-wildfire-burn-impact
description: "Use when an agent must discover pre/post satellite imagery, estimate compute bounds, dispatch an async wildfire burn-impact GPU pack, interpret uncertainty flags, or prepare verified burn-impact artifacts for governed publication."
---

# Wildfire Burn Impact Analysis (EO GPU Pack)

Run Earth Observation wildfire burn-scar and parcel-impact analysis using
release-pinned GPU packs with verified STAC inputs, bounded compute budgets,
honest resolution caveats, and human-approved publication.

## 1. Verify pre-fire and post-fire imagery first

1. Discover candidate scenes using `search_stac_catalog` (or `list_layers` when
   local rasters are already registered) with an explicit WGS84 `bbox`,
   `datetime` interval, `collections: ["sentinel-2-l2a"]`, optional
   `maxCloudCover` (0..100) and allowlisted `catalogId`, and `limit <= 20`.
2. Inspect returned `id`, `collection`, `datetime`, `cloudCover`, `bbox`,
   `assetKeys`, and allowlisted `selfHref` URLs before selecting the pre-event
   and post-event pair.
3. Prefer cloud-free acquisitions (`cloudCover < 15`) from the same sensor and
   processing baseline. If `cloudCover` exceeds 12% over the AOI, disclose the
   uncertainty warning upfront rather than hiding obscured areas.

## 2. Bound the area of interest and estimate compute

1. Keep `aoi_geojson` tightly scoped to the incident footprint so the job stays
   within server-enforced AOI and tile admission bounds.
2. Call `validate_plan` (and dry-run preview when advertised) before dispatching
   a multi-step workflow via `execute_plan`, or invoke `start_process`
   (fallback: `execute_plan`) with a deterministic `idempotencyKey` (for example
   `wildfire:<preId>:<postId>:<aoiHash>`) so retries reuse an existing GPU run
   instead of re-billing compute.
3. Inspect server-computed `estimatedTiles`, `estimatedGpuMinutes`, and
   `requiresHeavyOperationConfirmation` from dry-run / `start_process` output.
   When a heavy-operation confirmation proposal (`proposalId` / `proposalUri`)
   is returned, wait for human approval rather than retrying blindly.
4. Never pass `resourceHints` or attempt to override GPU count, vCPU, memory,
   or timeout ceiling; compute sizing is governed strictly by the active
   release lock.

## 3. Interpret outputs and resolution limits honestly

1. Inspect completed artifacts and server-stamped provenance
   (`sources[].sourceId`, `releaseLockDigest`, `runtimeImageDigest`,
   `weightsSha256`, `computeDevice`) on the job results resource
   (`honua://jobs/{job_id}/results`, or `honua://results/{result_package_id}/provenance`
   where served).
2. Preserve `sliver_edge_flag` and cloud uncertainty fields verbatim when
   summarizing parcel or building impacts.
3. Remember that 10 m Sentinel-2 pixels detect parcel- and neighborhood-scale
   burn change; never claim 10 m imagery grades individual roof damage without
   sub-meter post-event confirmation.

## 4. Promote outputs only through governed publication

1. Verified job artifacts remain staged until promoted.
2. When the user asks to publish a completed result layer, call
   `publish_result` with the terminal job's `sourceId` so the server files a
   human-approved publication proposal rather than mutating published layers
   silently.

## Anti-patterns

- **Guessing STAC item URLs or dates** instead of verifying real metadata
  (`id`, `datetime`, `cloudCover`, `selfHref`) with `search_stac_catalog`.
- **Passing `resourceHints`** or attempting to override release-governed GPU
  compute sizing on `start_process`.
- **Submitting unkeyed retries** without an `idempotencyKey`, risking duplicate
  GPU runs and wasted spend.
- **Overclaiming spatial precision** by presenting 10 m Sentinel-2 parcel
  intersections as confirmed structure-by-structure roof inspections or omitting
  `sliver_edge_flag` / cloud warnings.
- **Bypassing publication governance** or telling the user an unapproved job
  artifact is already live as a public published layer.

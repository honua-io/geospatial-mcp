---
name: geonemo-postfire-triage
description: "Use when an agent must triage structure-level wildfire damage after an incident by choosing commercial-safe post-event imagery, previewing and dispatching a GeoNeMo foundation-model triage pack, and reporting conformal destroyed/intact/human-review buckets with honest imagery-lag and sensor caveats."
---

# GeoNeMo Post-Fire Structure Triage

Rank structures inside a fire perimeter as likely destroyed, likely intact, or
needing human review, using the sensor cascade that held up in blind
cross-fire tests. The output is a triage queue for damage-inspection crews. It
does not replace a field inspection.

## 1. Pick imagery with the proven sensor cascade

Look for imagery in this order and stop at the first tier that covers the AOI:

1. **Immediate public-domain emergency-response aerial imagery** (for example
   NOAA NGS Emergency Response Imagery, 6.2–7.5 cm GSD, flown within days of
   containment). In blind tests, a model trained on one urban-WUI fire and
   scored on the other scored AUC `0.9966` and `0.9973`. Spatial CV on the
   training fire reached `0.9978`. About 90% of structures were auto-triaged
   at 99.4–99.5% singleton accuracy.
2. **Sentinel-2 L2A (10 m) pre/post change with GeoNeMo Clay embeddings.** Use
   this tier when no immediate aerial imagery exists. Blind AUC on held-out
   fires was `0.94–0.98` (`0.93` on the hardest dense-urban fire). It matched
   or beat dNBR on every fire, by up to +0.06 AUC.
3. Report **dNBR alone** only as a labelled baseline. It is never a triage
   output.

Discover scenes with `search_stac_catalog`, using an explicit WGS84 `bbox`, a
`datetime` interval, `collections`, `maxCloudCover`, an allowlisted
`catalogId`, and `limit <= 20`. When the `eo-gpu` profile is not advertised,
use `list_layers`. Before you pick a scene, verify its `id`, `datetime`,
`cloudCover` and allowlisted `selfHref`.

## 2. Enforce the source guardrails

- **Commercial-safe licenses only.** Use only public-domain, CC0, CC BY,
  Apache-2.0, MIT or OpenMDW sources. Refuse any `CC-BY-NC-*` or other
  non-commercial imagery, including popular open-data disaster programs and
  community aerial mosaics published under non-commercial terms. Name the
  license that blocked the source.
- **Never trust raw zero-shot embeddings alone.** Zero-shot Clay on 0.6 m
  aerial imagery scored AUC `0.82`, below dNBR at `0.92` on the same fire.
  Use only the supervised, calibrated triage head that the pack release
  declares.
- **Skip Sentinel-1 C-band SAR under heavy tree canopy.** Under the dense
  coastal redwood canopy where it was tested, it scored AUC `0.54` and added
  no value to the fusion. Do not request it as a cloud-cover fallback under
  heavy canopy.
- **Disclose imagery capture lag.** Report the post-event acquisition date
  and the days since containment. Imagery taken many months later, such as a
  routine aerial survey flown about two years later, mixes rebuilding and
  debris removal into the signal. In one test, almost half of an apparent
  lift came from 21-month-late imagery. Label such a run "hindsight" and never
  present it as immediate triage.
- **Use damage-inspection points only as labels or masks.** Point-level
  damage-inspection records (for example CAL FIRE DINS) are the target. Never
  feed their field-only attributes back in as model inputs.

## 3. Preview before you dispatch

1. Keep `aoi_geojson` tight to the burned perimeter plus a small buffer.
2. Run the `dry_run_plan` preview before any GPU dispatch. It takes the
   `validate_plan` partial-plan input. Read `estimatedTiles`, `estimatedGpuMinutes`,
   `requiresHeavyOperationConfirmation`, `selectedRuntime` and
   `routingReason`.
3. Check that the foundation-model pack routes to a native-BF16 runtime
   profile (`gpu-nvidia-heavy`). If the preview shows a profile without
   native BF16, stop and report the mismatch. Do not retry with overrides.
4. Dispatch with `start_process`, or with `execute_plan` when `eo-gpu` is not
   advertised. Pass a deterministic `idempotencyKey` such as
   `postfire:<incident>:<postSceneId>:<aoiHash>`. Never pass `resourceHints`,
   and never pass inputs that the process catalog does not declare. If you get
   a `proposalId`, wait for human approval. Use `cancel_job` for a run that
   targets the wrong scene.

## 4. Report conformal triage buckets

1. Present each structure as a **Mondrian (class-conditional) 90% conformal**
   bucket: `auto-destroyed`, `auto-intact` or `human-review`. Report the
   auto-triage rate and the singleton accuracy next to the bucket counts.
2. If the completed artifacts do not include calibrated conformal sets, say
   so. Route every structure to `human-review` and do not invent
   auto-triage claims.
3. Keep the server-stamped provenance verbatim: `sources[].sourceId`,
   `releaseLockDigest`, `runtimeImageDigest`, `weightsSha256` and
   `computeDevice`. Also keep the imagery tier used and the capture-lag
   statement.
4. Promote a verified triage Layer only through `publish_result` with the
   terminal job `sourceId`. That files a human-approved publication proposal.

## Anti-patterns

- **Using non-commercial imagery** (`CC-BY-NC-*`) or any source with an
  unknown license, even for a "quick look".
- **Shipping raw zero-shot embedding similarity** as damage evidence, or
  falling back to Sentinel-1 C-band SAR under heavy canopy.
- **Hiding imagery lag**, which presents months-late hindsight imagery as
  immediate post-event triage.
- **Skipping the dry-run preview**, passing `resourceHints`, or dispatching
  without an `idempotencyKey`.
- **Collapsing conformal sets** into a single confident label, dropping the
  `human-review` bucket, or treating triage output as a completed field
  inspection.
- **Claiming a job ran or a Layer was published** when the tool results do not
  show it.

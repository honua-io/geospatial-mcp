---
name: gpu-raster-and-lidar-ops
description: "Use when an agent must decide whether a raster, terrain, LiDAR or foundation-model workload belongs on CPU, a warm GPU, or a cold scale-to-zero GPU queue, preview its cost, and avoid the known remote-COG, NetCDF and precision traps that stall or silently corrupt GPU jobs."
---

# Cost-Aware GPU Raster and LiDAR Operations

Send each raster or point-cloud workload to the cheapest runtime that finishes
it correctly. Catch the I/O and precision failures that burned GPU spend
during live runs before you dispatch. Runtime selection is the server's job.
Your job is to choose the right process and size of work, preview it, and
refuse runs whose routing or inputs are wrong.

## 1. Size the work before you pick GPU

GPU only pays for itself once the raster is large enough to cover start-up.
Compare `estimatedDurationSeconds`, `selectedRuntime` and `routingReason` from
the dry-run preview against these measured break-even points:

| Situation | GPU starts paying off | Clearly GPU | Why |
| --- | --- | --- | --- |
| Warm GPU pool online | about 10 MP | 100 MP or more | A 67 MP hillshade ran in 3.5 s on GPU and 5.0 s on CPU, so CUDA compute is cheap |
| Cold scale-to-zero spot queue | about 300 MP | about 4 GP | About 418 s of start-up (269 s capacity allocation plus 150 s boot and image pull) comes before the first kernel runs |

- On a cold queue, keep small rasters (tens of MP) on CPU, or batch many
  small tiles into one job, so they don't pay the start-up cost.
- Expect I/O, not compute, to dominate. CPU DEFLATE decode and encode took
  **95.6%** of end-to-end time at 67 MP. Prefer processes that stage
  uncompressed tiles and use multi-threaded encoding.
- Keep single-threaded CPU post-processing off the GPU: bootstrap statistics,
  compressed archiving and image rendering. Split the work into a GPU extract
  step and a CPU post-process step, connected through `execute_plan`.

## 2. Route BF16 foundation-model packs to native-BF16 hardware

- Packs that declare `requires_bf16` must resolve to the native-BF16, 24 GB
  runtime profile `gpu-nvidia-heavy`. This covers Clay, DOFA, and Earth-2
  diffusion models.
- Never accept a run placed on a 16 GB GPU without native BF16. On
  Turing-generation hardware, Clay encoding ran **19.9× slower** (3.0 chips/s
  versus 59.6).
- Reserve the standard GPU profile for FP32 raster kernels such as hillshade,
  slope and viewshed.
- If the preview shows a BF16 pack on a non-BF16 profile, stop and report it.
  Never try to fix placement with `resourceHints`.

## 3. Build LiDAR height-above-ground correctly

1. Use pre-rendered height-above-ground (HAG) tiles only where they actually
   cover the AOI. One public HAG collection stops partway across a county and
   had zero tiles over a fire area.
2. When tiles are missing, use a streaming **3DEP COPC to HAG** process. It
   reads the octree, triangulates ASPRS class-2 ground points with a Delaunay
   TIN, and grids the result to 2 m. 105 COPC tiles gridded in 77 s.
3. Apply the same pre-event GPS-time and LANDFIRE NoData-backfill rules as the
   `geonemo-prefire-wui-risk` skill before any change or risk analysis.

## 4. Require the I/O invariants that prevent silent failures

When you author, review or debug a process, require these invariants. Report
any process that lacks them, and never pass them as undeclared `inputs`.

- **NetCDF grids:** set `GDAL_NETCDF_BOTTOMUP="NO"` and check that coordinates
  are monotonic. The default flipped the latitude and longitude arrays without
  flipping the data, which matched every structure to a north-south mirrored
  cell (`r = −0.22`).
- **Remote COGs:** set `GDAL_HTTP_TIMEOUT=45`, `GDAL_HTTP_MAX_RETRY=3`,
  `GDAL_HTTP_RETRY_DELAY=2` and `GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR`.
  Clip read windows to the raster with `win.intersection(...)`; never make
  boundless reads with negative offsets. Without these, four GPU jobs hung
  until they were terminated.
- If a job shows no progress for well over its expected time, call
  `cancel_job` rather than waiting out the attempt timeout.

## 5. Preview, then dispatch

1. Find processes with `list_capabilities`. Verify raster inputs with
   `list_layers`, or with `search_stac_catalog` using an explicit `bbox`,
   `datetime` and `limit <= 20`.
2. Always run the `dry_run_plan` preview before any GPU job. It takes the
   `validate_plan` input. Read
   `estimatedTiles`, `estimatedGpuMinutes` and
   `requiresHeavyOperationConfirmation`.
3. Dispatch with `start_process`, or `execute_plan` as the fallback, with a
   deterministic `idempotencyKey`. Wait for approval when a `proposalId` comes
   back.

## Anti-patterns

- **Sending a small raster to a cold GPU queue**, where it pays the
  multi-minute start-up for a few seconds of compute.
- **Accepting a BF16 foundation-model pack** placed on non-BF16 GPUs, or
  "fixing" placement with `resourceHints`.
- **Using HAG tiles that don't cover the AOI**, or using LiDAR without the
  pre-event GPS-time check.
- **Reading NetCDF with the default bottom-up flip**, or reading remote COGs
  without HTTP timeouts and clipped windows.
- **Burning GPU minutes** on single-threaded CPU post-processing.
- **Dispatching without a dry-run preview**, or claiming a job ran without
  tool evidence.

---
name: wrf-sfire-bridge
description: "Use when an agent must bring coupled fire-atmosphere model output (OpenWFM WRF-SFIRE wrfout NetCDF) into governed geospatial analysis by trimming the fire-mesh stagger, extracting fire arrival time, heat flux, fuel moisture and smoke tracer fields, aligning NetCDF grids, and computing deduplicated structure and evacuation-corridor exposure."
---

# WRF-SFIRE Output Bridge

Convert OpenWFM WRF-SFIRE `wrfout` NetCDF output into arrival-time isochrones,
fire-behavior rasters, and exposure counts that hold up under local scrutiny.
This skill reads and joins model output. It does not run fire-spread physics
and never claims to.

## 1. Label the run honestly

- Record whether the file comes from a **coupled live `wrfout_d01` physics
  run** or from a **synthetic schema benchmark**: observed perimeters encoded
  into the `wrfout` schema, with constant winds and synthetic `FGRNHFX` or
  `tr17_1`. The synthetic path proves parser and schema interoperability
  only. Mark it synthetic in every output and never describe its isochrones as
  simulated fire behavior.
- So far the bridge has been validated only on synthetic schema files.
  Disclose this until a live coupled run has been parsed and checked against
  observed progression.

## 2. Trim the fire-mesh stagger padding

The fire subgrid (`FXLAT`/`FXLONG` on `south_north_subgrid` ×
`west_east_subgrid`) carries one atmospheric cell of stagger padding,
multiplied by the refinement ratio:

- Keep `fm - fm // (m + 1)` cells per axis, where `fm` is the subgrid length
  and `m` is the atmospheric mass-grid length on that axis.
- Assert that `fm // (m + 1)` equals `sr_x` (or `sr_y`). For example, with
  `sr_x = sr_y = 10`, a `250 × 230` subgrid trims to `240 × 220`.
- If the assertion fails, stop. A mis-trimmed mesh shifts every fire field
  relative to the terrain.

## 3. Extract fields with their real meaning

| Field | Meaning | Handling |
| --- | --- | --- |
| `TIGN_G` | Ground fire arrival time, in seconds since simulation start | Mask unburned cells (arrival after the output time, or a sentinel value). Derive isochrones such as 0–48 h from the model start time, never from wall-clock time |
| `FGRNHFX` | Ground heat flux (W/m²) | Report intensity as heat flux. Don't relabel it as severity |
| `FMC_G` | Fire-mesh fuel moisture content | Compare with independent dead-fuel moisture products only after grid alignment |
| `tr17_1` | Smoke tracer, present only when the tracer option was enabled | Treat it as optional. Its absence is not zero smoke |
| `U10`/`V10` | Fire-coupled 10 m winds, grid-relative | Rotate to earth-relative with `COSALPHA`/`SINALPHA` before you report direction |

## 4. Align NetCDF-3 and NetCDF-4 grids

- Classic `wrfout` files are NetCDF-3. Many fuel-moisture and reanalysis
  products are NetCDF-4.
- Georeference from the explicit coordinate arrays (`XLAT`/`XLONG`,
  `FXLAT`/`FXLONG`) and the Lambert Conformal Conic attributes (`MAP_PROJ`,
  `TRUELAT1`, `TRUELAT2`, `STAND_LON`, `DX`, `DY`). Never rely on implied
  geotransforms.
- Read with `GDAL_NETCDF_BOTTOMUP="NO"` and assert that coordinates are
  monotonic. The default flip has silently mirrored data north to south
  before.

## 5. Compute exposure without double counting

1. Count structures with `query_features` against the structure Layer,
   bounded by isochrone polygons. Use `returnCountOnly` first, then page.
2. **Deduplicate corridor polylines before you measure length.** Public road
   centerlines store route aliases as separate overlapping geometries (a named
   highway and its state-route number, for example). Naive sums inflated
   burned-corridor length by **1.39×–1.72×**. One highway was reported as
   53 km burned when the entire route is 28 km long.
   - Per corridor, `unary_union` the segments.
   - Collapse near-parallel aliases within `<= 2 m`.
   - Measure in a metric projected CRS (for example the local UTM zone).
3. Run joins as an analysis plan: `validate_plan` (including dry-run checks),
   then `execute_plan` with an `idempotencyKey`. Use `start_process` when the
   bridge is a catalogued process (discover it with `list_capabilities`).
   Never pass `resourceHints`.
4. Publish exposure Layers only through `publish_result` with the job
   `sourceId`. Carry the synthetic-or-live label and the provenance verbatim.

## Anti-patterns

- **Presenting a synthetic schema benchmark** as a coupled WRF-SFIRE physics
  forecast.
- **Skipping the stagger trim**, or trimming without asserting the refinement
  ratio.
- **Treating unburned `TIGN_G` sentinels as arrival times**, or reading
  isochrones against wall-clock time.
- **Summing raw route-alias polylines**, which double-counts evacuation
  corridor length.
- **Relying on implied NetCDF geotransforms** or the default bottom-up flip.
- **Claiming a run, join or publication occurred** without tool evidence.

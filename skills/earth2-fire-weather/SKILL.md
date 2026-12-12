---
name: earth2-fire-weather
description: "Use when an agent must produce or interpret km-scale fire-weather forecasts (wind, temperature, humidity, fire-weather indices) by downscaling operational global forecasts with an Earth-2 generative model, correct station-level winds in complex terrain, and flag where coupled fire-atmosphere modelling is required."
---

# Earth-2 Fire-Weather Downscaling

Turn an operational global forecast into a km-scale fire-weather ensemble,
then correct it to the height and roughness of the stations that crews and
duty officers actually read. Every step below comes from runs that were
checked against held-out station observations and against a 3 km operational
regional model.

## 1. Use the stack that held up operationally

1. **Forcing.** Use the NOAA GFS 0.25° *operational forecast* (for example
   `f024`–`f060`). Use reanalysis only for hindcasts. A reanalysis-forced
   hindcast shows what is achievable, not what a forecast can deliver, so
   label it that way.
2. **Downscaler.** Run CorrDiff (the ERA5-to-HRRR variant) with
   `.with_region()` cropped to the incident domain. It runs on a 24 GB,
   native-BF16 runtime profile (`gpu-nvidia-heavy`), costs about **$0.33**,
   and takes roughly 18 minutes for a 3-hourly 24–60 h forecast with all 26
   GFS input variables mapped.
   Over the Los Angeles mountains and basin it cut T2m error by 60%, RH by 20%
   and wind by 10%. It raised the hit rate for winds at or above 15 m/s from
   0% (GFS) to 61% (ensemble mean) and 88% (p90). Forecast lead added only
   +0.27 m/s RMSE over the 00 h analysis.
3. **Do not use StormCast-CONUS for extreme fire winds.** Its p90 hit rate for
   extreme winds was `2.5%`.
4. **Do not request FourCastNet 3 on 24 GB GPUs.** It needs an 80 GB
   accelerator, and it does not output the surface pressure (`sp`) that
   CorrDiff conditioning requires.
5. **State the training-window caveat.** For events inside the downscaler's
   training era, skill can be optimistic. Prefer evidence from events after
   the training cutoff.

## 2. Correct winds before anyone reads them

1. **Rotate grid-relative winds to earth-relative.** Lambert Conformal Conic
   `(u10m, v10m)` from HRRR-grid models is grid-relative. Use the rotation that
   the grid metadata defines (WRF `COSALPHA`/`SINALPHA`, or the LCC cone
   constant and central meridian), then verify the sign. Rotation must shrink
   the direction bias against stations, never double it. Over Southern
   California, rotation cut direction bias from `+11.97°` to `+0.51°`.
2. **Apply the zero-parameter roughness correction for mountain stations.**
   Re-reference the 10 m model wind to the 6.1 m station mast with the
   logarithmic wind law, using LANDFIRE-derived roughness length `z0`:
   `u(6.1) = u(10) · ln(6.1 / z0) / ln(10 / z0)`.
   - On held-out Los Angeles stations, this cut RMSE by **30%** (6.26 to
     4.37 m/s), beating the raw 3 km operational regional model at 4.57 m/s.
   - Transferred untuned to a coastal-redwood station, it cut RMSE by 36%.
   - Fitted terrain-sheltering and residual models reached a **45–56%** cut
     on that transfer. Report them as fitted models with their station
     counts.
3. **QA-filter flatlined or stuck sensors before scoring.** Drop any station
   reporting a constant `0.0 mph` or another frozen value through a forecast
   wind event. One station read `0.0 mph` for 72 hours during an 86 mph gust
   event. Report which stations were excluded and why.

## 3. Flag terrain the downscaler cannot resolve

Flag steep downslope canyons with lee-side **hydraulic-jump** acceleration.
The signature is a large negative station-minus-ridge elevation difference
under strong cross-ridge flow. One station 279 m below the ridge measured an
86 mph gust. Monotonic sheltering corrections over-damp exactly these sites.
Recommend nested coupled fire-atmosphere modelling (see `wrf-sfire-bridge`)
or local observations. Never quote a single corrected number there.

## 4. Preview, dispatch and report

1. Find the fire-weather process with `list_capabilities`. Pull the station
   observations with `list_layers` and `query_features`, using explicit
   `bbox`, `outFields` and `limit`.
2. Run the `dry_run_plan` preview, which takes the `validate_plan` input.
   Check that `selectedRuntime` is a
   native-BF16 24 GB-class profile, and read `estimatedGpuMinutes`.
3. Dispatch with `start_process`, or `execute_plan` as the fallback, with an
   `idempotencyKey` keyed on forecast cycle, lead window and region. Never
   pass `resourceHints`. If the job fails out of memory or out of disk, report
   the failure. Do not resubmit with bigger sizing, because sizing is fixed by
   the release. Use `cancel_job` for a run on the wrong cycle.
4. Report the ensemble spread together with the mean. Disclose that CorrDiff
   slightly *overpredicts* sustained wind (about +1.2 m/s over land) relative
   to the 3 km model. Keep provenance verbatim, and publish only through
   `publish_result`.

## Anti-patterns

- **Running StormCast-CONUS for extreme fire winds**, or FourCastNet 3 on a
  24 GB GPU.
- **Publishing unrotated grid-relative winds**, or applying a rotation without
  checking its sign.
- **Scoring against flatlined stations**, or quoting raw 10 m model wind as
  the reading at a 6.1 m mast.
- **Presenting reanalysis-forced hindcast skill** as operational forecast
  skill, or skipping the training-window caveat.
- **Quoting a single corrected wind** in a flagged hydraulic-jump canyon.
- **Skipping the dry-run preview**, passing `resourceHints`, or claiming a
  forecast ran without job evidence.

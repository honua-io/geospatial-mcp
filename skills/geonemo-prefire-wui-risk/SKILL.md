---
name: geonemo-prefire-wui-risk
description: "Use when an agent must screen wildland-urban-interface communities for pre-fire structure-loss risk with leak-free pre-ignition imagery, LiDAR and footprints, foundation-model embeddings, and defensible-space canopy features, and must frame the result as cluster or community mitigation triage rather than parcel underwriting."
---

# GeoNeMo Pre-Fire WUI Community Risk Screening

Rank clusters of structures by relative pre-fire loss risk so that mitigation
crews, fuel-reduction programs and code outreach go where they matter most.
Every input must exist before ignition. The output is a community triage
ranking. It is never a parcel-level insurance or underwriting score.

## 1. Enforce the temporal cutoff on every input

1. Admit only inputs acquired strictly before ignition. The lab used
   `ignition − 1 day` for imagery and weather. Check each scene's acquisition
   `datetime` from `search_stac_catalog` (fallback `list_layers`), not the
   collection year. One aerial-survey collection labelled as the fire year
   contained three tiles flown a month after ignition.
2. **For 3DEP COPC LiDAR, check the point GPS timestamps, not the project
   name.** Over one fire, every project named for the fire year (for example
   `NoCAL_*_2018`) was flown 7 weeks to 5 months *after* ignition, and one project
   mixed pre-fire and post-fire flights. Reject any tile whose GPS-time range
   reaches past ignition. Also reject post-event acquisitions outright, such
   as projects named `*PostWildfire*`.
3. **Backfill missing LiDAR with LANDFIRE canopy height before you compute any
   spatial gradient or ring statistic.** Never encode NoData as `0 m`. In one
   fire, the 17% of structures without LiDAR sat where 65% of homes burned,
   compared with 24% elsewhere. The NoData flag alone scored AUC `0.63`, so
   it is pure geographic leakage. Never pass missingness flags to a model.

## 2. Ban leaking labels and features

- **Post-fire building footprints.** Footprint datasets published after a fire
  leave out destroyed homes. Nearest-neighbor spacing came out 38.6 m for
  destroyed homes and 12.9 m for surviving ones, which leaks the label. Use
  footprints whose vintage predates ignition, or the damage-inspection
  coordinates as the structure frame.
- **Asymmetric field-only inspection tags.** Inspectors fill in roof, siding,
  fence and vent fields mostly on destroyed structures (for example roof type
  on 88.6% of destroyed records and 6.0% of surviving ones). Never use them as
  features. Use year-built only in a complete-case single-residence check.
- **Season-leaking raw weather and fuel-moisture scalars.** Raw dead-fuel
  moisture separates fires perfectly by season (domain-classifier AUC `1.00`)
  and collapsed cross-fire transfer to AUC `0.48`.
- **30–65 m neighborhood canopy rings.** They had no effect or hurt
  (−0.013 AUC). Drop them.

## 3. Prefer the features that transferred across fires

1. **Fire-centered Clay embedding contrasts.** Use 768-d roof, ring and
   neighborhood cosine contrasts, centered per fire. The roof-fuel-versus-urban
   contrast kept a positive sign on all five fires and four biomes tested.
   Supervised 768-d Clay heads lifted six-fire leave-one-fire-out AUC from
   `0.62` to `0.64`, and minimum-fire AUC from `0.48` to `0.60`.
2. **10–30 m defensible-space canopy excess.** This is ring canopy minus the
   local 250 m background. It kept a positive sign across all five fires and
   four biomes tested.
3. Treat building density, topographic position and elevation as
   **regime-dependent**. Fifteen features flipped sign between wildland and
   urban-conflagration fires. Use fire-balanced (`1/N_fire`) pooling and
   within-fire rank normalization. When you have about 50 local labelled
   structures, add local calibration: it halved calibration error.

## 4. Preview, dispatch and frame honestly

1. Preview with `dry_run_plan`, which takes the `validate_plan` input. Read `estimatedTiles`,
   `estimatedGpuMinutes`, `requiresHeavyOperationConfirmation` and
   `selectedRuntime`.
2. Dispatch with `start_process`, or `execute_plan` as the fallback, with a
   deterministic `idempotencyKey`. Do not pass `resourceHints`. Pass only
   inputs the process catalog declares, including its pre-ignition cutoff
   input when one exists. Wait for approval when a `proposalId` comes back.
3. Report at **cluster or community scale**. Five-fire fire-balanced
   leave-one-fire-out AUC was `0.65` (minimum-fire `0.61`), and the
   within-neighborhood skill is lower. State both numbers. Never present the
   ranking as an individual-parcel underwriting or insurance score.
4. Surface the **density-stratified building-code threshold**, measured on
   five fires and about 20,000 single residences:
   - With `cnt_50m <= 2` neighbors within 50 m, homes built to the modern
     ignition-resistant code (California Chapter 7A, post-2008) were destroyed
     about **56–62%** less often (CMH OR `0.31`, `p < 1e-9`).
   - With `cnt_50m` of 3–5, the benefit fell to about 30%.
   - With `cnt_50m >= 6`, there was **no measurable protection**.
     Structure-to-structure radiant conflagration overwhelms single-parcel
     hardening, so recommend block-level fuel, spacing and ember measures
     instead.
5. Publish a verified ranking Layer only through `publish_result` with the job
   `sourceId`, and keep provenance and the cutoff statement verbatim.

## Anti-patterns

- **Trusting project names or collection years** instead of acquisition and
  COPC GPS timestamps. This admits post-ignition LiDAR or imagery.
- **Encoding LiDAR NoData as `0 m`**, or passing missingness flags into
  gradients or models.
- **Using post-fire footprints or field-only inspection tags** as features.
- **Feeding raw seasonal weather scalars or 30–65 m rings** into a cross-fire
  model.
- **Presenting a community ranking as parcel underwriting**, or promising
  that single-home hardening protects a dense block (`cnt_50m >= 6`).
- **Skipping the dry-run preview**, passing `resourceHints`, or claiming a run
  or publication occurred without tool evidence.

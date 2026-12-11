# Conformance and the Reference Implementation

**Status:** Draft
**Date:** 2026-06-23
**Scope:** How an implementation demonstrates conformance to the geospatial-mcp
standard, and which implementation is the reference.

This document is the entry point for conformance. The normative conformance
*strategy* — fixture layout, operator-workflow scenario model, pass/fail
rubric, and runtime-portability guidance — lives in
[`spec/conformance.md`](spec/conformance.md). This document adds the two pieces
that make the standard checkable from its own published artifacts today:

1. a **machine-readable conformance check** an implementer can run against the
   published [JSON Schemas](spec/schemas/README.md) and the vocabulary
   [`index.json`](spec/schemas/index.json), and
2. the named **reference implementation** that the standard tracks.

## Reference Implementation

[**Honua** (`honua-server`)](https://github.com/honua-io/honua-server) is the
reference implementation of the geospatial-mcp standard. Honua's `/mcp` surface
advertises the standard tool and resource vocabulary, and where the prose
intentionally leaves a concrete field spelling upstream-owned (`Map`,
`App`, `PublishedService`, `Deployment`), the published schemas adopt the
shape Honua emits and annotate it `x-honua-reference-shape` (see
[`spec/schemas/README.md`](spec/schemas/README.md)).

The reference surface is captured as a **conformance manifest** at
[`conformance/manifests/honua.manifest.json`](conformance/manifests/honua.manifest.json):
a static declaration of the tools and resource families Honua advertises, with
each advertised tool mapped to its bare standard name. Honua's manifest is
expected to reach conformance level **FULL** (below). Honua-side server tests
that pin this roster live in `honua-server` (`McpTaxonomyAlignmentTests`) per the
[Downstream Coordination](spec/conformance.md#downstream-coordination) table.

## What This Repository Checks (and What It Does Not)

This repository is specification-only for *live behavior*: a runnable scenario
harness, host-specific eval runners, and the operator-workflow scenario tree are
**downstream consumer concerns** per
[`spec/conformance.md` §6](spec/conformance.md#6-no-reference-harness-in-this-repository)
and the [Downstream Coordination](spec/conformance.md#downstream-coordination)
table.

What it *does* ship are two static, from-the-artifacts checks any implementer
can run with no live server:

| Check | Validates | Runner |
|---|---|---|
| **Schema self-check** | Example tool-call inputs and resource payloads conform to the published JSON Schemas | [`conformance/fixtures/validate.py`](conformance/fixtures/validate.py) |
| **Manifest conformance** | A server's advertised tool/resource surface maps onto — and covers — the standard vocabulary | [`conformance/check_manifest.py`](conformance/check_manifest.py) |

Neither check runs a server or scores operator-workflow behavior; both validate
*declared shape and vocabulary coverage* against the standard's own published
artifacts.

## Conformance Levels

The manifest checker reports a level per implementation manifest:

| Level | Meaning |
|---|---|
| **MAPPED** | Every tool and resource family the implementation advertises maps onto standard vocabulary (a `standardName` in [`index.json`](spec/schemas/index.json)) and uses the standard `honua://` URI form. No invented standard names. This is the floor a conformant implementation must clear. |
| **FULL** | MAPPED, and the implementation advertises every standard tool and resource family the index marks `implemented`. |
| **FAIL** | An advertised tool or resource maps to vocabulary the standard does not define, or a resource uses a non-standard URI form. |

Standard tools the index marks `known-gap` (a standard family with no discrete
reference tool yet — e.g. the map/app composition and publish families) are
reported as informational notes and **do not** reduce an implementation's level:
they describe the standard's own roadmap, not a defect in the implementation.
Resource families the index marks `known-gap` (e.g. `Style`, `Theme`, and
`Map template`, which the reference does not yet serve) are treated identically —
surfaced as notes, never gating the level. FULL therefore requires advertising
every tool **and** resource family the index marks `implemented`; omitting an
`implemented` resource family downgrades FULL to MAPPED with a note, exactly as
omitting an `implemented` tool does.

## Conformance Profiles

Conformance is scoped by **profile**. A profile is a named subset of the
standard tool vocabulary; an implementation declares the profiles it claims in
its manifest (`implementation.profiles`, default `["base"]`), and the level
gates only against the tools in the declared profiles.

| Profile | Meaning |
|---|---|
| **base** | The read-only floor. Every standard tool outside an additive profile — including the full plan/execute analysis surface (`plan_analysis`, `validate_plan`, `execute_plan`, …). An implementation that offers only orchestrated, planned analysis and never mutates feature records declares only `base` and can reach **FULL** without advertising any editing tool or direct verb. This is the default when `profiles` is omitted. |
| **mutation** | Additive. Its sole v1 member is `edit_features` — governed, authenticated, per-edit-type authorized, transactional feature editing (see [`docs/adr/0028-governed-feature-mutation.md`](docs/adr/0028-governed-feature-mutation.md) and [taxonomy.md §Edit Data (Mutation Profile)](spec/taxonomy.md#edit-data-mutation-profile)). An implementation conforms to `mutation` by declaring the profile and advertising `edit_features`. |
| **analysis** | Additive. The **direct geoprocessing verbs** — `buffer_features`, `overlay_features`, `summarize_statistics`, `reproject_features`, `join_features`, `export_dataset` — a single-step surface layered over the base plan/execute floor (see [`docs/adr/0029-direct-geoprocessing-verbs.md`](docs/adr/0029-direct-geoprocessing-verbs.md) and [taxonomy.md §Direct Analysis Verbs (Analysis Profile)](spec/taxonomy.md#direct-analysis-verbs-analysis-profile)). An implementation conforms to `analysis` by declaring the profile and advertising its members. These are read-only analysis (`export_dataset` writes a new non-source artifact); none mutate source records, so `analysis` is orthogonal to `mutation`. |
| **interactivity** | Additive. The **interactive authoring tools** — currently `bind_interaction` and `remove_interaction`, which author the declarative `interactions` block of a Map or App document (see [`docs/adr/0030-declarative-interactions-and-layout.md`](docs/adr/0030-declarative-interactions-and-layout.md)), and `add_control` / `remove_control`, which author its `controls` collection of input affordances — the closed kind vocabulary that `control:{id}` references resolve against (see [`docs/adr/0031-composition-controls.md`](docs/adr/0031-composition-controls.md); no feature-editing draw control, per ADR-0028), and `create_exploration_context` / `remove_exploration_context` / `bind_component_context`, which author named shared exploration contexts that components and controls join by id (see [`docs/adr/0032-shared-exploration-contexts.md`](docs/adr/0032-shared-exploration-contexts.md)). Bindings and controls are data-only (closed event/verb/kind sets, `$event.*` substitution, no expression language), contexts use closed preset and role sets, and all three mutate presentation wiring only — no source records, so `interactivity` is orthogonal to `mutation`. The wider set of interactive authoring tools the reference ships under vendor names joins this profile through future ADRs. |
| **eo-gpu** | Additive. **Earth Observation async GPU packs and bounded STAC discovery** — `search_stac_catalog` (read-only, allowlisted STAC scene search capped at `limit <= 20`) and `start_process` (pack-agnostic single-process async invocation with release-governed compute sizing, no caller `resourceHints`, deterministic tile/GPU-minute estimation, heavy-operation confirmation proposals, and server-stamped provenance fields `releaseLockDigest`, `runtimeImageDigest`, `weightsSha256`, `computeDevice`; see [`docs/adr/0033-eo-async-gpu-and-skills-profile.md`](docs/adr/0033-eo-async-gpu-and-skills-profile.md) and [taxonomy.md §Earth Observation Async GPU Packs (EO-GPU Profile)](spec/taxonomy.md#earth-observation-async-gpu-packs-eo-gpu-profile)). An implementation conforms to `eo-gpu` by declaring the profile and advertising both `search_stac_catalog` and `start_process`; outputs remain staged until promoted through governed `publish_result`, so `eo-gpu` is orthogonal to `mutation`, `analysis`, and `interactivity`. |

Each tool's profile is recorded by the optional `profile` field in
[`index.json`](spec/schemas/index.json) (default `base`). A tool in an additive
profile is required for **FULL** only when the manifest declares that profile;
otherwise it is reported as an informational note, exactly like a `known-gap`
tool. This lets a read-only, planner-only adopter reach FULL on `base` without
advertising any editing tool or direct verb. The reference (Honua) declares
`["base"]` only: it does **not** implement the `mutation` profile, because Honua
does not support AI operational data editing (honua-server ADR-0028,
founder-reaffirmed 2026-07-06), and it does **not** yet ship the `analysis`
direct verbs — they are `known-gap` in the index and the reference does not
declare the `analysis` profile, so they stay informational until the server-side
implementation phase lands. Both `mutation` and `analysis` — as well as `interactivity` and `eo-gpu` — remain available in
the standard for adopters that opt in: such an adopter declares the profile and
advertises its members (`edit_features` for `mutation`; the direct verbs for
`analysis`; the interaction/control/context tools for `interactivity`;
`search_stac_catalog` and `start_process` for `eo-gpu`) to stay FULL. *Autonomous* mutation is never sanctioned by any
profile; the mutation profile only covers explicit, authorized `edit_features`
calls.

## Producing and Checking a Manifest

A conformant server produces its manifest from its `tools/list` and
`resources/templates/list` capability advertisement, conforming to
[`spec/schemas/conformance/manifest.schema.json`](spec/schemas/conformance/manifest.schema.json).
Each advertised tool maps to its bare standard name; vendor-prefixed advertised
names (e.g. `honua_plan_analysis`) are expected and carried alongside the
standard name.

Check it:

```sh
# Check the bundled reference manifest (Honua):
python3 conformance/check_manifest.py

# Check your own implementation's manifest:
python3 conformance/check_manifest.py path/to/your.manifest.json
```

The checker is pure-stdlib; if the optional `jsonschema` package is installed it
additionally validates the manifest document against the manifest schema.
Exit code `0` means every checked manifest is at least **MAPPED**.

## Relationship to the Scenario Rubric

The manifest check is a **necessary, not sufficient** condition for conformance.
It proves an implementation's advertised vocabulary aligns with the standard;
it does not score clarification quality, plan validity, handoff correctness,
result projection, error envelopes, or non-goal containment. Those seven axes
are scored by a downstream scenario harness against the rubric in
[`spec/conformance.md` §4](spec/conformance.md#4-passfail-rubric). An
implementation that reaches **FULL** here is ready to be scored against that
rubric; reaching **FULL** does not by itself certify rubric conformance.

<!-- ci gate verify -->

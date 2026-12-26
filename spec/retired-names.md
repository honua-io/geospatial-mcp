# Retired and Renamed Names

**Status:** Draft (author-maintained registry)
**Date:** 2026-12-26
**Scope:** Canonical list of former tool names, resource families, schemas,
conformance profiles, and field names that the geospatial-mcp standard has
renamed or removed. Ordinary pull requests update this file; `docs/CHANGELOG.md`
is owned by release automation and must not be edited directly.

The standard is unreleased, so renames take effect outright with no deprecated
aliases. `spec/schemas/index.json` and `conformance/check_manifest.py` accept
only current names.

## Renamed

| Former name | Current name | Kind |
|---|---|---|
| `Map package` | `Map` | resource family |
| `App package` | `App` | resource family |
| `resources/map-package.schema.json` | `resources/map.schema.json` | schema |
| `resources/app-package.schema.json` | `resources/app.schema.json` | schema |

| Former name | Current name | Where |
|---|---|---|
| `layerId` | `serviceLayerIndex` | `query_features`, `get_style`, and `apply_style_preset` inputs; `render_map` layer references; `query_features`, `render_map`, `apply_style_preset`, `list_layers`, and `resolve_entity` results |

## Removed

These names are absent from `spec/schemas/index.json`, and
`conformance/check_manifest.py` rejects them:

- Analysis planning: `plan_analysis` (the client agent writes `AnalysisPlan` from
  the process catalog and checks it with `validate_plan`).
- Map and App composition: `create_map`, `refine_map`, `preview_map`,
  `compose_mixed_protocol_map`, `create_app`, `preview_app`, `validate_content`,
  and `preview_content`.
- Former package-prefixed tool names: `create_map_package`,
  `refine_map_package`, `preview_map_package`, `create_app_package`,
  `preview_app_package`, `validate_package`, and `preview_package`.
- The `interactivity` profile (formerly `composition`): `add_control`,
  `remove_control`, `bind_interaction`, `remove_interaction`,
  `bind_component_context`, `create_exploration_context`, and
  `remove_exploration_context`.
- The `mutation` profile: `edit_features`.
- The `analysis` profile: `buffer_features`, `overlay_features`,
  `summarize_statistics`, `reproject_features`, `join_features`, and
  `export_dataset`.
- Governed proposals: `propose_operation`.

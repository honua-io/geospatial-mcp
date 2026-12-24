# Changelog

Changes to the geospatial-mcp standard: tool names, resource families,
conformance profiles and schemas. The standard is in Draft and unreleased, so
renames take effect outright, with no deprecated aliases.

## Unreleased

### Renamed

Standard names adopt the Honua vocabulary
([glossary](https://github.com/honua-io/honua-server/blob/trunk/docs/concepts/domain/README.md)):
saved Studio content is a Map or an App. The former names are no longer
accepted by `spec/schemas/index.json` or `conformance/check_manifest.py`, and
their schema files are removed.

| Former name | Current name | Kind |
|---|---|---|
| `Map package` | `Map` | resource family |
| `App package` | `App` | resource family |
| `resources/map-package.schema.json` | `resources/map.schema.json` | schema |
| `resources/app-package.schema.json` | `resources/app.schema.json` | schema |

### Removed

These names are gone from `spec/schemas/index.json`, and
`conformance/check_manifest.py` rejects them:

- Analysis planning: `plan_analysis`. The client agent writes the `AnalysisPlan` from
  the server's process catalog and checks it with `validate_plan`.
- Map and App composition: `create_map`, `refine_map`, `preview_map`,
  `compose_mixed_protocol_map`, `create_app`, `preview_app`, `validate_content` and
  `preview_content`.
- The `interactivity` profile: `add_control`, `remove_control`, `bind_interaction`,
  `remove_interaction`, `bind_component_context`, `create_exploration_context` and
  `remove_exploration_context`.
- The `mutation` profile: `edit_features`.
- The `analysis` profile: `buffer_features`, `overlay_features`,
  `summarize_statistics`, `reproject_features`, `join_features` and `export_dataset`.
- Governed proposals: `propose_operation`.

### Added

- Error kinds `ApprovalRequired`, `PreconditionFailed` and `Conflict`.
- `Style` (`honua://styles/{style_id}`) is `implemented`, so a manifest needs it for
  FULL.
- `resultSchema` in the index for every tool with a published result schema.

### Service layer selector

The service-scoped layer selector is named for what it holds, a service-local
layer index, so it cannot be confused with an internal storage layer id. The
former name is rejected, including when both spellings are supplied.

| Former name | Current name | Where |
|---|---|---|
| `layerId` | `serviceLayerIndex` | `query_features`, `get_style` and `apply_style_preset` inputs; `render_map` layer references |
| `layerId` | `serviceLayerIndex` | `query_features`, `render_map`, `apply_style_preset`, `list_layers` and `resolve_entity` results |

Reference-implementation advertised names, resource URIs and payload fields are wire
literals the reference server owns; they change when the server migrates them.

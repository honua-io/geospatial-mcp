# Changelog

Changes to the geospatial-mcp standard: tool names, resource families,
conformance profiles and schemas. The standard is in Draft and unreleased, so
renames take effect outright, with no deprecated aliases.

## Unreleased

### Removed

The standard drops the Map and App creation tools and the `interactivity` profile
so that it matches what the reference server serves (honua-server ADR-0081
removed Map and App composition from MCP).
The standard is in Draft, so `SPEC_VERSION` stays `1.0`; under the released
compatibility policy in `spec/taxonomy.md` this would be a MAJOR change.

- Tools `create_map` and `create_app`, with their schemas and fixtures.
- The `interactivity` conformance profile and all of its tools:
  `bind_interaction`, `remove_interaction`, `add_control`, `remove_control`,
  `create_exploration_context`, `remove_exploration_context` and
  `bind_component_context`, with their schemas and fixtures.
- The shared `common/controls.schema.json`, `common/interactions.schema.json` and
  `common/exploration.schema.json` schemas, and the `controls`,
  `explorationContexts`, `interactions` and `layout` properties of the `Map` and
  `App` resource schemas. ADR-0030, ADR-0031 and ADR-0032 are withdrawn.

A manifest that names a removed tool fails as unknown, and a manifest that
declares the `interactivity` profile claims no profile.

### Reference implementation status

`spec/schemas/index.json` marks `validate_content`, `preview_content` and the
`Map` and `App` resource families `known-gap`: the reference implementation no
longer serves them.

### Renamed

Standard names adopt the Honua vocabulary
([glossary](https://github.com/honua-io/honua-server/blob/trunk/docs/concepts/domain/README.md)):
saved Studio content is a Map or an App. The former names are no longer
accepted by `spec/schemas/index.json` or `conformance/check_manifest.py`, and
their schema files are removed.

| Former name | Current name | Kind |
|---|---|---|
| `create_map_package` | `create_map` | tool |
| `refine_map_package` | `refine_map` | tool |
| `preview_map_package` | `preview_map` | tool |
| `create_app_package` | `create_app` | tool |
| `preview_app_package` | `preview_app` | tool |
| `validate_package` | `validate_content` | tool |
| `preview_package` | `preview_content` | tool |
| `Map package` | `Map` | resource family |
| `App package` | `App` | resource family |
| `composition` | `interactivity` | conformance profile |
| `resources/map-package.schema.json` | `resources/map.schema.json` | schema |
| `resources/app-package.schema.json` | `resources/app.schema.json` | schema |

Each renamed tool's schema moves with it (for example
`tools/create_map_package.schema.json` is now `tools/create_map.schema.json`).

### Service layer selector

The service-scoped layer selector is named for what it holds, a service-local
layer index, so it cannot be confused with an internal storage layer id. The
former name is rejected, including when both spellings are supplied.

| Former name | Current name | Where |
|---|---|---|
| `layerId` | `serviceLayerIndex` | `query_features`, `get_style` and `apply_style_preset` inputs; `render_map` layer references |
| `layerId` | `serviceLayerIndex` | `query_features`, `render_map`, `apply_style_preset`, `list_layers` and `resolve_entity` results |

The direct analysis verbs and `edit_features` keep `layerId` in their
`LayerRef` until the reference server migrates those wire fields; the value
is the same service-local index.

Reference-implementation advertised names (for example
`honua_create_map_package`), resource URIs and payload fields are wire literals
the reference server owns; they change when the server migrates them.

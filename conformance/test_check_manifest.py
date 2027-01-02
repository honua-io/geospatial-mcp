#!/usr/bin/env python3
"""Regression tests for the manifest conformance checker.

Guards the FULL-level definition so resource-family coverage is enforced. The core
assertion: a manifest that omits a resource family the index marks `implemented`
must NOT reach FULL — it downgrades to MAPPED with a note naming the family.

It also pins that former standard names are retired outright (no deprecated
aliases: the checker rejects them) and runs the retired-vocabulary guard
(conformance/check_vocabulary.py) over the repository.

Pure stdlib (`unittest`); no server and no third-party deps required. Run via:

    python3 conformance/test_check_manifest.py
"""
import builtins
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

import check_manifest as cm
import check_vocabulary as cv

HERE = os.path.dirname(os.path.abspath(__file__))
REFERENCE_MANIFEST = os.path.join(HERE, "manifests", "honua.manifest.json")


def _implemented_families(index):
    return sorted(
        r["family"]
        for r in index.get("resources", [])
        if r.get("implementationStatus") == "implemented"
    )


def _without_family(manifest, family):
    """A copy of ``manifest`` that does not advertise ``family``."""
    trimmed = copy.deepcopy(manifest)
    trimmed["resources"] = [r for r in trimmed["resources"] if r.get("family") != family]
    return trimmed


def _check(manifest, index, strict=False):
    """Write a manifest dict to a temp file and return (level, errors, warnings)."""
    fd, path = tempfile.mkstemp(suffix=".manifest.json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh)
        level, errors, warnings, _stats = cm.check_manifest(path, index, strict=strict)
    finally:
        os.remove(path)
    return level, errors, warnings


class ResourceFamilyCoverageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = cm.load_json(cm.INDEX_PATH)
        cls.reference = cm.load_json(REFERENCE_MANIFEST)

    def test_reference_manifest_is_full(self):
        """Sanity: the unmodified reference manifest still certifies FULL."""
        level, errors, _warnings = _check(self.reference, self.index)
        self.assertEqual(errors, [])
        self.assertEqual(level, "FULL")

    def test_uncovered_implemented_family_downgrades_full_to_mapped(self):
        """The audit regression: dropping ANY implemented family must lose FULL.

        Before the fix the checker only gated tool families, so a manifest that
        advertised every tool but omitted an implemented resource family still
        reported FULL (false conformance). Every implemented family must now be
        load-bearing for the FULL verdict.
        """
        implemented = _implemented_families(self.index)
        self.assertTrue(implemented, "index must mark some families implemented")

        # The reference manifest must actually advertise every implemented
        # family, otherwise the drop below would be a no-op.
        advertised = {r.get("family") for r in self.reference.get("resources", [])}
        for family in implemented:
            self.assertIn(
                family, advertised,
                f"reference manifest omits implemented family '{family}'",
            )

        for family in implemented:
            manifest = _without_family(self.reference, family)
            level, errors, warnings = _check(manifest, self.index)
            self.assertEqual(errors, [], f"dropping '{family}' should not error")
            self.assertEqual(
                level, "MAPPED",
                f"omitting implemented family '{family}' must downgrade FULL->MAPPED",
            )
            self.assertTrue(
                any(family in w and "not advertised" in w for w in warnings),
                f"expected a coverage note naming the uncovered family '{family}'",
            )

    def test_strict_reference_coverage_gap_is_hard_failure(self):
        """A5 (#41): under --strict, a served-surface drop on the reference
        manifest must FAIL, not silently drop to MAPPED.

        Non-strict, dropping an implemented family/tool downgrades FULL->MAPPED
        (a warning). Under strict on the reference implementation, the same drop
        is an error (FAIL) so tool-count / served-family drift can't pass CI.
        """
        implemented = _implemented_families(self.index)
        self.assertTrue(implemented, "index must mark some families implemented")
        family = implemented[0]

        self.assertTrue(
            self.reference.get("implementation", {}).get("isReferenceImplementation"),
            "reference manifest must be flagged isReferenceImplementation",
        )
        manifest = _without_family(self.reference, family)

        # Non-strict: downgrade to MAPPED, no error.
        level, errors, _warnings = _check(manifest, self.index, strict=False)
        self.assertEqual(errors, [])
        self.assertEqual(level, "MAPPED")

        # Strict on the reference: same drop is a hard failure.
        level, errors, _warnings = _check(manifest, self.index, strict=True)
        self.assertEqual(level, "FAIL")
        self.assertTrue(
            any(family in e and "not advertised" in e for e in errors),
            f"strict error should name the dropped family '{family}'",
        )

    def test_strict_does_not_penalize_intact_reference(self):
        """Strict keeps the intact reference manifest at FULL (no false fail)."""
        level, errors, _warnings = _check(self.reference, self.index, strict=True)
        self.assertEqual(errors, [])
        self.assertEqual(level, "FULL")

    def test_known_gap_family_does_not_block_full(self):
        """Omitting a `known-gap` family stays informational and keeps FULL."""
        gap_families = sorted(
            r["family"]
            for r in self.index.get("resources", [])
            if r.get("implementationStatus") == "known-gap"
        )
        if not gap_families:
            self.skipTest("index has no known-gap families to exercise")
        # The reference manifest already omits known-gap families and is FULL;
        # assert that remains true so the gate stays scoped to implemented ones.
        level, errors, _warnings = _check(self.reference, self.index)
        self.assertEqual(errors, [])
        self.assertEqual(level, "FULL")


class AnalysisProfileGatingTest(unittest.TestCase):
    """Pins the `analysis` conformance profile's gating (ADR-0029).

    An additive profile must be non-breaking: a tool tagged `profile: analysis`
    is required for FULL only when a manifest declares `analysis`. Base-only
    (planner-only) adopters stay FULL without advertising any direct verb.
    """

    ANALYSIS_VERBS = {
        "buffer_features", "overlay_features", "summarize_statistics",
        "reproject_features", "join_features", "export_dataset",
    }

    @classmethod
    def setUpClass(cls):
        cls.index = cm.load_json(cm.INDEX_PATH)
        cls.reference = cm.load_json(REFERENCE_MANIFEST)

    def test_verbs_removed_from_index(self):
        by_name = {t["standardName"]: t for t in self.index.get("tools", [])}
        for verb in self.ANALYSIS_VERBS:
            self.assertNotIn(verb, by_name, f"index must omit removed '{verb}'")

    def test_base_only_manifest_ignores_undeclared_profile_tool(self):
        """Even if an additive-profile tool is `implemented`, an undeclared profile
        must not require it for FULL — the tool is informational, not load-bearing."""
        index = copy.deepcopy(self.index)
        index["tools"].append({
            "standardName": "direct_verb_probe",
            "referenceToolName": None,
            "family": "Analysis verbs",
            "schema": "tools/query_features.schema.json",
            "implementationStatus": "implemented",
            "profile": "analysis",
        })
        manifest = copy.deepcopy(self.reference)  # base-only reference
        level, errors, warnings = _check(manifest, index, strict=True)
        self.assertEqual(errors, [])
        self.assertEqual(level, "FULL")
        self.assertTrue(
            any("direct_verb_probe" in w and "analysis" in w for w in warnings),
            "an implemented, undeclared-profile verb should be an informational note",
        )

    def test_declaring_withdrawn_analysis_profile_fails_schema(self):
        """Withdrawn `analysis` profile must fail manifest schema validation."""
        manifest = copy.deepcopy(self.reference)
        manifest["implementation"]["profiles"] = ["base", "analysis"]
        level, errors, _warnings = _check(manifest, self.index, strict=False)
        self.assertEqual(level, "FAIL")
        self.assertTrue(any("schema validation" in e for e in errors), errors)


class EoGpuProfileGatingTest(unittest.TestCase):
    """Pins the `eo-gpu` conformance profile's gating (ADR-0033).

    An additive profile must be non-breaking: tools tagged `profile: eo-gpu`
    are required for FULL only when a manifest declares `eo-gpu`. Base-only
    adopters stay FULL even once `start_process` and `search_stac_catalog`
    become `implemented`.
    """

    EO_GPU_TOOLS = {"start_process", "search_stac_catalog"}

    @classmethod
    def setUpClass(cls):
        cls.index = cm.load_json(cm.INDEX_PATH)
        cls.reference = cm.load_json(REFERENCE_MANIFEST)

    def test_eo_gpu_tools_are_tagged_eo_gpu_profile_with_result_schemas(self):
        by_name = {t["standardName"]: t for t in self.index.get("tools", [])}
        for tool in self.EO_GPU_TOOLS:
            self.assertIn(tool, by_name, f"index must define '{tool}'")
            entry = by_name[tool]
            self.assertEqual(entry.get("profile"), "eo-gpu")
            self.assertEqual(entry.get("implementationStatus"), "proposed")
            result_schema = entry.get("resultSchema")
            self.assertEqual(result_schema, f"tools/{tool}.result.schema.json")
            self.assertTrue(
                os.path.isfile(os.path.join(cm.REPO, "spec", "schemas", result_schema)),
                f"missing result schema file for '{tool}': {result_schema}",
            )

    def test_base_only_manifest_ignores_implemented_eo_gpu_tools(self):
        """Flipping `eo-gpu` tools to `implemented` must never break base-only manifests."""
        index = copy.deepcopy(self.index)
        for t in index["tools"]:
            if t["standardName"] in self.EO_GPU_TOOLS:
                t["implementationStatus"] = "implemented"
        manifest = copy.deepcopy(self.reference)
        level, errors, warnings = _check(manifest, index, strict=True)
        self.assertEqual(errors, [])
        self.assertEqual(level, "FULL")
        for tool in self.EO_GPU_TOOLS:
            self.assertTrue(
                any(tool in w and "eo-gpu" in w for w in warnings),
                f"implemented undeclared eo-gpu tool '{tool}' should emit an informational note",
            )

    def test_declaring_eo_gpu_requires_both_tools(self):
        """Declaring `eo-gpu` makes implemented profile tools load-bearing for FULL."""
        index = copy.deepcopy(self.index)
        for t in index["tools"]:
            if t["standardName"] in self.EO_GPU_TOOLS:
                t["implementationStatus"] = "implemented"
        manifest = copy.deepcopy(self.reference)
        manifest["implementation"]["profiles"] = ["base", "eo-gpu"]

        level, errors, warnings = _check(manifest, index, strict=False)
        self.assertEqual(errors, [])
        self.assertEqual(level, "MAPPED")
        for tool in self.EO_GPU_TOOLS:
            self.assertTrue(any(tool in w for w in warnings))

        level, errors, _warnings = _check(manifest, index, strict=True)
        self.assertEqual(level, "FAIL")
        self.assertEqual(len(errors), 2)

        manifest["tools"].append({
            "standardName": "search_stac_catalog",
            "advertisedName": "honua_search_stac",
            "workflowFamily": "Planning",
        })
        level, errors, _warnings = _check(manifest, index, strict=False)
        self.assertEqual(errors, [])
        self.assertEqual(level, "MAPPED")

        manifest["tools"].append({
            "standardName": "start_process",
            "advertisedName": "honua_start_process",
            "workflowFamily": "Execution",
        })
        level, errors, _warnings = _check(manifest, index, strict=True)
        self.assertEqual(errors, [])
        self.assertEqual(level, "FULL")

    def test_declaring_eo_gpu_against_published_index_requires_both_tools(self):
        """Against the unmodified index (eo-gpu tools `proposed`), declaring eo-gpu still requires both."""
        manifest = copy.deepcopy(self.reference)
        manifest["implementation"]["profiles"] = ["base", "eo-gpu"]

        level, errors, warnings = _check(manifest, self.index, strict=False)
        self.assertEqual(errors, [])
        self.assertEqual(level, "MAPPED")
        for tool in self.EO_GPU_TOOLS:
            self.assertTrue(any(tool in w and "eo-gpu" in w for w in warnings), warnings)

        level, errors, _warnings = _check(manifest, self.index, strict=True)
        self.assertEqual(level, "FAIL")
        self.assertEqual(len(errors), 2)

        manifest["tools"].append({
            "standardName": "search_stac_catalog",
            "advertisedName": "honua_search_stac",
            "workflowFamily": "Planning",
        })
        level, errors, _warnings = _check(manifest, self.index, strict=False)
        self.assertEqual(errors, [])
        self.assertEqual(level, "MAPPED")

        manifest["tools"].append({
            "standardName": "start_process",
            "advertisedName": "honua_start_process",
            "workflowFamily": "Execution",
        })
        level, errors, _warnings = _check(manifest, self.index, strict=True)
        self.assertEqual(errors, [])
        self.assertEqual(level, "FULL")

    def test_withdrawn_and_unknown_profiles_rejected_by_schema(self):
        for profile in ("mutation", "analysis", "composition", "unknown-profile"):
            with self.subTest(profile=profile):
                manifest = copy.deepcopy(self.reference)
                manifest["implementation"]["profiles"] = ["base", profile]
                level, errors, _warnings = _check(manifest, self.index, strict=False)
                self.assertEqual(level, "FAIL")
                self.assertTrue(any("schema validation" in e for e in errors), errors)

    def test_eo_gpu_and_provenance_schema_contracts_align(self):
        """Pin canonical ADR-0033 schema fields across tool, dry-run, and provenance schemas."""
        start_schema = cm.load_json(
            os.path.join(cm.REPO, "spec", "schemas", "tools", "start_process.schema.json")
        )
        self.assertIs(start_schema.get("additionalProperties"), False)
        self.assertNotIn("resourceHints", start_schema.get("properties", {}))

        stac_result = cm.load_json(
            os.path.join(cm.REPO, "spec", "schemas", "tools", "search_stac_catalog.result.schema.json")
        )
        item_props = stac_result["$defs"]["stacItemSummary"]["properties"]
        for field in ("id", "collection", "datetime", "cloudCover", "selfHref", "bbox"):
            self.assertIn(field, item_props, f"missing STAC result field '{field}'")
        self.assertNotIn("eo:cloud_cover", item_props)

        dry_run_result = cm.load_json(
            os.path.join(cm.REPO, "spec", "schemas", "tools", "dry_run_plan.result.schema.json")
        )
        dry_run_props = dry_run_result["properties"]
        for field in (
            "estimatedTiles",
            "estimatedGpuMinutes",
            "requiresHeavyOperationConfirmation",
            "selectedRuntime",
            "routingReason",
        ):
            self.assertIn(field, dry_run_props, f"missing dry-run result field '{field}'")

        provenance = cm.load_json(
            os.path.join(cm.REPO, "spec", "schemas", "resources", "provenance.schema.json")
        )
        source_props = provenance["properties"]["sources"]["items"]["properties"]
        self.assertIn("sourceId", source_props)
        self.assertNotIn("datasetId", source_props)
        for field in ("releaseLockDigest", "runtimeImageDigest", "weightsSha256", "computeDevice"):
            self.assertIn(field, provenance["properties"], f"missing provenance field '{field}'")


class RetiredNameTest(unittest.TestCase):
    """Former standard names are renamed outright: no aliases, and the checker rejects them."""

    RENAMED_TOOLS = {
        "create_map_package": "create_map", "refine_map_package": "refine_map",
        "preview_map_package": "preview_map", "create_app_package": "create_app",
        "preview_app_package": "preview_app", "validate_package": "validate_content",
        "preview_package": "preview_content",
    }
    RENAMED_FAMILIES = {"Map package": "Map", "App package": "App"}
    REMOVED_TOOLS = {
        "create_map", "create_app",
        "refine_map", "preview_map", "preview_app",
        "validate_content", "preview_content",
    }

    @classmethod
    def setUpClass(cls):
        cls.index = cm.load_json(cm.INDEX_PATH)
        cls.reference = cm.load_json(REFERENCE_MANIFEST)

    def test_guard_lists_every_renamed_tool(self):
        self.assertEqual(set(self.RENAMED_TOOLS), set(cv.RETIRED_TOOL_NAMES))

    def test_index_carries_only_current_names_and_no_alias_fields(self):
        tools = {t["standardName"] for t in self.index["tools"]}
        families = {r["family"] for r in self.index["resources"]}
        self.assertLessEqual(set(self.RENAMED_TOOLS.values()) - self.REMOVED_TOOLS, tools)
        self.assertFalse(tools & self.REMOVED_TOOLS)
        self.assertLessEqual(set(self.RENAMED_FAMILIES.values()), families)
        self.assertFalse(tools & set(self.RENAMED_TOOLS))
        self.assertFalse(families & set(self.RENAMED_FAMILIES))
        text = json.dumps(self.index)
        self.assertNotIn("deprecatedAliases", text)
        self.assertNotIn("deprecatedProfileAliases", text)

    def test_no_schema_file_remains_at_a_former_path(self):
        for name in self.RENAMED_TOOLS:
            self.assertFalse(os.path.exists(os.path.join(
                cm.REPO, "spec", "schemas", "tools", f"{name}.schema.json")), name)
        for name in ("map-package", "app-package"):
            self.assertFalse(os.path.exists(os.path.join(
                cm.REPO, "spec", "schemas", "resources", f"{name}.schema.json")), name)

    def test_former_tool_name_is_rejected(self):
        for former, current in self.RENAMED_TOOLS.items():
            manifest = copy.deepcopy(self.reference)
            manifest["tools"].append({"standardName": former, "advertisedName": f"x_{current}",
                                      "workflowFamily": "Analyze"})
            level, errors, _warnings = _check(manifest, self.index)
            self.assertEqual(level, "FAIL", former)
            self.assertTrue(any(f"unknown standardName '{former}'" in e for e in errors), former)

    def test_former_family_name_is_rejected(self):
        for former, current in self.RENAMED_FAMILIES.items():
            manifest = copy.deepcopy(self.reference)
            manifest["resources"].append({"family": former, "uriForm": f"honua://{current.lower()}s/{{id}}"})
            level, errors, _warnings = _check(manifest, self.index)
            self.assertEqual(level, "FAIL", former)
            self.assertTrue(any(f"'{former}' is not a standard family" in e for e in errors), former)

    def test_former_profile_name_is_rejected_by_schema(self):
        manifest = copy.deepcopy(self.reference)
        manifest["implementation"]["profiles"] = ["base", "composition"]
        level, errors, _warnings = _check(manifest, self.index, strict=True)
        self.assertEqual(level, "FAIL")
        self.assertTrue(any("schema validation" in e for e in errors), errors)


class RetiredVocabularyTest(unittest.TestCase):
    """The published artifacts use the Honua vocabulary (conformance/check_vocabulary.py)."""

    @classmethod
    def setUpClass(cls):
        cls.allowlist = cv.load_allowlist()

    def test_repository_has_no_retired_vocabulary(self):
        findings = cv.scan_repo(allowlist=self.allowlist)
        self.assertEqual(findings, [], "\n".join(
            f"{path}:{number}: [{rule}] use {replacement}"
            for path, number, rule, replacement, _line in findings))

    def test_downloaded_certification_inputs_do_not_exempt_authored_specs(self):
        text = "Call create_app_package.\n"
        paths = [".certification/server-contract.md",
                 "certification/artifacts/server-contract.md", "spec/server-contract.md"]
        with tempfile.TemporaryDirectory() as repo:
            for path in paths:
                full = os.path.join(repo, path)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w", encoding="utf-8") as handle:
                    handle.write(text)
            with mock.patch.object(cv, "tracked_files", return_value=paths):
                findings = cv.scan_repo(repo=repo, allowlist=self.allowlist)
        self.assertEqual([(path, rule) for path, _n, rule, _r, _l in findings],
                         [("spec/server-contract.md", "retired-tool-name")])

    def test_allowlist_has_no_stale_exceptions(self):
        self.assertEqual(cv.stale_exceptions(allowlist=self.allowlist), [])

    def test_retired_names_are_found(self):
        text = ("Create a MapPackage.\nCall create_app_package.\n"
                "Edit the composition document.\nDo not touch a hosted layer.\n"
                "Return a MapPackageRef.\n" '"profiles": ["base", "composition"]\n'
                "Save the map package.\nDeclare the composition profile.\n"
                "- **composition** -- available only under the opt-in `composition` conformance\n"
                "cell reading `composition` means the tool is required for FULL conformance only when\n")
        rules = [rule for _p, _n, rule, _r, _l in cv.scan_text("spec/x.md", text, self.allowlist)]
        self.assertEqual(rules, ["map-envelope", "retired-tool-name", "composition-document",
                                 "hosted-layer", "map-envelope", "composition-profile-value",
                                 "studio-package-prose", "composition-profile",
                                 "composition-profile-name", "composition-profile-name"])

    def test_multiline_retired_profile_is_found(self):
        for declaration in ({"profiles": ["base", "composition"]},
                            {"profile": "composition"}):
            with self.subTest(declaration=declaration):
                text = json.dumps(declaration, indent=2)
                findings = cv.scan_text("spec/x.json", text, self.allowlist)
                self.assertEqual([(n, rule) for _p, n, rule, _r, _l in findings],
                                 [(2, "composition-profile-value")])
        self.assertEqual(cv.scan_text("spec/x.json", json.dumps(
            {"profiles": ["base", "mutation"]}, indent=2), self.allowlist), [])

    def test_stale_exception_is_reported(self):
        allowlist = {"exceptions": [{"path": "AGENTS.md", "rule": "hosted-layer",
                                     "line": "no such line", "reason": "test"}]}
        self.assertEqual(len(cv.stale_exceptions(allowlist=allowlist)), 1)

    def test_former_wire_names_are_findings(self):
        text = ("Read honua://map-packages/{map_package_id} with mapPackageId.\n"
                "The reference advertises honua_create_map_package.\n"
                "Its view carries packageKind map_package and format honua_app_package.v1.\n")
        rules = {(number, rule) for _p, number, rule, _rep, _l in
                 cv.scan_text("spec/x.md", text, self.allowlist)}
        self.assertTrue({(1, "studio-package-prose"), (1, "map-app-identifier"),
                         (3, "map-app-identifier"), (3, "map-app-family"), (2, "map-app-wire-name"), (3, "map-app-wire-name")} <= rules)
        self.assertEqual(cv.scan_text("spec/x.md", "Read honua://maps/{mapId} with mapId.\n",
                                      self.allowlist), [])

    def test_exception_covers_only_its_exact_line(self):
        allowlist = {"exceptions": [{"path": "spec/x.md", "rule": "retired-tool-name",
                                     "line": "| `create_map_package` | `create_map` |",
                                     "reason": "test"}]}
        text = "| `create_map_package` | `create_map` |\nUse create_map_package.\n"
        findings = cv.scan_text("spec/x.md", text, allowlist)
        self.assertEqual([number for _p, number, _r, _rep, _l in findings], [2])


class ServiceLayerSelectorTest(unittest.TestCase):
    """Service-scoped selectors are named serviceLayerIndex; no schema may accept layerId."""

    SELECTOR_SCHEMAS = (
        "tools/query_features.schema.json", "tools/query_features.result.schema.json",
        "tools/render_map.schema.json", "tools/render_map.result.schema.json",
        "tools/get_style.schema.json", "tools/apply_style_preset.schema.json",
        "tools/apply_style_preset.result.schema.json", "tools/list_layers.result.schema.json",
        "tools/resolve_entity.result.schema.json", "common/service-layer-reference.schema.json",
    )

    @staticmethod
    def _property_names(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "properties" and isinstance(value, dict):
                    yield from value
                yield from ServiceLayerSelectorTest._property_names(value)
        elif isinstance(node, list):
            for value in node:
                yield from ServiceLayerSelectorTest._property_names(value)

    def test_selector_schemas_do_not_define_layer_id(self):
        for name in self.SELECTOR_SCHEMAS:
            schema = cm.load_json(os.path.join(cm.REPO, "spec", "schemas", name))
            self.assertNotIn("layerId", set(self._property_names(schema)), name)

    def test_input_schemas_reject_layer_id(self):
        for name in ("common/service-layer-reference.schema.json", "tools/get_style.schema.json"):
            schema = cm.load_json(os.path.join(cm.REPO, "spec", "schemas", name))
            self.assertEqual(schema.get("not"), {"required": ["layerId"]}, name)


class ManifestCheckerFailClosedTest(unittest.TestCase):
    """Schema-check dependency failures, crashes, and empty inputs must fail closed."""

    @classmethod
    def setUpClass(cls):
        cls.index = cm.load_json(cm.INDEX_PATH)
        cls.reference = cm.load_json(REFERENCE_MANIFEST)

    @staticmethod
    def _block_jsonschema_import():
        real_import = builtins.__import__

        def guarded_import(name, *args, **kwargs):
            if name == "jsonschema":
                raise ImportError("simulated missing jsonschema")
            return real_import(name, *args, **kwargs)

        return mock.patch("builtins.__import__", side_effect=guarded_import)

    def test_import_error_fails_check_manifest_without_strict(self):
        for strict in (False, True):
            with self.subTest(strict=strict), self._block_jsonschema_import():
                level, errors, _warnings = _check(self.reference, self.index, strict=strict)
            self.assertEqual(level, "FAIL")
            self.assertTrue(any("jsonschema" in err for err in errors), errors)

    def test_import_error_exits_nonzero_from_main_without_strict(self):
        for argv in ([REFERENCE_MANIFEST], ["--strict", REFERENCE_MANIFEST]):
            with self.subTest(argv=argv), self._block_jsonschema_import():
                self.assertEqual(cm.main(argv), 2)

    def test_validator_crash_fails_check_manifest(self):
        with mock.patch("jsonschema.Draft202012Validator", side_effect=RuntimeError("boom")):
            level, errors, _warnings = _check(self.reference, self.index, strict=False)
        self.assertEqual(level, "FAIL")
        self.assertTrue(any("boom" in err for err in errors), errors)

    def test_empty_manifest_fails_validation(self):
        level, errors, _warnings = _check({}, self.index, strict=False)
        self.assertEqual(level, "FAIL")
        self.assertTrue(any("schema validation" in err for err in errors), errors)

    def test_empty_manifest_directory_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as empty_dir, mock.patch.object(cm, "MANIFEST_DIR", empty_dir):
            self.assertEqual(cm.main([]), 2)

    def test_malformed_json_and_non_dict_manifest_fail_without_crash(self):
        for raw in ("{bad json", "[]", "null", '{"implementation": "bad", "tools": "x", "resources": 1}'):
            with self.subTest(raw=raw):
                fd, path = tempfile.mkstemp(suffix=".manifest.json")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        fh.write(raw)
                    level, errors, _warnings, _stats = cm.check_manifest(path, self.index, strict=True)
                finally:
                    os.remove(path)
                self.assertEqual(level, "FAIL")
                self.assertTrue(errors)

    def test_nonstandard_json_constants_and_bad_profiles_fail_closed(self):
        fd, path = tempfile.mkstemp(suffix=".manifest.json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write('{"specDate":"2026-04-19","implementation":{"name":"x","extra":NaN},"tools":[],"resources":[]}')
            level, errors, _warnings, _stats = cm.check_manifest(path, self.index, strict=True)
        finally:
            os.remove(path)
        self.assertEqual(level, "FAIL")
        self.assertTrue(any("JSON" in err or "NaN" in err for err in errors), errors)

        manifest = copy.deepcopy(self.reference)
        manifest["implementation"]["profiles"] = "eo-gpu"
        level, errors, _warnings = _check(manifest, self.index, strict=True)
        self.assertEqual(level, "FAIL")
        self.assertTrue(any("must be a list of strings" in err for err in errors), errors)

    def test_a_name_that_is_not_a_string_is_a_finding(self):
        for collection, field in (("tools", "standardName"), ("tools", "advertisedName"), ("resources", "family")):
            for wrong in ([], {}):
                with self.subTest(field=field, wrong=wrong):
                    manifest = copy.deepcopy(self.reference)
                    manifest[collection][0][field] = wrong
                    level, errors, _warnings = _check(manifest, self.index, strict=True)
                    self.assertEqual(level, "FAIL")
                    self.assertTrue(any(f"{collection}[0] must have" in err for err in errors), errors)

    def test_duplicate_resource_family_and_advertised_tool_name_fail(self):
        dup_res = copy.deepcopy(self.reference)
        dup_res["resources"].append(copy.deepcopy(dup_res["resources"][0]))
        level, errors, _warnings = _check(dup_res, self.index, strict=True)
        self.assertEqual(level, "FAIL")
        self.assertTrue(any("duplicate resource family" in err.lower() for err in errors), errors)

        dup_tool = copy.deepcopy(self.reference)
        dup_tool["tools"].append(copy.deepcopy(dup_tool["tools"][0]))
        level, errors, _warnings = _check(dup_tool, self.index, strict=True)
        self.assertEqual(level, "FAIL")
        self.assertTrue(any("duplicate advertised tool" in err.lower() for err in errors), errors)


class OpsHealthSchemaTest(unittest.TestCase):
    """Pins clusterReplicaCount under servingLatency to match OpsServingLatencyView."""

    def test_cluster_replica_count_lives_under_serving_latency(self):
        schema = cm.load_json(
            os.path.join(cm.REPO, "spec", "schemas", "resources", "ops-health.schema.json")
        )
        self.assertNotIn("clusterReplicaCount", schema["properties"])
        latency_props = schema["properties"]["servingLatency"]["properties"]
        self.assertIn("clusterReplicaCount", latency_props)
        self.assertEqual(latency_props["clusterReplicaCount"]["type"], "integer")

        fixture = cm.load_json(
            os.path.join(cm.REPO, "conformance", "fixtures", "resources", "ops-health", "ops-health.json")
        )
        inputs = fixture["inputs"]
        self.assertNotIn("clusterReplicaCount", inputs)
        self.assertIsInstance(inputs["servingLatency"].get("clusterReplicaCount"), int)

    def test_database_error_rate_allows_null_and_zero_and_bounds_value(self):
        import jsonschema

        schema = cm.load_json(
            os.path.join(cm.REPO, "spec", "schemas", "resources", "ops-health.schema.json")
        )
        db_props = schema["properties"]["database"]["properties"]
        self.assertEqual(db_props["errorRate"]["type"], ["number", "null"])
        self.assertEqual(db_props["errorRate"]["minimum"], 0)
        self.assertEqual(db_props["errorRate"]["maximum"], 1)
        self.assertEqual(db_props["cacheLookups"]["type"], "integer")
        self.assertEqual(db_props["cacheLookups"]["minimum"], 0)

        validator = jsonschema.Draft202012Validator(schema)
        for name, expected_rate in (
            ("ops-health-null-error-rate.json", None),
            ("ops-health-zero-error-rate.json", 0),
        ):
            payload = cm.load_json(
                os.path.join(cm.REPO, "conformance", "fixtures", "resources", "ops-health", name)
            )["inputs"]
            self.assertEqual(payload["database"]["errorRate"], expected_rate)
            validator.validate(payload)
            for bad in (-0.01, 1.01):
                invalid = {**payload, "database": {**payload["database"], "errorRate": bad}}
                with self.assertRaises(jsonschema.ValidationError):
                    validator.validate(invalid)


class SpecProseIndexAlignmentTest(unittest.TestCase):
    """Ensures spec prose tables stay aligned with spec/schemas/index.json."""

    @classmethod
    def setUpClass(cls):
        cls.index = cm.load_json(cm.INDEX_PATH)

    def test_taxonomy_tool_mapping_table_entries_exist_in_index(self):
        import re

        taxonomy_path = os.path.join(cm.REPO, "spec", "taxonomy.md")
        with open(taxonomy_path, "r", encoding="utf-8") as fh:
            text = fh.read()
        start = text.index("### MCP Tools to Workflow Family Mapping")
        section = text[start:].split("\n\n", 2)[1]
        index_tools = {t["standardName"] for t in self.index["tools"]}
        table_tools = re.findall(r"^\| `([a-z0-9_]+)`", section, flags=re.MULTILINE)
        self.assertTrue(table_tools, "expected tool rows in taxonomy mapping table")
        for tool in table_tools:
            self.assertIn(tool, index_tools, f"taxonomy table lists '{tool}' missing from index.json")

    def test_resources_served_prose_matches_implemented_families(self):
        import re

        resources_path = os.path.join(cm.REPO, "spec", "resources.md")
        with open(resources_path, "r", encoding="utf-8") as fh:
            text = fh.read()
        match = re.search(
            r"As of this writing\s+the reference serves the (.*?)\s+families under the URIs above\.",
            text,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(match, "expected served-families sentence in spec/resources.md")
        served_prose = {
            " ".join(name.split()).lower()
            for name in re.findall(r"\*\*([^*]+)\*\*", match.group(1))
        }
        implemented = {
            r["family"].lower()
            for r in self.index["resources"]
            if r.get("implementationStatus") == "implemented"
        }
        self.assertEqual(served_prose, implemented)

    def _read_repo_file(self, *parts):
        with open(os.path.join(cm.REPO, *parts), "r", encoding="utf-8") as fh:
            return fh.read()

    def test_conformance_does_not_reference_removed_draft_tools(self):
        import re

        text = self._read_repo_file("spec", "conformance.md")
        removed = (
            "preview_app",
            "refine_map",
            "compose_mixed_protocol_map",
            "preview_map",
        )
        for name in removed:
            matches = re.findall(rf"`{name}`", text)
            self.assertEqual(matches, [], f"spec/conformance.md still references removed tool '{name}'")

    def test_clarify_intent_index_notes_record_reference_gaps(self):
        tools = {t["standardName"]: t for t in self.index["tools"]}
        notes = tools["clarify_intent"].get("notes", "")
        self.assertIn("questionId", notes)
        self.assertIn("unknown", notes.lower())
        self.assertIn("budget", notes.lower())

    def test_execute_plan_documents_agent_proposal_receipt(self):
        tools = {t["standardName"]: t for t in self.index["tools"]}
        self.assertIn("proposal", tools["execute_plan"].get("notes", "").lower())
        planning = self._read_repo_file("spec", "planning.md")
        self.assertIn("proposal", planning.split("### 5.2 Handoff Operation", 1)[1].split("### 5.3", 1)[0].lower())
        schema = cm.load_json(
            os.path.join(cm.REPO, "spec", "schemas", "tools", "execute_plan.schema.json")
        )
        self.assertIn("proposal", schema["description"].lower())

    def test_plan_schemas_scope_step_kinds_to_analyze(self):
        tools = {t["standardName"]: t for t in self.index["tools"]}
        self.assertIn("AnalysisPlan", tools["validate_plan"].get("notes", ""))
        self.assertIn("PublishingPlan", tools["execute_plan"].get("notes", ""))
        for name in ("validate_plan.schema.json", "execute_plan.schema.json"):
            schema = cm.load_json(os.path.join(cm.REPO, "spec", "schemas", "tools", name))
            self.assertNotIn("Argument shape for the validate_plan tool (Analyze, Publish Data", schema["description"])
            self.assertNotIn("Argument shape for the execute_plan tool (Analyze, Publish Data", schema["description"])
            self.assertIn("PublishingPlan", schema["description"])

    def test_plan_tools_are_v1_only_for_families_their_schemas_accept(self):
        analyze_step_kinds = ["QueryFeatures", "Geoprocess", "Aggregate", "RenderMap", "Export"]
        taxonomy = self._read_repo_file("spec", "taxonomy.md")
        for tool in ("validate_plan", "execute_plan"):
            with self.subTest(tool=tool):
                schema = cm.load_json(os.path.join(cm.REPO, "spec", "schemas", "tools", f"{tool}.schema.json"))
                self.assertEqual(schema["$defs"]["planStepKind"]["enum"], analyze_step_kinds)
                self.assertIn(f"| `{tool}` | v1 | deferred | deferred |", taxonomy)
        for capability in ("Plan validation", "Plan execution"):
            self.assertIn(f"| {capability} | v1 | deferred | deferred | deferred |", taxonomy)
        conformance = self._read_repo_file("spec", "conformance.md")
        self.assertIn("Tool fixtures for `validate_plan` (Analyze only;", conformance)
        planning = self._read_repo_file("spec", "planning.md")
        self.assertIn("`validate_plan` and `execute_plan` are v1 only for Analyze", planning)
        self.assertNotIn("through `validate_plan` or direct family tools", planning + conformance)

    def test_execute_plan_documents_idempotency_gap(self):
        tools = {t["standardName"]: t for t in self.index["tools"]}
        notes = tools["execute_plan"].get("notes", "")
        self.assertIn("idempotencyKey", notes)
        self.assertIn("(intentId, planId)", notes)
        schema = cm.load_json(
            os.path.join(cm.REPO, "spec", "schemas", "tools", "execute_plan.schema.json")
        )
        self.assertIn("(intentId, planId)", schema["description"])

    def test_docs_do_not_offer_withdrawn_profiles(self):
        adopters = self._read_repo_file("ADOPTERS.md")
        self.assertNotIn("`mutation` if you offer", adopters)
        self.assertIn("eo-gpu", adopters)

        governance = self._read_repo_file("GOVERNANCE.md")
        self.assertNotIn("additive profiles (`mutation`, `analysis`,", governance)
        self.assertNotIn("as `edit_features` did", governance)

        taxonomy = self._read_repo_file("spec", "taxonomy.md")
        self.assertNotIn("is admitted only as the opt-in **`mutation` conformance", taxonomy)

        adr_index = self._read_repo_file("docs", "adr", "README.md")
        self.assertIn("profile withdrawn", adr_index.lower())

    def test_certification_readme_lists_all_workflow_prepare_and_vector_steps(self):
        import re

        workflow = self._read_repo_file(".github", "workflows", "mcp-producer-source-controls.yml")
        readme = self._read_repo_file("certification", "README.md")
        expected = sorted(
            set(re.findall(r"npm run prepare:[a-z0-9-]+", workflow))
            | set(re.findall(r"python3 generate-offline-[a-z0-9-]+-vector\.py", workflow))
        )
        self.assertTrue(expected, "expected prepare/vector steps in workflow")
        for command in expected:
            self.assertIn(command, readme, f"certification/README.md is missing '{command}'")


if __name__ == "__main__":
    unittest.main()

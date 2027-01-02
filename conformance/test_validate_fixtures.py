"""Regression tests for the fixture validator and the bundled fixture corpus."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
VALIDATOR = REPO / "conformance" / "fixtures" / "validate.py"
SOLVE_ROUTE = json.loads(
    (REPO / "conformance/fixtures/tools/solve_route/solve_route.json").read_text(encoding="utf-8"))


def run_validator(*arguments, validator=VALIDATOR):
    return subprocess.run([sys.executable, str(validator), *map(str, arguments)],
                          capture_output=True, text=True, check=False)


class GivenPathsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def write(self, name, document):
        path = self.folder / name
        path.write_text(document if isinstance(document, str) else json.dumps(document), encoding="utf-8")
        return path

    def assert_refused(self, message, *arguments):
        result = run_validator("--strict", *arguments)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stderr)

    def test_only_the_given_files_and_folders_are_checked(self):
        path = self.write("route.json", SOLVE_ROUTE)
        for argument in (path, self.folder):
            result = run_validator("--strict", argument)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("checked 1 fixtures", result.stdout)

    def test_a_given_fixture_with_wrong_inputs_fails(self):
        fixture = {**SOLVE_ROUTE, "inputs": {"stops": "not a list"}}
        self.assert_refused("inputs failed validation", self.write("route.json", fixture))

    def test_a_path_or_option_that_cannot_be_used_is_refused(self):
        self.assert_refused("no such file or folder", self.folder / "absent.json")
        self.assert_refused("unrecognized arguments", "--strcit")
        self.assert_refused("not a .json file", self.write("route.yaml", "id: route"))
        self.assert_refused("invalid JSON", self.write("broken.json", "{"))

    def test_a_run_that_checks_nothing_fails(self):
        self.assert_refused("no .json file in this folder", self.folder)

    def test_a_given_folder_without_fixtures_fails_beside_a_good_fixture(self):
        empty = self.folder / "empty"
        empty.mkdir()
        self.assert_refused(f"{empty}: no .json file in this folder", self.write("route.json", SOLVE_ROUTE), empty)

    def test_a_file_that_looks_like_a_fixture_is_not_skipped_silently(self):
        self.write("route.json", SOLVE_ROUTE)
        for name in ("ROUTE.JSON", "route.jsonc", "route.json.bak"):
            skipped = self.write(name, SOLVE_ROUTE)
            self.assert_refused(f"{skipped}: not a .json file", self.folder)
            skipped.unlink()

    def test_a_document_without_the_full_envelope_fails(self):
        for field in ("id", "schemaRef", "inputs", "expected", "canonicalRefs"):
            fixture = copy.deepcopy(SOLVE_ROUTE)
            del fixture[field]
            self.assert_refused(f"missing {field}", self.write("route.json", fixture))
        self.assert_refused("not a fixture object", self.write("route.json", []))

    def test_an_expected_shape_outside_the_specification_fails(self):
        self.assert_refused("expected 'tool_call'", self.write("route.json", {**SOLVE_ROUTE, "expected": "tool_call"}))

    def test_a_schema_outside_the_published_tree_is_refused(self):
        for reference in ("../../package.json", "/etc/hostname", "tools/absent.schema.json", "tools", 7):
            self.assert_refused("schemaRef not found", self.write("route.json", {**SOLVE_ROUTE, "schemaRef": reference}))

    def test_nonstandard_json_constants_are_refused(self):
        raw = json.dumps({**SOLVE_ROUTE, "inputs": {**SOLVE_ROUTE["inputs"], "bad": "__NAN__"}}).replace('"__NAN__"', "NaN", 1)
        self.assert_refused("invalid JSON", self.write("nan.json", raw))

    def test_date_time_and_uri_formats_are_validated(self):
        ops_health_base = json.loads(
            (REPO / "conformance/fixtures/resources/ops-health/ops-health.json").read_text(encoding="utf-8")
        )
        for bad_dt in ("not-a-timestamp", "2026-08-12 10:00:00Z", "2026-08-12T10:00:00", "2026-13-40T00:00:00Z"):
            with self.subTest(bad_dt=bad_dt):
                fx = copy.deepcopy(ops_health_base)
                fx["inputs"]["generatedAt"] = bad_dt
                self.assert_refused("inputs failed validation", self.write("dt.json", fx))

        stac_base = json.loads(
            (REPO / "conformance/fixtures/tools/search_stac_catalog/search_stac_catalog_result.json").read_text(
                encoding="utf-8"
            )
        )
        for bad_uri in ("not a uri", "://missing-scheme", "https://example.com/has space", "http://[unclosed"):
            with self.subTest(bad_uri=bad_uri):
                fx = copy.deepcopy(stac_base)
                fx["inputs"]["items"][0]["selfHref"] = bad_uri
                self.assert_refused("inputs failed validation", self.write("uri.json", fx))

    def test_non_dict_schema_is_reported_cleanly(self):
        import importlib.util
        from unittest import mock

        spec = importlib.util.spec_from_file_location("fixture_validator_mod", VALIDATOR)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        bad_schema = self.write("bad.schema.json", "[]")
        with mock.patch.object(mod, "SCHEMA_ROOT", self.folder):
            _schemas, errors = mod.load_schemas()
        self.assertTrue(any(str(bad_schema) in err and "object" in err for err in errors), errors)


class BundledCorpusTest(unittest.TestCase):
    def test_every_implemented_tool_has_an_input_fixture(self):
        result = run_validator("--strict")
        self.assertEqual(result.returncode, 0, result.stderr)
        index = json.loads((REPO / "spec/schemas/index.json").read_text(encoding="utf-8"))
        checked_schemas = {json.loads(path.read_text(encoding="utf-8"))["schemaRef"]
                           for path in (REPO / "conformance/fixtures").rglob("*.json")}
        self.assertEqual([], [tool["standardName"] for tool in index["tools"]
                              if tool["implementationStatus"] == "implemented" and tool["schema"] not in checked_schemas])

    def test_plan_steps_name_processes_by_their_catalog_id(self):
        for path in (REPO / "conformance/fixtures").rglob("*.json"):
            fixture = json.loads(path.read_text(encoding="utf-8"))
            for step in (fixture["inputs"].get("plan") or {}).get("steps", []):
                if "processId" in step:
                    self.assertRegex(step["processId"], r"^[a-z]+(\.[a-z_]+)+$", path)
                if step.get("processId") == "geometry.buffer":
                    self.assertLessEqual({"wkb", "srid", "distance"}, set(step["inputs"]), path)


if __name__ == "__main__":
    unittest.main()

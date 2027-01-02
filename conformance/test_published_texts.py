"""The published documents describe the same surface as the index, the schemas and the manifest."""
import copy
import json
from pathlib import Path
import re
import tempfile
import unittest

from conformance import check_manifest

REPO = Path(__file__).resolve().parents[1]
APPROVAL_GATED_TOOLS = {"execute_plan", "publish_result", "publish_service", "ingest_dataset",
                        "apply_style_preset", "cancel_job", "propose_rollback"}
ERROR_KINDS = {"ValidationFailed", "AuthorizationDenied", "ApprovalRequired", "UnknownDataset", "UnknownProcess",
               "PreconditionFailed", "ExecutionFailed", "Conflict", "Timeout", "Cancelled", "OutputBindingFailed"}


def read(path):
    return (REPO / path).read_text(encoding="utf-8")


def section(path, start, end):
    return read(path).split(start, 1)[1].split(end, 1)[0]


def property_names(schema):
    """Every property name that a schema declares, at any depth."""
    if isinstance(schema, list):
        return {name for item in schema for name in property_names(item)}
    if not isinstance(schema, dict):
        return set()
    declared = schema.get("properties")
    names = set(declared) if isinstance(declared, dict) else set()
    return names.union(*(property_names(value) for value in schema.values()))


class IndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads(read("spec/schemas/index.json"))
        cls.manifest = json.loads(read("conformance/manifests/honua.manifest.json"))
        cls.tools = {tool["standardName"] for tool in cls.index["tools"]}

    def test_the_index_names_every_schema_file(self):
        root = REPO / "spec" / "schemas"
        published = {path.relative_to(root).as_posix() for path in root.rglob("*.schema.json")}
        named = set(re.findall(r'(?:[Ss]chema)": "([^"]+\.schema\.json)"', json.dumps(self.index)))
        self.assertEqual(published, named)

    def test_a_result_schema_is_a_field_and_not_only_a_note(self):
        for tool in self.index["tools"]:
            result = tool["schema"].replace(".schema.json", ".result.schema.json")
            if (REPO / "spec/schemas" / result).exists():
                self.assertEqual(result, tool.get("resultSchema"), tool["standardName"])

    def test_removed_tools_are_gone(self):
        served = {tool["standardName"] for tool in self.manifest["tools"]}
        for name in ("plan_analysis", "create_map", "create_app", "preview_content", "edit_features", "buffer_features"):
            self.assertNotIn(name, self.tools)
            self.assertNotIn(name, served)

    def published_names(self):
        """Current names by the kind that the third column of a rename table gives them."""
        root = REPO / "spec" / "schemas"
        schemas = {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8") for path in root.rglob("*.schema.json")}
        fields = {name for text in schemas.values() for name in property_names(json.loads(text))}
        return {"tool": self.tools, "resource family": {r["family"] for r in self.index["resources"]},
                "schema": set(schemas), "field": fields}

    def assert_renames_are_published(self, renamed):
        rows = [line for line in renamed.splitlines() if line.startswith("|") and not line.startswith("|---")]
        published = self.published_names()
        kind_column = None
        for row in rows:
            former, current, last = (cell.strip() for cell in row.strip("|").split("|"))
            if former == "Former name":
                kind_column = last
                continue
            kind = last if kind_column == "Kind" else "field"
            self.assertIn(kind, published, f"unknown kind: {row}")
            self.assertRegex(current, r"^`[^`]+`$", f"replacement is not a quoted name: {row}")
            self.assertIn(current.strip("`"), published[kind], f"replacement is not published: {row}")
        self.assertTrue(rows, "the registry has no rename rows")

    def test_every_rename_in_the_registry_points_to_a_published_name(self):
        self.assert_renames_are_published(section("spec/retired-names.md", "## Renamed", "## Removed"))

    def test_a_wrong_rename_row_is_refused(self):
        kinds = "| Former name | Current name | Kind |\n|---|---|---|\n"
        places = "| Former name | Current name | Where |\n|---|---|---|\n"
        for table in (kinds + "| `old` | `create_map` | tool |", kinds + "| `old` | `query_features` | tools |",
                      kinds + "| `old` | query_features | tool |", kinds + "| `old` | `interactivity` | conformance profile |",
                      places + "| `layerId` | `noSuchField` | `query_features` input |"):
            with self.subTest(table=table), self.assertRaises(AssertionError):
                self.assert_renames_are_published(table)

    def test_the_reference_manifest_serves_styles(self):
        self.assertIn({"family": "Style", "uriForm": "honua://styles/{style_id}"}, self.manifest["resources"])
        served, known_gaps = re.search(
            r"the reference serves the (.+?)families under the URIs above(.+?)known-gaps",
            read("spec/resources.md"), re.DOTALL).groups()
        self.assertIn("**Style**", served)
        self.assertNotIn("**Style**", known_gaps)

    def test_the_base_level_needs_the_tools_that_change_something(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["tools"] = [tool for tool in manifest["tools"] if tool["standardName"] not in APPROVAL_GATED_TOOLS]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "reading-only.manifest.json")
            path.write_text(json.dumps(manifest), encoding="utf-8")
            level, _errors, warnings, _stats = check_manifest.check_manifest(str(path), self.index)
        self.assertEqual("MAPPED", level)
        for tool in APPROVAL_GATED_TOOLS:
            self.assertIn(tool, " ".join(warnings))

    def test_base_is_not_called_read_only(self):
        for path in ("CONFORMANCE.md", "README.md", "GOVERNANCE.md", "AGENTS.md",
                     "spec/schemas/conformance/manifest.schema.json"):
            self.assertNotRegex(read(path), r"(?i)read-only\s+(?:floor|inspection projections)", path)
        for tool in APPROVAL_GATED_TOOLS:
            self.assertIn(f"`{tool}`", section("CONFORMANCE.md", "| **base** |", "\n"), tool)


class ErrorKindTest(unittest.TestCase):
    def test_the_schema_and_both_documents_list_every_kind(self):
        schema = json.loads(read("spec/schemas/common/geoprocessing-error.schema.json"))
        self.assertEqual(ERROR_KINDS, set(schema["properties"]["kind"]["enum"]))
        for path, start, end in (("spec/resources.md", "`GeoprocessingErrorKind` (", ")"),
                                 ("spec/planning.md", "`GeoprocessingError.kind` vocabulary (", ")")):
            self.assertEqual(ERROR_KINDS, set(re.findall(r"`(\w+)`", section(path, start, end))), path)


class ReferenceServerLinkTest(unittest.TestCase):
    def test_no_document_points_to_a_place_the_server_does_not_have(self):
        for path in REPO.rglob("*.md"):
            if {"node_modules", "test_published_texts.py"} & set(path.parts):
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("docs/internal/contributor/adr", text, path)
            self.assertNotIn("honua://published-services/{encodedServiceId}/layers", text, path)

    def test_layer_fields_are_read_through_the_describe_tool(self):
        documents = [REPO / "spec/resources.md", REPO / "spec/conformance.md", *(REPO / "skills").glob("*/SKILL.md")]
        for path in documents:
            for paragraph in re.split(r"\n\s*\n|\n(?=[-|]|\d+\. )", path.read_text(encoding="utf-8")):
                if "`list_layers`" in paragraph and re.search(r"\bfields?\b", paragraph):
                    self.assertIn("`honua_describe_layer`", paragraph, path)

    def test_the_style_section_describes_the_served_document(self):
        styles = section("spec/resources.md", "### `honua://styles/{style_id}`", "\n### ")
        self.assertNotIn("contentType", styles)
        self.assertNotIn("storageRef", styles)


class CheckerDependencyTest(unittest.TestCase):
    def test_no_document_says_that_the_manifest_checker_runs_without_packages(self):
        self.assertNotIn("The checker is pure-stdlib", read("CONFORMANCE.md"))
        self.assertNotIn("The checkers are pure-stdlib", read("README.md"))
        self.assertNotIn("Without them the checkers still run", read("AGENTS.md"))
        self.assertNotIn("check_manifest.py\n# can only run", read("conformance/requirements.txt"))


if __name__ == "__main__":
    unittest.main()

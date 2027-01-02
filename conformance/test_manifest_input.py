"""The manifest check reports malformed input as findings."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from conformance import check_manifest


class ManifestInputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = check_manifest.load_json(check_manifest.INDEX_PATH)
        cls.reference = check_manifest.load_json(Path(check_manifest.MANIFEST_DIR) / "honua.manifest.json")

    def setUp(self):
        self.manifest = copy.deepcopy(self.reference)

    def assert_refused(self, finding, text=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.manifest.json"
            path.write_text(json.dumps(self.manifest) if text is None else text, encoding="utf-8")
            level, errors, _warnings, _stats = check_manifest.check_manifest(path, self.index, strict=True)
        self.assertEqual(level, "FAIL")
        self.assertTrue(any(finding in error for error in errors), errors)

    def test_a_json_constant_outside_the_standard_is_refused(self):
        self.assert_refused("non-standard JSON constant 'NaN'", '{"tools": NaN}')

    def test_a_root_that_is_not_an_object_is_refused(self):
        self.assert_refused("manifest root must be a JSON object", "[]")

    def test_profiles_given_as_a_string_are_refused(self):
        self.manifest["implementation"]["profiles"] = "eo-gpu"
        self.assert_refused("must be a list of strings")

    def test_a_name_that_is_not_a_string_is_refused(self):
        for collection, field in (("tools", "standardName"), ("tools", "advertisedName"), ("resources", "family")):
            for wrong in ([], {}):
                with self.subTest(field=field, wrong=wrong):
                    self.manifest = copy.deepcopy(self.reference)
                    self.manifest[collection][0][field] = wrong
                    self.assert_refused(f"{collection}[0] must have")

    def test_an_entry_listed_twice_is_refused(self):
        for collection, finding in (("tools", "duplicate advertised tool name"), ("resources", "duplicate resource family")):
            with self.subTest(collection=collection):
                self.manifest[collection].append(self.manifest[collection][0])
                self.assert_refused(finding)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Regression tests for the attribution workflow."""
from pathlib import Path
import re
import unittest

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "attribution.yml"


class AttributionWorkflowTest(unittest.TestCase):
    def test_an_edited_pull_request_text_is_checked_again(self) -> None:
        trigger = WORKFLOW.read_text(encoding="utf-8").split("on:\n", 1)[1].split("permissions:", 1)[0]
        types = re.search(r"types: \[(.+)\]", trigger)
        self.assertIsNotNone(types, trigger)
        self.assertEqual({"opened", "synchronize", "reopened", "edited"}, set(types.group(1).split(", ")))


if __name__ == "__main__":
    unittest.main()

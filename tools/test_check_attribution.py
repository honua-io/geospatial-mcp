#!/usr/bin/env python3
"""Regression tests for the attribution workflow and checker."""
from pathlib import Path
import re
import subprocess
import unittest
from unittest import mock

from tools import check_attribution

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "attribution.yml"


class AttributionWorkflowTest(unittest.TestCase):
    def test_an_edited_pull_request_text_is_checked_again(self) -> None:
        trigger = WORKFLOW.read_text(encoding="utf-8").split("on:\n", 1)[1].split("permissions:", 1)[0]
        types = re.search(r"types: \[(.+)\]", trigger)
        self.assertIsNotNone(types, trigger)
        self.assertEqual({"opened", "synchronize", "reopened", "edited"}, set(types.group(1).split(", ")))


class AttributionCheckerHardeningTest(unittest.TestCase):
    def test_rev_range_option_injection_is_rejected(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            list(check_attribution.commit_messages("--all"))
        self.assertEqual(ctx.exception.code, 2)

    def test_git_log_uses_timeout_and_handles_timeout_expired(self) -> None:
        with mock.patch.object(
            check_attribution.subprocess,
            "check_output",
            side_effect=subprocess.TimeoutExpired(cmd="git", timeout=30),
        ) as mocked:
            with self.assertRaises(SystemExit) as ctx:
                list(check_attribution.commit_messages("HEAD~1..HEAD"))
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("timeout", mocked.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()

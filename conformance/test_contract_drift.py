"""Regression tests for conformance/check_contract_drift.py and its CI workflow."""
from __future__ import annotations

from datetime import date
import hashlib
import io
import json
from pathlib import Path
from contextlib import redirect_stderr, redirect_stdout
import tempfile
import unittest
from unittest import mock

from conformance import check_contract_drift

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "contract-drift.yml"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _build_fixture(root: Path, *, pinned_at: str = "2026-12-15", max_days: int = 30) -> Path:
    data_dir = root / "contracts"
    data_dir.mkdir(parents=True)
    payload = b'{"version":"1.0"}\n'
    (data_dir / "a.json").write_bytes(payload)
    manifest = {
        "format": check_contract_drift.MANIFEST_FORMAT,
        "defaultMaxStalenessDays": max_days,
        "groups": [
            {
                "id": "sample",
                "sourceRepository": "honua-io/geospatial-mcp",
                "pinnedAt": pinned_at,
                "scan": {"roots": ["contracts"], "suffixes": [".json"], "recursive": True},
                "files": {"contracts/a.json": _sha(payload)},
            }
        ],
    }
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path


class ContractDriftTests(unittest.TestCase):
    def test_live_manifest_matches_current_trunk_bytes(self) -> None:
        checked, errors = check_contract_drift.verify_manifest(
            check_contract_drift.DEFAULT_MANIFEST,
            REPO_ROOT,
        )
        self.assertGreater(checked, 100)
        self.assertEqual(errors, [])

    def test_corrupted_byte_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = _build_fixture(root)
            (root / "contracts" / "a.json").write_bytes(b'{"version":"1.1"}\n')
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = check_contract_drift.main(["--manifest", str(manifest), "--repo-root", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("checksum drift for contracts/a.json", err.getvalue())

    def test_missing_file_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = _build_fixture(root)
            (root / "contracts" / "a.json").unlink()
            _, errors = check_contract_drift.verify_manifest(manifest, root)
            self.assertTrue(any("missing file: contracts/a.json" in item for item in errors))

    def test_unmanifested_file_in_scanned_directory_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = _build_fixture(root)
            (root / "contracts" / "b.json").write_bytes(b"{}\n")
            _, errors = check_contract_drift.verify_manifest(manifest, root)
            self.assertTrue(any("unmanifested file on disk: contracts/b.json" in item for item in errors))

    def test_path_traversal_and_invalid_digest_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = root / "manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "format": check_contract_drift.MANIFEST_FORMAT,
                        "defaultMaxStalenessDays": 30,
                        "groups": [
                            {
                                "id": "bad",
                                "sourceRepository": "honua-io/geospatial-mcp",
                                "pinnedAt": "2026-12-15",
                                "files": {
                                    "../escape.json": "a" * 64,
                                    "ok.json": "not-a-sha",
                                },
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            _, errors = check_contract_drift.verify_manifest(manifest_path, root)
            self.assertTrue(any("unsafe file path" in item for item in errors))
            self.assertTrue(any("invalid SHA-256 digest" in item for item in errors))

    def test_staleness_check_enforced_only_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = _build_fixture(root, pinned_at="2026-10-01", max_days=30)
            _, default_errors = check_contract_drift.verify_manifest(manifest, root)
            self.assertEqual(default_errors, [])
            _, stale_errors = check_contract_drift.verify_manifest_and_staleness(
                manifest, root, as_of=date(2026, 12, 22)
            )
            self.assertTrue(any("is stale" in item for item in stale_errors))
            _, future_errors = check_contract_drift.verify_manifest_and_staleness(
                manifest, root, as_of=date(2026, 9, 1)
            )
            self.assertTrue(any("in the future" in item for item in future_errors))

    def test_empty_groups_and_missing_manifest_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, missing = check_contract_drift.verify_manifest(root / "missing.json", root)
            self.assertTrue(any("cannot read provenance manifest" in item for item in missing))
            empty = root / "empty.json"
            empty.write_text(
                json.dumps({"format": check_contract_drift.MANIFEST_FORMAT, "defaultMaxStalenessDays": 30, "groups": []}),
                encoding="utf-8",
            )
            _, empty_errors = check_contract_drift.verify_manifest(empty, root)
            self.assertTrue(any("non-empty 'groups'" in item for item in empty_errors))

    def test_symlink_escaping_repo_root_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as outer_dir, tempfile.TemporaryDirectory() as repo_dir:
            outside_file = Path(outer_dir) / "secret.json"
            outside_payload = b'{"outside":true}\n'
            outside_file.write_bytes(outside_payload)
            root = Path(repo_dir)
            contracts = root / "contracts"
            contracts.mkdir()
            (contracts / "link.json").symlink_to(outside_file)
            manifest = root / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "format": check_contract_drift.MANIFEST_FORMAT,
                        "defaultMaxStalenessDays": 30,
                        "groups": [
                            {
                                "id": "sym",
                                "sourceRepository": "honua-io/geospatial-mcp",
                                "pinnedAt": "2026-12-15",
                                "scan": {"roots": ["contracts"], "suffixes": [".json"], "recursive": True},
                                "files": {"contracts/link.json": _sha(outside_payload)},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            _, errors = check_contract_drift.verify_manifest(manifest, root)
            self.assertTrue(any("symlink" in item.lower() or "outside" in item.lower() for item in errors), errors)

    def test_a_symlink_loop_is_not_within_the_repository(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            loop = Path(directory) / "loop.json"
            loop.symlink_to(loop)
            with mock.patch.object(Path, "resolve", side_effect=RuntimeError("Symlink loop")):
                self.assertFalse(check_contract_drift._is_within_root(loop, Path(directory)))

    def test_symlink_scan_root_escaping_repo_root_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as outer_dir, tempfile.TemporaryDirectory() as repo_dir:
            outside_dir = Path(outer_dir) / "external"
            outside_dir.mkdir()
            (outside_dir / "leak.json").write_bytes(b"{}\n")
            root = Path(repo_dir)
            (root / "contracts").symlink_to(outside_dir)
            manifest = root / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "format": check_contract_drift.MANIFEST_FORMAT,
                        "defaultMaxStalenessDays": 30,
                        "groups": [
                            {
                                "id": "symroot",
                                "sourceRepository": "honua-io/geospatial-mcp",
                                "pinnedAt": "2026-12-15",
                                "scan": {"roots": ["contracts"], "suffixes": [".json"], "recursive": True},
                                "files": {"contracts/leak.json": _sha(b"{}\n")},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            _, errors = check_contract_drift.verify_manifest(manifest, root)
            self.assertTrue(any("outside" in item.lower() or "symlink" in item.lower() for item in errors), errors)

    def test_nonstandard_json_constant_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.json"
            manifest.write_text(
                '{"format":"honua.contract-provenance-manifest/v1","defaultMaxStalenessDays":NaN,"groups":[]}',
                encoding="utf-8",
            )
            _, errors = check_contract_drift.verify_manifest(manifest, root)
            self.assertTrue(any("not valid JSON" in item for item in errors), errors)


class ContractDriftWorkflowTests(unittest.TestCase):
    def test_workflow_runs_pr_drift_and_scheduled_staleness_fail_closed(self) -> None:
        workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
        self.assertIn("pull_request:", workflow)
        self.assertIn("branches: [trunk]", workflow)
        self.assertIn("schedule:", workflow)
        self.assertIn("python3 conformance/check_contract_drift.py", workflow)
        self.assertIn("--check-staleness", workflow)
        self.assertIn("tools.test_check_links", workflow)
        self.assertNotIn("continue-on-error", workflow)


if __name__ == "__main__":
    unittest.main()

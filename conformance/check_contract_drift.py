#!/usr/bin/env python3
"""Verify SHA-256 checksums, directory completeness, and staleness for contract provenance manifests.

Usage:
    python3 conformance/check_contract_drift.py [--manifest PATH] [--repo-root DIR]
                                                [--check-staleness] [--as-of YYYY-MM-DD]
Exit code 0 = all vendored contract and fixture files match their manifest checksums
             (and are within their staleness threshold when --check-staleness is set).
Exit code 1 = drift, missing/unmanifested file, malformed manifest, or staleness breach.
"""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys

HERE = Path(__file__).resolve().parent
DEFAULT_REPO_ROOT = HERE.parent
DEFAULT_MANIFEST = HERE / "provenance-manifest.json"
MANIFEST_FORMAT = "honua.contract-provenance-manifest/v1"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def _is_safe_relative(rel_path: str) -> bool:
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path:
        return False
    parts = PurePosixPath(rel_path).parts
    return bool(parts) and all(part not in ("", ".", "..") for part in parts)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_iso_date(raw: object, label: str) -> date:
    if not isinstance(raw, str):
        raise ValueError(f"{label} must be an ISO-8601 date string (YYYY-MM-DD)")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{label} is not a valid ISO-8601 date ({raw!r})") from exc


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _reject_json_constant(constant: str) -> None:
    raise ValueError(f"non-standard JSON constant {constant!r} is not allowed")


def _is_within_root(path: Path, repo_root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(repo_root.resolve())
    except (OSError, RuntimeError):
        return False


def _load_manifest(manifest_path: Path) -> tuple[dict[str, object] | None, list[str]]:
    try:
        manifest = json.loads(
            manifest_path.read_text(encoding="utf-8"),
            parse_constant=_reject_json_constant,
        )
    except OSError as exc:
        return None, [f"cannot read provenance manifest {manifest_path}: {exc}"]
    except ValueError as exc:
        return None, [f"provenance manifest {manifest_path} is not valid JSON: {exc}"]
    if not isinstance(manifest, dict) or manifest.get("format") != MANIFEST_FORMAT:
        return None, [f"provenance manifest format must be {MANIFEST_FORMAT!r}"]
    return manifest, []


def _discover_group_files(repo_root: Path, group_id: str, scan: dict[str, object]) -> set[str]:
    roots = scan.get("roots")
    if not isinstance(roots, list) or not roots or not all(isinstance(r, str) for r in roots):
        raise ValueError(f"group {group_id!r} scan.roots must be a non-empty list of strings")
    suffixes = scan.get("suffixes", [".json"])
    if not isinstance(suffixes, list) or not suffixes or not all(isinstance(s, str) and s for s in suffixes):
        raise ValueError(f"group {group_id!r} scan.suffixes must be a non-empty list of strings")
    recursive = scan.get("recursive", True)
    if not isinstance(recursive, bool):
        raise ValueError(f"group {group_id!r} scan.recursive must be a boolean")

    repo_root_resolved = repo_root.resolve()
    discovered: set[str] = set()
    for root_rel in roots:
        if not _is_safe_relative(root_rel):
            raise ValueError(f"group {group_id!r} scan root is not a safe relative path: {root_rel!r}")
        root_path = repo_root / root_rel
        if not _is_within_root(root_path, repo_root_resolved):
            raise ValueError(f"group {group_id!r} scan root resolves outside repository root: {root_rel!r}")
        if not root_path.is_dir():
            raise ValueError(f"group {group_id!r} scan root does not exist: {root_rel}")
        iterator = root_path.rglob("*") if recursive else root_path.iterdir()
        for candidate in iterator:
            if not _is_within_root(candidate, repo_root_resolved):
                raise ValueError(
                    f"group {group_id!r} scan entry resolves outside repository root: "
                    f"{candidate.relative_to(repo_root).as_posix()!r}"
                )
            if candidate.is_file() and any(candidate.name.endswith(suffix) for suffix in suffixes):
                discovered.add(candidate.relative_to(repo_root).as_posix())
    return discovered


def _validate_group_metadata(
    group: dict[str, object],
    group_id: str,
    default_max_days: int | None,
) -> tuple[date | None, int | None, list[str]]:
    errors: list[str] = []
    if not isinstance(group.get("sourceRepository"), str) or not group["sourceRepository"]:
        errors.append(f"group {group_id!r} is missing 'sourceRepository'")
    source_sha = group.get("sourceSha")
    if source_sha is not None and (not isinstance(source_sha, str) or not COMMIT_SHA_RE.match(source_sha)):
        errors.append(f"group {group_id!r} sourceSha must be a 40-char lowercase hex commit SHA")
    try:
        pinned_at = _parse_iso_date(group.get("pinnedAt"), f"group {group_id!r} pinnedAt")
    except ValueError as exc:
        errors.append(str(exc))
        pinned_at = None
    max_days = group.get("maxStalenessDays", default_max_days)
    if not _is_positive_int(max_days):
        errors.append(f"group {group_id!r} maxStalenessDays must be a positive integer")
        return pinned_at, None, errors
    return pinned_at, max_days, errors


def _check_group_staleness(group_id: str, pinned_at: date | None, max_days: int | None, as_of: date) -> list[str]:
    if pinned_at is None or max_days is None:
        return []
    age_days = (as_of - pinned_at).days
    if age_days < 0:
        return [f"group {group_id!r} pinnedAt {pinned_at.isoformat()} is in the future relative to {as_of.isoformat()}"]
    if age_days > max_days:
        return [f"group {group_id!r} is stale: pinned {pinned_at.isoformat()} ({age_days} days old > max {max_days} days)"]
    return []


def _verify_group_files(repo_root: Path, group_id: str, files: object) -> tuple[int, set[str], list[str]]:
    if not isinstance(files, dict) or not files:
        return 0, set(), [f"group {group_id!r} must declare a non-empty 'files' checksum map"]
    checked = 0
    manifested: set[str] = set()
    errors: list[str] = []
    for rel_path, expected in files.items():
        if not isinstance(rel_path, str) or not _is_safe_relative(rel_path):
            errors.append(f"group {group_id!r} has unsafe file path {rel_path!r}")
            continue
        if not isinstance(expected, str) or not SHA256_RE.match(expected):
            errors.append(f"group {group_id!r} file {rel_path!r} has invalid SHA-256 digest {expected!r}")
            continue
        manifested.add(rel_path)
        full_path = repo_root / rel_path
        if not _is_within_root(full_path, repo_root.resolve()):
            errors.append(f"group {group_id!r} file {rel_path!r} resolves outside repository root")
            continue
        if not full_path.is_file():
            errors.append(f"group {group_id!r} missing file: {rel_path}")
            continue
        actual = _sha256_file(full_path)
        checked += 1
        if actual != expected:
            errors.append(f"group {group_id!r} checksum drift for {rel_path}: expected {expected}, got {actual}")
    return checked, manifested, errors


def _verify_group_scan(repo_root: Path, group_id: str, scan: object, manifested: set[str]) -> list[str]:
    if scan is None:
        return []
    if not isinstance(scan, dict):
        return [f"group {group_id!r} 'scan' must be an object"]
    try:
        discovered = _discover_group_files(repo_root, group_id, scan)
    except ValueError as exc:
        return [str(exc)]
    return [f"group {group_id!r} unmanifested file on disk: {path}" for path in sorted(discovered - manifested)]


def _verify_group(
    repo_root: Path,
    group: dict[str, object],
    default_max_days: int | None,
    as_of: date | None,
) -> tuple[int, list[str]]:
    group_id = str(group["id"])
    pinned_at, max_days, errors = _validate_group_metadata(group, group_id, default_max_days)
    if as_of is not None:
        errors.extend(_check_group_staleness(group_id, pinned_at, max_days, as_of))
    checked, manifested, file_errors = _verify_group_files(repo_root, group_id, group.get("files"))
    errors.extend(file_errors)
    if manifested or file_errors == []:
        errors.extend(_verify_group_scan(repo_root, group_id, group.get("scan"), manifested))
    return checked, errors


def _run_verification(manifest_path: Path, repo_root: Path, as_of: date | None) -> tuple[int, list[str]]:
    manifest, errors = _load_manifest(manifest_path)
    if manifest is None:
        return 0, errors

    raw_default = manifest.get("defaultMaxStalenessDays")
    default_max_days = raw_default if _is_positive_int(raw_default) else None
    if default_max_days is None:
        errors.append("defaultMaxStalenessDays must be a positive integer")

    groups = manifest.get("groups")
    if not isinstance(groups, list) or not groups:
        return 0, errors + ["provenance manifest must define a non-empty 'groups' list"]

    seen_ids: set[str] = set()
    files_checked = 0
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            errors.append(f"groups[{index}] must be an object")
            continue
        group_id = group.get("id")
        if not isinstance(group_id, str) or not group_id:
            errors.append(f"groups[{index}] is missing a non-empty string 'id'")
            continue
        if group_id in seen_ids:
            errors.append(f"duplicate group id {group_id!r}")
            continue
        seen_ids.add(group_id)
        checked, group_errors = _verify_group(repo_root, group, default_max_days, as_of)
        files_checked += checked
        errors.extend(group_errors)
    return files_checked, errors


def verify_manifest(manifest_path: Path, repo_root: Path = DEFAULT_REPO_ROOT) -> tuple[int, list[str]]:
    """Verify checksums, metadata, and directory completeness for a provenance manifest."""
    return _run_verification(manifest_path, repo_root, as_of=None)


def verify_manifest_and_staleness(
    manifest_path: Path,
    repo_root: Path = DEFAULT_REPO_ROOT,
    as_of: date | None = None,
) -> tuple[int, list[str]]:
    """Verify checksums, metadata, directory completeness, and staleness against as_of (default today)."""
    return _run_verification(manifest_path, repo_root, as_of=as_of or date.today())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify contract provenance manifest checksums and staleness.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--repo-root", type=Path, default=DEFAULT_REPO_ROOT)
    parser.add_argument("--check-staleness", action="store_true")
    parser.add_argument("--as-of", type=str, default=None, help="Override date (YYYY-MM-DD) for staleness check")
    args = parser.parse_args(argv)

    manifest_path = args.manifest.resolve()
    repo_root = args.repo_root.resolve()
    if args.check_staleness:
        as_of: date | None = None
        if args.as_of is not None:
            try:
                as_of = _parse_iso_date(args.as_of, "--as-of")
            except ValueError as exc:
                print(f"CONTRACT DRIFT ERROR: {exc}", file=sys.stderr)
                return 1
        checked, errors = verify_manifest_and_staleness(manifest_path, repo_root, as_of=as_of)
        mode = "checksums and staleness"
    else:
        checked, errors = verify_manifest(manifest_path, repo_root)
        mode = "checksums"

    if errors:
        for error in errors:
            print(f"CONTRACT DRIFT ERROR: {error}", file=sys.stderr)
        print(f"Contract drift check failed ({len(errors)} error(s), {checked} file(s) checked).", file=sys.stderr)
        return 1
    print(f"Contract provenance verified ({checked} file(s), {mode}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

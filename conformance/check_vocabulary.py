#!/usr/bin/env python3
"""Retired-vocabulary guard for the geospatial-mcp standard.

Scans the tracked spec, schemas, fixtures, skills and docs for names that the
Honua vocabulary retires (canonical glossary: honua-server
docs/concepts/domain/README.md; shared policy: honua-server
scripts/ci/retired-terms.v1.json). A finding names the file, line, rule and
replacement.

The reference implementation serves the Map and App names too, so their
former resource URIs, identifiers, tool names and draft formats are findings
everywhere. Renamed names are retired outright, with no aliases. The CHANGELOG rename list and historical records are declared in
``conformance/retired-terms-allowlist.json`` with a reason; an exception names
the literal path, rule id and exact (stripped) line, so changing the line
invalidates it.

Usage:
    python3 conformance/check_vocabulary.py

Exit code 0 = clean, 1 = findings or stale exceptions.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, ".."))
ALLOWLIST_PATH = os.path.join(HERE, "retired-terms-allowlist.json")
SCANNED_SUFFIXES = (".md", ".json", ".py", ".mjs", ".yaml", ".yml")

# Former standard tool names, renamed outright (see the CHANGELOG rename list); neither
# spec/schemas/index.json nor the manifest checker accepts them.
RETIRED_TOOL_NAMES = (
    "create_map_package", "refine_map_package", "preview_map_package",
    "create_app_package", "preview_app_package", "validate_package", "preview_package",
)

RULES = [
    ("map-envelope", r"MapPackage(?![a-z])", "Map"),
    ("app-envelope", r"AppPackage(?![a-z])", "App"),
    ("studio-package-prose", r"(?i)\b(?:map|app)[ /-]packages?\b", "Map or App"),
    ("map-app-identifier", r"\b(?:map|app)(?:Package(?:Id|Kind|Status)?\b|_package_id\b)|\bpackage(?:Kind|Status)\b",
     "mapId, appId, kind or status"),
    ("map-app-family", r"\b(?:map|app)_package\b", "map or app"),
    ("map-app-wire-name", r"\bhonua_(?:create_)?(?:map|app)_package(?:\.v1)?\b",
     "nothing: the reference server removed these tools (honua-server ADR-0081)"),
    ("retired-tool-name",
     r"(?<![A-Za-z0-9_])(?:" + "|".join(RETIRED_TOOL_NAMES) + r")(?![A-Za-z0-9_])",
     "the current standard name (see the CHANGELOG rename list)"),
    ("composition-document", r"(?i)\bcomposition documents?\b", "Map or App document"),
    ("composition-profile", r"(?i)\bcomposition profile\b", "nothing: the profile was removed"),
    ("composition-profile-name", r"`composition`|\*\*composition\*\*", "nothing: the profile was removed"),
    ("composition-profile-value", r'"profiles?"\s*:\s*(?:\[[^\]]*)?"composition"', "nothing: the profile was removed"),
    ("hosted-layer", r"(?i)\bhosted layers?\b", "Layer"),
    ("serving-target", r"(?i)\bserving targets?\b", "Layer"),
    ("content-item", r"(?i)\bcontent items?\b", "the actual kind (Map, App, ...)"),
    ("portal-item", r"(?i)\bportal items?\b", "the actual kind (Map, App, ...)"),
    ("web-map", r"(?i)\bweb maps?\b", "Map"),
    ("vendor-type-name", r"(?i)\besri-feature-(?:service|layer)\b", "feature-service or feature-layer"),
    ("hosted-map", r"\bHostedMap\b", "Map"),
    ("api-key", r"\bHonuaApiToken\b", "API key"),
    ("graph-resource", r"\bMetadataV2Resource\b", "the actual kind; Dataset for data"),
    ("graph-publication", r"\bMetadataV2Publication\b", "Layer"),
    ("layer-membership", r"\bpublicationIds\b", "layerIds"),
    ("layer-type", r"\bpublicationType\b", "layerType"),
    ("workspace-grouping", r"(?i)\bworkspace grouping\b", "Folder"),
]
COMPILED_RULES = [(rule_id, re.compile(pattern), replacement)
                  for rule_id, pattern, replacement in RULES]

def load_allowlist(path=ALLOWLIST_PATH):
    with open(path, "r", encoding="utf-8") as fh:
        allowlist = json.load(fh)
    for entry in allowlist.get("excludedPaths", []) + allowlist.get("exceptions", []):
        if not entry.get("reason"):
            raise ValueError(f"allowlist entry without a reason: {entry}")
        if "*" in entry["path"]:
            raise ValueError(f"allowlist paths are literal, not wildcards: {entry['path']}")
    return allowlist


def tracked_files(repo=REPO):
    """Committed, staged and untracked-but-not-ignored files."""
    listing = subprocess.run(["git", "-C", repo, "ls-files", "-z", "--cached", "--others",
                              "--exclude-standard"], check=True,
                             capture_output=True).stdout.decode("utf-8")
    return [path for path in listing.split("\0") if path.endswith(SCANNED_SUFFIXES)]


def is_excluded(path, allowlist):
    return any(path == entry["path"] or path.startswith(entry["path"].rstrip("/") + "/")
               for entry in allowlist.get("excludedPaths", []))


def scan_text(path, text, allowlist):
    """Return findings for one file's text as (path, line number, rule id, replacement, line)."""
    excepted = {(entry["rule"], entry["line"])
                for entry in allowlist.get("exceptions", []) if entry["path"] == path}
    findings = []
    for number, line in enumerate(text.splitlines(), start=1):
        for rule_id, pattern, replacement in COMPILED_RULES:
            if rule_id == "composition-profile-value":
                continue  # Profile declarations may span several JSON lines.
            if (rule_id, line.strip()) not in excepted and pattern.search(line):
                findings.append((path, number, rule_id, replacement, line.strip()))
    for rule_id, pattern, replacement in COMPILED_RULES:
        if rule_id != "composition-profile-value":
            continue
        for match in pattern.finditer(text):
            number = text.count("\n", 0, match.start()) + 1
            line = text.splitlines()[number - 1].strip()
            if (rule_id, line) not in excepted:
                findings.append((path, number, rule_id, replacement, line))
    return sorted(findings, key=lambda finding: finding[1])


def scan_repo(repo=REPO, allowlist=None):
    allowlist = load_allowlist() if allowlist is None else allowlist
    findings = []
    for path in tracked_files(repo):
        if is_excluded(path, allowlist):
            continue
        full = os.path.join(repo, path)
        if not os.path.isfile(full):
            continue
        with open(full, "r", encoding="utf-8") as fh:
            findings.extend(scan_text(path, fh.read(), allowlist))
    return findings


def stale_exceptions(repo=REPO, allowlist=None):
    """Exceptions whose exact line is absent or does not trigger their rule."""
    allowlist = load_allowlist() if allowlist is None else allowlist
    patterns = {rule_id: pattern for rule_id, pattern, _replacement in COMPILED_RULES}
    stale = []
    for entry in allowlist.get("exceptions", []):
        full = os.path.join(repo, entry["path"])
        lines = []
        if os.path.isfile(full):
            with open(full, "r", encoding="utf-8") as fh:
                lines = [line.strip() for line in fh.read().splitlines()]
        pattern = patterns.get(entry["rule"])
        if (entry["line"] not in lines or pattern is None
                or not pattern.search(entry["line"])):
            stale.append(entry)
    return stale


def main():
    findings = scan_repo()
    stale = stale_exceptions()
    for path, number, rule_id, replacement, line in findings:
        print(f"{path}:{number}: [{rule_id}] use {replacement}: {line[:160]}", file=sys.stderr)
    for entry in stale:
        print(f"stale exception: {entry['path']} [{entry['rule']}] {entry['line'][:120]}",
              file=sys.stderr)
    if findings or stale:
        print(f"FAIL: {len(findings)} retired-vocabulary finding(s), "
              f"{len(stale)} stale exception(s)", file=sys.stderr)
        return 1
    print("OK: no retired vocabulary outside declared exceptions")
    return 0


if __name__ == "__main__":
    sys.exit(main())

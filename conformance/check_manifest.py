#!/usr/bin/env python3
"""Conformance manifest checker for the geospatial-mcp standard.

Validates a server-emitted **conformance manifest** (the static declaration of
the MCP tool/resource surface an implementation advertises) against the
published vocabulary in `spec/schemas/index.json` and the manifest schema in
`spec/schemas/conformance/manifest.schema.json`.

This is NOT a live scenario harness (those remain downstream consumer concerns
per `spec/conformance.md` §6 and §Downstream Coordination). It is a static
coverage check that answers, from the standard's own published artifacts:

  * Does every tool the implementation advertises map onto a standard tool name
    that exists in the index? (no unknown/invented standard names)
  * Does every advertised resource family map onto a standard resource family?
  * Which standard tool families does the implementation cover, and which
    standard tools (including known-gaps) does it not yet implement?

It then reports a conformance LEVEL:

  * MAPPED   — every advertised tool/resource maps onto standard vocabulary
               (no unknown standard names); this is the floor a conformant
               implementation must clear.
  * FULL     — MAPPED, and every standard tool family AND resource family
               marked `implemented` in the index is advertised by the manifest.
               Resource families marked `known-gap` (e.g. Result artifact, Map,
               App — not served by the reference) are reported as
               informational notes and do not reduce the level, exactly as for
               known-gap tools.

Honua's reference manifest lives at `conformance/manifests/honua.manifest.json`
and is expected to reach FULL — Honua is the reference implementation
(see /CONFORMANCE.md).

Usage:
    python3 conformance/check_manifest.py [--strict] [manifest.json ...]

With no argument it checks every manifest under `conformance/manifests/`.
Requires the `jsonschema` package to validate the manifest document against
`manifest.schema.json`; a missing dependency is a hard failure rather than a
silently skipped schema check (install:
`pip install -r conformance/requirements.txt`).

`--strict` additionally hardens the reference implementation's gate: for a
manifest flagged `isReferenceImplementation`, any coverage gap against the
index's `implemented` surface (a served tool or resource family the reference
stops advertising — i.e. tool-count / served-family drift) becomes a hard FAIL
instead of a silent drop to MAPPED. Resource `uriForm` drift from the standard
already fails unconditionally, and `known-gap` families stay informational.

Exit code 0 = every checked manifest is at least MAPPED; non-zero otherwise.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, ".."))
INDEX_PATH = os.path.join(REPO, "spec", "schemas", "index.json")
MANIFEST_SCHEMA = os.path.join(REPO, "spec", "schemas", "conformance", "manifest.schema.json")
MANIFEST_DIR = os.path.join(HERE, "manifests")


def _reject_json_constant(constant):
    raise ValueError(f"non-standard JSON constant {constant!r} is not allowed")


def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh, parse_constant=_reject_json_constant)


def maybe_schema_validate(manifest, errors, label):
    """Validate the manifest document against manifest.schema.json."""
    try:
        import jsonschema  # type: ignore
    except ImportError as exc:
        errors.append(
            f"{label}: jsonschema is required for manifest schema validation "
            f"(install: pip install -r conformance/requirements.txt): {exc}"
        )
        return False
    except Exception as exc:  # noqa: BLE001
        errors.append(f"{label}: failed to import jsonschema: {exc}")
        return False
    schema = load_json(MANIFEST_SCHEMA)
    try:
        jsonschema.Draft202012Validator(schema).validate(manifest)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"{label}: manifest failed schema validation: {exc}")
    return True


def _tool_profile(entry):
    return entry.get("profile", "base")


def _collect_advertised_tools(manifest, index_tools, label):
    advertised = set()
    seen_advertised = set()
    errors = []
    tools = manifest.get("tools", [])
    if not isinstance(tools, list):
        return advertised, [f"{label}: 'tools' must be a list"]
    for idx, tool in enumerate(tools):
        if not isinstance(tool, dict):
            errors.append(f"{label}: tools[{idx}] must be an object")
            continue
        std = tool.get("standardName")
        adv = tool.get("advertisedName")
        if not isinstance(std, str) or not isinstance(adv, str):
            errors.append(f"{label}: tools[{idx}] must have string 'standardName' and 'advertisedName'")
            continue
        if adv in seen_advertised:
            errors.append(f"{label}: duplicate advertised tool name '{adv}'")
        seen_advertised.add(adv)
        if std not in index_tools:
            errors.append(f"{label}: tool '{adv}' maps to unknown standardName '{std}' "
                          f"(not in spec/schemas/index.json)")
            continue
        advertised.add(std)
    return advertised, errors


def _collect_advertised_resources(manifest, index_resources, label):
    advertised = set()
    errors = []
    resources = manifest.get("resources", [])
    if not isinstance(resources, list):
        return advertised, [f"{label}: 'resources' must be a list"]
    for idx, res in enumerate(resources):
        if not isinstance(res, dict):
            errors.append(f"{label}: resources[{idx}] must be an object")
            continue
        fam = res.get("family")
        if not isinstance(fam, str):
            errors.append(f"{label}: resources[{idx}] must have a string 'family'")
            continue
        if fam not in index_resources:
            errors.append(f"{label}: resource family '{fam}' is not a standard family "
                          f"(not in spec/schemas/index.json)")
            continue
        if fam in advertised:
            errors.append(f"{label}: duplicate resource family '{fam}'")
        advertised.add(fam)
        idx_uri = index_resources[fam].get("uriForm")
        if idx_uri and res.get("uriForm") != idx_uri:
            errors.append(f"{label}: resource family '{fam}' advertises uriForm "
                          f"'{res.get('uriForm')}' but the standard pins '{idx_uri}'")
    return advertised, errors


def _evaluate_tool_coverage(index_tools, advertised, context):
    label = context["label"]
    declared_profiles = context["profiles"]
    required_implemented = {
        n for n, t in index_tools.items()
        if t.get("implementationStatus") == "implemented" and _tool_profile(t) in declared_profiles
    }
    required_declared_proposed = {
        n for n, t in index_tools.items()
        if t.get("implementationStatus") == "proposed"
        and _tool_profile(t) != "base"
        and _tool_profile(t) in declared_profiles
    }
    undeclared_profile = {
        n for n, t in index_tools.items()
        if t.get("implementationStatus") == "implemented" and _tool_profile(t) not in declared_profiles
    }
    known_gaps = {n for n, t in index_tools.items() if t.get("implementationStatus") == "known-gap"}

    missing = [
        f"{label}: standard tool '{n}' is marked 'implemented' in the index "
        f"but is not advertised by this manifest"
        for n in sorted(required_implemented - advertised)
    ]
    missing.extend(
        f"{label}: standard tool '{n}' belongs to declared profile "
        f"'{_tool_profile(index_tools[n])}' (status 'proposed') "
        f"but is not advertised by this manifest"
        for n in sorted(required_declared_proposed - advertised)
    )
    notes = [
        f"{label}: standard tool '{n}' belongs to the '{_tool_profile(index_tools[n])}' "
        f"conformance profile, which this manifest does not declare (informational; not required for FULL)"
        for n in sorted(undeclared_profile - advertised)
    ]
    notes.extend(
        f"{label}: standard tool '{n}' is a known gap (not yet implemented)"
        for n in sorted(known_gaps - advertised)
    )
    return missing, len(known_gaps), notes


def _evaluate_resource_coverage(index_resources, advertised, label):
    implemented = {f for f, r in index_resources.items() if r.get("implementationStatus") == "implemented"}
    known_gaps = {f for f, r in index_resources.items() if r.get("implementationStatus") == "known-gap"}
    missing = [
        f"{label}: standard resource family '{f}' is marked 'implemented' "
        f"in the index but is not advertised by this manifest"
        for f in sorted(implemented - advertised)
    ]
    notes = [
        f"{label}: standard resource family '{f}' is a known gap (not yet implemented)"
        for f in sorted(known_gaps - advertised)
    ]
    return missing, len(known_gaps), notes


def _unscored_stats(schema_checked):
    return {
        "schemaChecked": schema_checked,
        "tools": 0,
        "resources": 0,
        "coveredStandardTools": 0,
        "coveredStandardFamilies": 0,
        "knownGaps": 0,
        "isReference": False,
        "profiles": ["base"],
    }


def _read_implementation(manifest, label):
    """Return (is_reference, declared_profiles, errors) from the manifest's implementation block."""
    implementation = manifest.get("implementation", {})
    if not isinstance(implementation, dict):
        return False, {"base"}, [f"{label}: 'implementation' must be an object"]
    is_reference = bool(implementation.get("isReferenceImplementation"))
    profiles = implementation.get("profiles", ["base"])
    if not isinstance(profiles, list) or not all(isinstance(profile, str) for profile in profiles):
        return is_reference, {"base"}, [f"{label}: 'implementation.profiles' must be a list of strings"]
    return is_reference, set(profiles) | {"base"}, []


def _entry_count(manifest, field):
    entries = manifest.get(field, [])
    return len(entries) if isinstance(entries, list) else 0


def check_manifest(path, index, strict=False):
    """Return (level, errors, warnings, stats) for one manifest.

    When ``strict`` is set and the manifest is the reference implementation,
    coverage gaps against the index's ``implemented`` surface (and declared
    additive profiles) are promoted from warnings to hard errors.
    """
    errors = []
    warnings = []
    label = os.path.relpath(path, REPO)

    try:
        manifest = load_json(path)
    except (OSError, ValueError) as exc:
        errors.append(f"{label}: cannot load manifest JSON: {exc}")
        return "FAIL", errors, warnings, _unscored_stats(schema_checked=False)

    schema_checked = maybe_schema_validate(manifest, errors, label)

    if not isinstance(manifest, dict):
        errors.append(f"{label}: manifest root must be a JSON object")
        return "FAIL", errors, warnings, _unscored_stats(schema_checked)

    index_tools = {t["standardName"]: t for t in index.get("tools", [])}
    index_resources = {r["family"]: r for r in index.get("resources", [])}

    advertised_std_tools, tool_errors = _collect_advertised_tools(manifest, index_tools, label)
    advertised_families, resource_errors = _collect_advertised_resources(manifest, index_resources, label)
    errors.extend(tool_errors)
    errors.extend(resource_errors)

    is_reference, declared_profiles, implementation_errors = _read_implementation(manifest, label)
    errors.extend(implementation_errors)
    context = {"label": label, "profiles": declared_profiles}

    missing_tools, tool_gaps, tool_notes = _evaluate_tool_coverage(index_tools, advertised_std_tools, context)
    missing_families, family_gaps, family_notes = _evaluate_resource_coverage(
        index_resources, advertised_families, label
    )

    coverage_gaps = missing_tools + missing_families
    (errors if strict and is_reference else warnings).extend(coverage_gaps)
    warnings.extend(tool_notes)
    warnings.extend(family_notes)

    level = "FAIL" if errors else ("FULL" if not coverage_gaps else "MAPPED")
    return level, errors, warnings, {
        "schemaChecked": schema_checked,
        "tools": _entry_count(manifest, "tools"),
        "resources": _entry_count(manifest, "resources"),
        "coveredStandardTools": len(advertised_std_tools),
        "coveredStandardFamilies": len(advertised_families),
        "knownGaps": tool_gaps + family_gaps,
        "isReference": is_reference,
        "profiles": sorted(declared_profiles),
    }


def main(argv):
    strict = "--strict" in argv or os.environ.get("CONFORMANCE_STRICT") == "1"
    argv = [a for a in argv if a != "--strict"]

    try:
        import jsonschema  # type: ignore # noqa: F401
    except Exception as exc:  # noqa: BLE001
        print("FAIL: the 'jsonschema' package is required "
              "(install: pip install -r conformance/requirements.txt); "
              f"manifest schema validation did not run ({exc}).", file=sys.stderr)
        return 2

    if not os.path.exists(INDEX_PATH):
        print(f"FAIL: index not found at {INDEX_PATH}", file=sys.stderr)
        return 2
    index = load_json(INDEX_PATH)

    if argv:
        paths = [os.path.abspath(p) for p in argv]
    else:
        paths = [os.path.join(MANIFEST_DIR, n)
                 for n in sorted(os.listdir(MANIFEST_DIR))
                 if n.endswith(".json")] if os.path.isdir(MANIFEST_DIR) else []

    if not paths:
        print("FAIL: no manifests to check", file=sys.stderr)
        return 2

    rc = 0
    for path in paths:
        level, errors, warnings, stats = check_manifest(path, index, strict=strict)
        rel = os.path.relpath(path, REPO)
        mode = "schema+coverage" if stats["schemaChecked"] else "schema check failed"
        ref = " [reference implementation]" if stats["isReference"] else ""
        profiles = "+".join(stats["profiles"])
        print(f"{rel}: {level}{ref} "
              f"({stats['coveredStandardTools']} standard tools, "
              f"{stats['resources']} resources, {stats['knownGaps']} known gaps; "
              f"profiles: {profiles}; {mode})")
        for w in warnings:
            print("  note:", w)
        for e in errors:
            print("  FAIL:", e, file=sys.stderr)
        if level == "FAIL":
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Validate the `inputs` of conformance fixtures against their `schemaRef`.

Usage:
    python3 conformance/fixtures/validate.py [--strict] [PATH ...]

Each PATH is a fixture or a folder of fixtures. Without a PATH the bundled fixtures
are checked, which must include an input fixture for every implemented tool.

Full draft 2020-12 validation needs `pip install -r conformance/requirements.txt`.
Without it only the schemas and the fixture envelopes are checked; `--strict` (or
CONFORMANCE_STRICT=1) makes that an error, so CI never passes without validation.
Exit code 0 means that at least one fixture was checked and none failed.
"""
import argparse
import json
import os
from pathlib import Path
import sys

FIXTURE_ROOT = Path(__file__).resolve().parent
SCHEMA_ROOT = FIXTURE_ROOT.parents[1] / "spec" / "schemas"
DIALECT = "https://json-schema.org/draft/2020-12/schema"
ENVELOPE = ("id", "schemaRef", "inputs", "expected", "canonicalRefs")
# spec/conformance.md §2.3
EXPECTED_SHAPES = ("emit_plan", "plan_validation", "tool_result", "emit_clarification",
                   "resource_projection", "metadata_cache_state", "geoprocessing_error")


def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_schemas():
    """Returns the published schemas by path relative to the schema root, and what is wrong with them."""
    schemas, errors = {}, []
    for path in sorted(SCHEMA_ROOT.rglob("*.schema.json")):
        try:
            schema = load_json(path)
        except ValueError as exc:
            errors.append(f"schema {path}: invalid JSON: {exc}")
            continue
        schemas[path.relative_to(SCHEMA_ROOT).as_posix()] = schema
        if schema.get("$schema") != DIALECT:
            errors.append(f"schema {path}: missing/wrong $schema dialect")
    return schemas, errors


def schema_registry(schema_root):
    """Raises ImportError without the packages for full validation."""
    from referencing import Registry, Resource

    schemas = map(load_json, Path(schema_root).rglob("*.schema.json"))
    return Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas if "$id" in schema)


def input_validator(schemas):
    """Returns a function that validates inputs against a named schema."""
    from jsonschema import Draft202012Validator

    registry = schema_registry(SCHEMA_ROOT)
    return lambda name, inputs: Draft202012Validator(schemas[name], registry=registry).validate(inputs)


def misnamed_fixtures(folder):
    return sorted(file for file in folder.rglob("*")
                  if file.is_file() and file.suffix != ".json" and ".json" in file.name.lower())


def fixture_files(paths):
    files, errors = [], []
    for path in paths:
        if path.is_dir():
            found = sorted(path.rglob("*.json"))
            files.extend(found)
            errors.extend(f"{file}: not a .json file" for file in misnamed_fixtures(path))
            if not found:
                errors.append(f"{path}: no .json file in this folder")
        elif not path.exists():
            errors.append(f"{path}: no such file or folder")
        elif path.suffix != ".json":
            errors.append(f"{path}: not a .json file")
        else:
            files.append(path)
    return files, errors


def envelope_errors(fixture, schemas):
    if not isinstance(fixture, dict):
        return ["not a fixture object"]
    missing = [field for field in ENVELOPE if field not in fixture]
    if missing:
        return [f"missing {', '.join(missing)}"]
    errors = []
    if not isinstance(fixture["schemaRef"], str) or fixture["schemaRef"] not in schemas:
        errors.append(f"schemaRef not found: {fixture['schemaRef']}")
    if fixture["expected"] not in EXPECTED_SHAPES:
        errors.append(f"expected {fixture['expected']!r} is not one of {', '.join(EXPECTED_SHAPES)}")
    return errors


def check_fixture(path, schemas, validate_inputs):
    """Returns the schema that the fixture names, and what is wrong with the fixture."""
    try:
        fixture = load_json(path)
    except ValueError as exc:
        return None, [f"fixture {path}: invalid JSON: {exc}"]
    errors = envelope_errors(fixture, schemas)
    if not errors and validate_inputs:
        try:
            validate_inputs(fixture["schemaRef"], fixture["inputs"])
        except Exception as exc:  # noqa: BLE001
            errors.append(f"inputs failed validation: {exc}")
    if errors:
        return None, [f"fixture {path}: {error}" for error in errors]
    return fixture["schemaRef"], []


def tools_without_fixture(checked_schemas):
    return [f"no input fixture for implemented tool {tool['standardName']}"
            for tool in load_json(SCHEMA_ROOT / "index.json")["tools"]
            if tool["implementationStatus"] == "implemented" and tool["schema"] not in checked_schemas]


def parse_arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--strict", action="store_true", default=os.environ.get("CONFORMANCE_STRICT") == "1",
                        help="fail when the packages for full validation are missing")
    parser.add_argument("paths", nargs="*", type=Path, metavar="PATH",
                        help="fixture or folder of fixtures (default: the bundled fixtures)")
    return parser.parse_args(argv)


def report(checked, errors, is_full_validation):
    mode = "full (jsonschema)" if is_full_validation else "structural (stdlib only)"
    print(f"checked {checked} fixtures in {mode} mode")
    for error in errors:
        print("FAIL:", error, file=sys.stderr)
    if errors:
        return 1
    if is_full_validation:
        print("OK: all schemas loaded and all fixtures validated against their schemas")
    else:
        print("OK (structural only): all schemas loaded and all fixtures resolved a "
              "schema, but inputs were NOT validated against the schemas — install "
              "conformance/requirements.txt (or run with --strict) for full validation.")
    return 0


def main(argv=None):
    arguments = parse_arguments(argv)
    schemas, errors = load_schemas()
    if errors:
        return report(0, errors, False)
    try:
        validate_inputs = input_validator(schemas)
    except ImportError as exc:
        if arguments.strict:
            print("FAIL: --strict requires the 'jsonschema' and 'referencing' packages "
                  "(install: pip install -r conformance/requirements.txt); "
                  f"full schema validation did not run ({exc}).", file=sys.stderr)
            return 2
        validate_inputs = None

    files, path_errors = fixture_files(arguments.paths or [FIXTURE_ROOT])
    errors.extend(path_errors)
    checked_schemas = set()
    for path in files:
        schema, fixture_errors = check_fixture(path, schemas, validate_inputs)
        checked_schemas.add(schema)
        errors.extend(fixture_errors)
    if not arguments.paths:
        errors.extend(tools_without_fixture(checked_schemas))
    return report(len(files), errors, validate_inputs is not None)


if __name__ == "__main__":
    sys.exit(main())

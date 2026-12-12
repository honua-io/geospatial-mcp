#!/usr/bin/env python3
"""Validate the portable geospatial-mcp agent skills corpus."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REQUIRED_COVERAGE = {
    "choosing-visualization", "layer-composition", "query-shaping", "publishing", "anti-patterns"
}
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)
PER_SKILL_LIFT = {"minimumTreatmentTotal": 6, "minimumTreatmentMinusBaseline": 2, "minimumTreatmentAxisScore": 1, "noHardFailure": True}
EVAL_PROFILE = "eo-gpu"
RUBRIC_ANCHORS = {"0", "1", "2"}


def load_json(path: Path, errors: list[str]) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{path}: cannot load JSON: {exc}")
        return None


def validate_json_schema(instance: object, schema: dict, root: dict, path: str = "$") -> list[str]:
    """Validate the JSON Schema subset used by the skills catalog."""
    errors: list[str] = []
    if "$ref" in schema:
        reference = schema["$ref"]
        if not isinstance(reference, str) or not reference.startswith("#/"):
            return [f"{path}: unsupported schema reference {reference!r}"]
        target: object = root
        for segment in reference[2:].split("/"):
            if not isinstance(target, dict) or segment not in target:
                return [f"{path}: unresolved schema reference {reference}"]
            target = target[segment]
        return validate_json_schema(instance, target, root, path) if isinstance(target, dict) else [f"{path}: invalid schema reference {reference}"]

    expected_type = schema.get("type")
    type_checks = {
        "object": lambda value: isinstance(value, dict),
        "array": lambda value: isinstance(value, list),
        "string": lambda value: isinstance(value, str),
        "number": lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
        "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
        "boolean": lambda value: isinstance(value, bool),
        "null": lambda value: value is None,
    }
    if expected_type in type_checks and not type_checks[expected_type](instance):
        return [f"{path}: expected {expected_type}"]
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: does not satisfy const {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: value {instance!r} is not in enum")
    if isinstance(instance, str) and "pattern" in schema and not re.search(schema["pattern"], instance):
        errors.append(f"{path}: value does not match pattern {schema['pattern']!r}")
    if isinstance(instance, dict):
        properties = schema.get("properties", {})
        for required in schema.get("required", []):
            if required not in instance:
                errors.append(f"{path}: missing required property {required!r}")
        if schema.get("additionalProperties") is False:
            for key in set(instance) - set(properties):
                errors.append(f"{path}: unexpected property {key!r}")
        for key, value in instance.items():
            child = properties.get(key)
            if isinstance(child, dict):
                errors.extend(validate_json_schema(value, child, root, f"{path}.{key}"))
    if isinstance(instance, list):
        if len(instance) < schema.get("minItems", 0):
            errors.append(f"{path}: has fewer than {schema['minItems']} items")
        if schema.get("uniqueItems") and len({json.dumps(value, sort_keys=True) for value in instance}) != len(instance):
            errors.append(f"{path}: items must be unique")
        child = schema.get("items")
        if isinstance(child, dict):
            for index, value in enumerate(instance):
                errors.extend(validate_json_schema(value, child, root, f"{path}[{index}]"))
    return errors


def frontmatter(path: Path, errors: list[str]) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"{path}: cannot read skill: {exc}")
        return {}
    match = FRONTMATTER_RE.match(text)
    if not match:
        errors.append(f"{path}: missing YAML frontmatter")
        return {}
    values: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, separator, value = line.partition(":")
        if not separator:
            errors.append(f"{path}: invalid frontmatter line: {line}")
            continue
        values[key.strip()] = value.strip().strip('"').strip("'")
    if set(values) != {"name", "description"}:
        errors.append(f"{path}: frontmatter must contain only name and description")
    if "Use when " not in values.get("description", ""):
        errors.append(f"{path}: description must state 'Use when ...'")
    if "## Anti-patterns" not in text:
        errors.append(f"{path}: rubric must include an Anti-patterns section")
    return values


def predeclared_scenario_errors(skill: str, eval_root: Path, scenario: dict) -> list[str]:
    """Check that a predeclared skill scenario claims no execution and holds no run output."""
    prefix = f"skills/evals/{skill}/scenario.json"
    errors: list[str] = []
    if scenario.get("skill") != skill or not scenario.get("id"):
        errors.append(f"{prefix}: must name skill {skill} and carry an id")
    if scenario.get("status") != "predeclared":
        errors.append(f"{prefix}: status must be predeclared")
    cases = scenario.get("cases")
    if not isinstance(cases, list) or not cases or any(not isinstance(case, dict) or not case.get("id") or not case.get("request") for case in cases):
        errors.append(f"{prefix}: requires non-empty cases with id and request")
    comparison = scenario.get("comparison", {})
    treatment = comparison.get("treatmentContext", []) if isinstance(comparison, dict) else []
    if f"{skill} SKILL.md at pinned revision" not in treatment or comparison.get("rubricHiddenFromBothArms") is not True:
        errors.append(f"{prefix}: treatment must pin the skill and hide the rubric from both arms")
    claims = scenario.get("claims")
    if not isinstance(claims, dict) or not claims or any(value is not False for value in claims.values()):
        errors.append(f"{prefix}: predeclared claims must all be false")
    for relative in scenario.get("expectedArtifactsOnCompletion", []):
        if (eval_root / str(relative)).exists():
            errors.append(f"{prefix}: predeclared evaluation must not contain output artifact {relative}")
    return errors


def predeclared_rubric_errors(skill: str, rubric: dict) -> list[str]:
    """Check that a predeclared skill rubric fixes axes, hard failures, and the shared lift gate."""
    prefix = f"skills/evals/{skill}/rubric.json"
    errors: list[str] = []
    if rubric.get("scoreRange") != [0, 2]:
        errors.append(f"{prefix}: scoreRange must be exactly [0, 2]")
    if rubric.get("materialLift", {}).get("perSkill") != PER_SKILL_LIFT:
        errors.append(f"{prefix}: per-skill lift threshold drifted")
    axes = rubric.get("axes")
    if not isinstance(axes, list) or not axes:
        return errors + [f"{prefix}: requires rubric axes"]
    axis_ids = [axis.get("id") for axis in axes if isinstance(axis, dict)]
    if len(axis_ids) != len(axes) or len(set(axis_ids)) != len(axes):
        errors.append(f"{prefix}: axis ids must be unique")
    for axis in axes:
        if not isinstance(axis, dict) or axis.get("skill") != skill or set(axis.get("anchors", {})) != RUBRIC_ANCHORS:
            errors.append(f"{prefix}: every axis must belong to {skill} with explicit 0/1/2 anchors")
    failures = rubric.get("hardFailures")
    if not isinstance(failures, list) or not failures or any(not isinstance(value, str) or not value for value in failures):
        errors.append(f"{prefix}: requires non-empty hardFailures")
    if not rubric.get("predeclaration"):
        errors.append(f"{prefix}: requires a predeclaration statement")
    return errors


def validate_predeclared_skill_evals(skills_root: Path, required: set[str]) -> list[str]:
    """Validate skills/evals/<skill>/ predeclared evaluations; skills in required must ship one."""
    errors: list[str] = []
    for skill in sorted(required):
        eval_root = skills_root / "evals" / skill
        if not (eval_root / "scenario.json").is_file() or not (eval_root / "rubric.json").is_file():
            errors.append(f"skills/evals/{skill}: {EVAL_PROFILE} skill requires a predeclared scenario.json and rubric.json")
            continue
        scenario = load_json(eval_root / "scenario.json", errors)
        rubric = load_json(eval_root / "rubric.json", errors)
        if isinstance(scenario, dict):
            errors.extend(predeclared_scenario_errors(skill, eval_root, scenario))
        if isinstance(rubric, dict):
            errors.extend(predeclared_rubric_errors(skill, rubric))
    return errors


def validate(root: Path) -> list[str]:
    errors: list[str] = []
    skills_root = root / "skills"
    catalog = load_json(skills_root / "catalog.json", errors)
    catalog_schema = load_json(skills_root / "catalog.schema.json", errors)
    index = load_json(root / "spec" / "schemas" / "index.json", errors)
    contract = load_json(skills_root / "contracts" / "live-surface.json", errors)
    if not all(isinstance(value, dict) for value in (catalog, catalog_schema, index, contract)):
        return sorted(errors)

    assert isinstance(catalog, dict) and isinstance(catalog_schema, dict)
    assert isinstance(index, dict) and isinstance(contract, dict)
    errors.extend(f"skills/catalog.json: {error}" for error in validate_json_schema(catalog, catalog_schema, catalog_schema))
    if catalog.get("license") != "Apache-2.0":
        errors.append("skills/catalog.json: license must be Apache-2.0")
    if catalog.get("specVersion") != "1.0":
        errors.append("skills/catalog.json: specVersion must match SPEC_VERSION 1.0")

    standard_tools = {
        tool.get("standardName") for tool in index.get("tools", []) if isinstance(tool, dict)
    }
    entries = catalog.get("skills", [])
    if not isinstance(entries, list) or not entries:
        errors.append("skills/catalog.json: skills must be a non-empty array")
        return sorted(errors)

    names: set[str] = set()
    all_coverage: set[str] = set()
    declared_tools: dict[str, set[str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("skills/catalog.json: each skill must be an object")
            continue
        name = entry.get("name")
        if not isinstance(name, str) or not NAME_RE.fullmatch(name):
            errors.append(f"skills/catalog.json: invalid skill name {name!r}")
            continue
        if name in names:
            errors.append(f"skills/catalog.json: duplicate skill {name}")
        names.add(name)
        if entry.get("path") != name:
            errors.append(f"skills/catalog.json: path for {name} must equal its name")
        if not str(entry.get("description", "")).startswith("Use when "):
            errors.append(f"skills/catalog.json: {name} description must start with 'Use when '")
        coverage = entry.get("coverage", [])
        if not isinstance(coverage, list):
            errors.append(f"skills/catalog.json: {name} coverage must be an array")
            coverage = []
        all_coverage.update(value for value in coverage if isinstance(value, str))
        tools = entry.get("standardTools", [])
        if not isinstance(tools, list):
            errors.append(f"skills/catalog.json: {name} standardTools must be an array")
            tools = []
        declared_tools[name] = {value for value in tools if isinstance(value, str)}
        unknown = declared_tools[name] - standard_tools
        if unknown:
            errors.append(f"skills/catalog.json: {name} has unknown standard tools: {sorted(unknown)}")
        skill_file = skills_root / name / "SKILL.md"
        metadata = frontmatter(skill_file, errors)
        if metadata.get("name") != name:
            errors.append(f"{skill_file}: frontmatter name must be {name}")

    profiled_tools = {
        tool.get("standardName") for tool in index.get("tools", [])
        if isinstance(tool, dict) and tool.get("profile") == EVAL_PROFILE
    }
    errors.extend(validate_predeclared_skill_evals(
        skills_root, {name for name, tools in declared_tools.items() if tools & profiled_tools}
    ))

    missing_coverage = REQUIRED_COVERAGE - all_coverage
    if missing_coverage:
        errors.append(f"skills/catalog.json: missing coverage: {sorted(missing_coverage)}")

    assertions = contract.get("assertions", [])
    if not isinstance(assertions, list) or not assertions:
        errors.append("skills/contracts/live-surface.json: assertions must be non-empty")
        assertions = []
    covered_tools: dict[str, set[str]] = {name: set() for name in names}
    for assertion in assertions:
        if not isinstance(assertion, dict):
            errors.append("skills/contracts/live-surface.json: assertion must be an object")
            continue
        skill = assertion.get("skill")
        tool = assertion.get("standardTool")
        if skill not in names:
            errors.append(f"live-surface assertion references unknown skill {skill!r}")
            continue
        if tool not in declared_tools.get(str(skill), set()):
            errors.append(f"live-surface assertion for {skill} references undeclared tool {tool!r}")
            continue
        covered_tools[str(skill)].add(str(tool))
        schema_path = root / "spec" / "schemas" / "tools" / f"{tool}.schema.json"
        schema = load_json(schema_path, errors)
        if not isinstance(schema, dict):
            continue
        properties = schema.get("properties", {})
        actual_required = set(schema.get("required", []))
        expected_required = set(assertion.get("requiredFields", []))
        if expected_required != actual_required:
            errors.append(f"{tool}: required fields drift: contract={sorted(expected_required)} schema={sorted(actual_required)}")
        missing = set(assertion.get("requiredProperties", [])) - set(properties)
        if missing:
            errors.append(f"{tool}: contract properties missing from schema: {sorted(missing)}")
        present_forbidden = set(assertion.get("forbiddenProperties", [])) & set(properties)
        if present_forbidden:
            errors.append(f"{tool}: forbidden properties appeared in schema: {sorted(present_forbidden)}")
        fallback = assertion.get("fallbackTool")
        if assertion.get("profile") != "base" and fallback not in standard_tools:
            errors.append(f"{tool}: optional-profile assertion requires a canonical fallbackTool")
    for skill, tools in declared_tools.items():
        uncovered = tools - covered_tools.get(skill, set())
        if uncovered:
            errors.append(f"skills/catalog.json: {skill} tools lack live-surface assertions: {sorted(uncovered)}")
    return sorted(errors)


def main() -> int:
    errors = validate(Path(__file__).resolve().parents[1].resolve())
    if errors:
        for error in errors:
            print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print("PASS: skills catalog, contracts, and trigger metadata are valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

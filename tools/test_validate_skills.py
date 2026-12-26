#!/usr/bin/env python3
"""Regression tests for tools/validate_skills.py."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.validate_skills import PER_SKILL_LIFT, REQUIRED_COVERAGE, validate, validate_predeclared_skill_evals


class ValidateSkillsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "skills" / "demo").mkdir(parents=True)
        (self.root / "skills" / "contracts").mkdir()
        (self.root / "spec" / "schemas" / "tools").mkdir(parents=True)
        self.write_json("spec/schemas/index.json", {"tools": [{"standardName": "query_features"}]})
        self.write_json("spec/schemas/tools/query_features.schema.json", {
            "type": "object", "properties": {"serviceId": {}, "layerId": {}, "where": {}},
            "required": ["serviceId", "layerId"]
        })
        self.write_json("skills/catalog.schema.json", {"type": "object"})
        self.write_json("skills/catalog.json", {
            "specVersion": "1.0", "license": "Apache-2.0", "skills": [{
                "name": "demo", "path": "demo", "description": "Use when testing.",
                "workflowFamilies": ["Analyze"], "coverage": sorted(REQUIRED_COVERAGE),
                "standardTools": ["query_features"]
            }]
        })
        self.write_json("skills/contracts/live-surface.json", {"assertions": [{
            "skill": "demo", "standardTool": "query_features", "profile": "base",
            "requiredFields": ["serviceId", "layerId"], "requiredProperties": ["where"]
        }]})
        (self.root / "skills" / "demo" / "SKILL.md").write_text(
            "---\nname: demo\ndescription: Use when testing.\n---\n\n## Anti-patterns\n\n- None.\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write_json(self, relative: str, value: object) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def test_valid_corpus_passes(self) -> None:
        self.assertEqual([], validate(self.root))

    def test_unknown_tool_fails(self) -> None:
        catalog = json.loads((self.root / "skills/catalog.json").read_text(encoding="utf-8"))
        catalog["skills"][0]["standardTools"].append("invented_tool")
        self.write_json("skills/catalog.json", catalog)
        self.assertTrue(any("unknown standard tools" in error for error in validate(self.root)))

    def test_required_field_drift_fails(self) -> None:
        contract = json.loads((self.root / "skills/contracts/live-surface.json").read_text(encoding="utf-8"))
        contract["assertions"][0]["requiredFields"] = ["serviceId"]
        self.write_json("skills/contracts/live-surface.json", contract)
        self.assertTrue(any("required fields drift" in error for error in validate(self.root)))

    def test_catalog_is_checked_against_its_schema(self) -> None:
        self.write_json("skills/catalog.schema.json", {"const": {"impossible": True}})
        self.assertTrue(any("does not satisfy const" in error for error in validate(self.root)))

    def test_declared_tool_requires_contract_assertion(self) -> None:
        contract = {"assertions": []}
        self.write_json("skills/contracts/live-surface.json", contract)
        self.assertTrue(any("lack live-surface assertions" in error for error in validate(self.root)))


class PublishedSkillTests(unittest.TestCase):
    def test_layer_composition_previews_raster_and_feature_layers_separately(self) -> None:
        skill = Path(__file__).resolve().parents[1] / "skills" / "layer-composition" / "SKILL.md"
        text = skill.read_text(encoding="utf-8")
        self.assertRegex(text, r"One call takes either raster\s+layers or feature layers")
        self.assertIn("- Sending raster and feature layers in one `render_map` call.", text)


class PredeclaredSkillEvalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.skills_root = Path(self.temp.name) / "skills"
        self.eval_root = self.skills_root / "evals" / "demo"
        self.eval_root.mkdir(parents=True)
        self.scenario = {
            "id": "demo-cold-comparison-v1", "skill": "demo", "status": "predeclared",
            "cases": [{"id": "case", "request": "Plan the demo workflow."}],
            "comparison": {"rubricHiddenFromBothArms": True, "treatmentContext": ["scenario cases", "demo SKILL.md at pinned revision"]},
            "claims": {"mcpEndpointConnected": False, "toolsExecuted": False},
            "expectedArtifactsOnCompletion": ["judge-result.json"],
        }
        self.rubric = {
            "scoreRange": [0, 2],
            "materialLift": {"perSkill": dict(PER_SKILL_LIFT)},
            "axes": [{"skill": "demo", "id": "axis", "anchors": {"0": "bad", "1": "partial", "2": "good"}}],
            "hardFailures": ["Claims a tool call occurred."],
            "predeclaration": "Fixed before any run.",
        }

    def tearDown(self) -> None:
        self.temp.cleanup()

    def errors(self) -> list[str]:
        (self.eval_root / "scenario.json").write_text(json.dumps(self.scenario), encoding="utf-8")
        (self.eval_root / "rubric.json").write_text(json.dumps(self.rubric), encoding="utf-8")
        return validate_predeclared_skill_evals(self.skills_root, {"demo"})

    def test_complete_predeclared_eval_passes(self) -> None:
        self.assertEqual([], self.errors())

    def test_missing_eval_fails(self) -> None:
        errors = validate_predeclared_skill_evals(self.skills_root, {"other"})
        self.assertTrue(any("requires a predeclared scenario.json and rubric.json" in error for error in errors))

    def test_execution_claim_fails(self) -> None:
        self.scenario["claims"]["toolsExecuted"] = True
        self.assertTrue(any("claims must all be false" in error for error in self.errors()))

    def test_completed_status_is_not_a_bypass(self) -> None:
        self.scenario["status"] = "completed"
        self.assertTrue(any("status must be predeclared" in error for error in self.errors()))

    def test_output_artifact_in_predeclared_eval_fails(self) -> None:
        (self.eval_root / "judge-result.json").write_text("{}", encoding="utf-8")
        self.assertTrue(any("must not contain output artifact judge-result.json" in error for error in self.errors()))

    def test_unpinned_treatment_fails(self) -> None:
        self.scenario["comparison"]["treatmentContext"] = ["scenario cases"]
        self.assertTrue(any("must pin the skill" in error for error in self.errors()))

    def test_drifted_lift_fails(self) -> None:
        self.rubric["materialLift"]["perSkill"]["minimumTreatmentTotal"] = 4
        self.assertTrue(any("lift threshold drifted" in error for error in self.errors()))

    def test_foreign_or_unanchored_axis_fails(self) -> None:
        self.rubric["axes"].append({"skill": "other", "id": "foreign", "anchors": {"0": "a", "2": "b"}})
        self.assertTrue(any("explicit 0/1/2 anchors" in error for error in self.errors()))

    def test_duplicate_axis_id_fails(self) -> None:
        self.rubric["axes"].append(dict(self.rubric["axes"][0]))
        self.assertTrue(any("axis ids must be unique" in error for error in self.errors()))

    def test_empty_hard_failures_fail(self) -> None:
        self.rubric["hardFailures"] = []
        self.assertTrue(any("requires non-empty hardFailures" in error for error in self.errors()))

    def test_profiled_skill_without_eval_fails_corpus_validation(self) -> None:
        source_root = Path(__file__).resolve().parents[1]
        mutated_root = Path(self.temp.name) / "mutated-corpus"
        shutil.copytree(source_root / "skills", mutated_root / "skills")
        shutil.copytree(source_root / "spec", mutated_root / "spec")
        shutil.rmtree(mutated_root / "skills" / "evals" / "honua-wildfire-burn-impact")
        errors = validate(mutated_root)
        self.assertTrue(any("skills/evals/honua-wildfire-burn-impact: eo-gpu skill requires" in error for error in errors))


if __name__ == "__main__":
    unittest.main()

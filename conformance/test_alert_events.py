"""Check what an alert event says about a layer, by where the event comes from."""

import copy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator

from conformance.fixtures.validate import schema_registry


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "spec/schemas/tools/alert_events.result.schema.json").read_text())
FIXTURE = json.loads((ROOT / "conformance/fixtures/tools/alert_events/alert_events_result.json").read_text())
LAYER_FIELDS = {"layerId": 0, "objectId": 0, "triggerType": "threshold"}


def is_valid(event):
    validator = Draft202012Validator(SCHEMA, registry=schema_registry(ROOT / "spec/schemas"))
    return validator.is_valid({"items": [event]})


def event_from(source):
    return copy.deepcopy(next(item for item in FIXTURE["inputs"]["items"] if item["source"] == source))


class AlertEventsTests(unittest.TestCase):
    def test_an_alert_of_a_layer_rule_names_its_layer_object_and_trigger(self):
        self.assertTrue(is_valid(event_from("gis")))
        for field in LAYER_FIELDS:
            with self.subTest(field):
                event = event_from("gis")
                del event[field]
                self.assertFalse(is_valid(event))

    def test_an_operations_notice_names_no_layer_object_or_trigger(self):
        self.assertTrue(is_valid(event_from("ops")))
        for field, value in LAYER_FIELDS.items():
            with self.subTest(field):
                self.assertFalse(is_valid({**event_from("ops"), field: value}))

    def test_an_operations_notice_is_valid_without_its_text(self):
        event = event_from("ops")
        for field in ("title", "body", "whatToDo"):
            event.pop(field, None)
        self.assertTrue(is_valid(event))


if __name__ == "__main__":
    unittest.main()

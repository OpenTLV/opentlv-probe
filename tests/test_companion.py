# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The published companion artifacts: schemas, examples, and their rules.

The schemas and examples are read from the installed package, so the tests
also show that a clean installation ships them. `companion_rules` has the
rules that a schema cannot express.
"""

from __future__ import annotations

import copy
import unittest
from fractions import Fraction
from importlib.resources import files
from typing import Any

from companion_rules import (
    METRICS,
    calibration_violations,
    comparison_refusals,
    energy,
    estimate_refusals,
    insufficient,
    measurement_refusals,
    measurement_violations,
    per_operation,
    profile_violations,
    workload_digest,
    workload_violations,
)
from jsonschema import Draft202012Validator

from opentlv_probe import REPORT_SCHEMAS
from opentlv_probe.strictjson import parse

COMPANION = files("opentlv_probe") / "companion"
EXAMPLES = COMPANION / "examples"
DIALECT = "https://json-schema.org/draft/2020-12/schema"

# Each artifact with the prefix of its codes, its rules, and its valid examples.
ARTIFACTS: dict[str, tuple[str, Any, tuple[str, ...]]] = {
    "workload": ("workload", workload_violations, ("corpus-accept", "corpus-reject", "synthetic")),
    "callgrind-profile": ("profile", profile_violations, ("all-events", "ir-only", "not-recorded")),
    "energy-calibration": ("calibration", calibration_violations, ("minimal", "two-events")),
    "performance-measurement": (
        "measurement",
        measurement_violations,
        (
            "allocation",
            "allocation-partial",
            "allocation-zero",
            "process-memory",
            "timing",
            "timing-reject",
            "timing-small",
        ),
    ),
}


def load(path: str) -> Any:
    return parse(COMPANION.joinpath(*path.split("/")).read_bytes())


def identity(artifact: str) -> str:
    return f"urn:opentlv:probe:schema:{artifact}:1"


def valid(artifact: str, name: str) -> Any:
    return load(f"examples/{artifact}-1/valid/{name}")


def patched(document: Any, patch: list[Any]) -> Any:
    """Apply the operations of RFC 6902 that the examples use to a copy."""
    result = copy.deepcopy(document)
    for step in patch:
        *parents, last = step["path"].split("/")[1:]
        target = result
        for name in parents:
            target = target[int(name) if isinstance(target, list) else name]
        if isinstance(target, list):
            index = len(target) if last == "-" else int(last)
            if step["op"] != "add":
                del target[index]
            if step["op"] != "remove":
                target.insert(index, step["value"])
        elif step["op"] == "remove":
            del target[last]
        else:
            assert (last in target) is (step["op"] == "replace"), step
            target[last] = step["value"]
    return result


class CompanionTest(unittest.TestCase):
    validators: dict[str, Draft202012Validator]

    @classmethod
    def setUpClass(cls) -> None:
        cls.validators = {name: Draft202012Validator(load(f"schemas/{name}-1.schema.json")) for name in ARTIFACTS}

    def findings(self, artifact: str, document: Any) -> list[tuple[str, str]]:
        """The codes and locations of the first stage that refuses the document."""
        prefix, rules, _ = ARTIFACTS[artifact]
        if document.get("schema") != identity(artifact):
            return [(f"{prefix}.unsupported", "/schema")]
        errors = self.validators[artifact].iter_errors(document)
        refused = [(f"{prefix}.invalid", "".join(f"/{part}" for part in error.absolute_path)) for error in errors]
        return refused or list(rules(document))

    def assert_valid(self, artifact: str, document: Any) -> None:
        self.assertEqual(self.findings(artifact, document), [])


class SchemaTest(CompanionTest):
    def test_published_files(self) -> None:
        self.assertEqual(
            sorted(entry.name for entry in (COMPANION / "schemas").iterdir()),
            sorted(f"{name}-1.schema.json" for name in ARTIFACTS),
        )
        for name, (_, _, examples) in ARTIFACTS.items():
            found = sorted(entry.name for entry in (EXAMPLES / f"{name}-1" / "valid").iterdir())
            self.assertEqual(found, sorted(f"{example}.json" for example in examples))

    def test_schemas_are_closed_and_self_contained(self) -> None:
        for name in ARTIFACTS:
            with self.subTest(name):
                schema = load(f"schemas/{name}-1.schema.json")
                self.assertEqual((schema["$schema"], schema["$id"]), (DIALECT, identity(name)))
                Draft202012Validator.check_schema(schema)
                pending: list[Any] = [schema]
                while pending:
                    item = pending.pop()
                    if isinstance(item, dict):
                        if "$ref" in item:
                            self.assertIn(item["$ref"].removeprefix("#/$defs/"), schema["$defs"])
                        # A condition or its consequence has no type and only narrows a closed object.
                        if "properties" in item and item.get("type") == "object":
                            self.assertIs(item["additionalProperties"], False)
                        pending.extend(item.values())
                    elif isinstance(item, list):
                        pending.extend(item)

    def test_shared_definitions_are_equal(self) -> None:
        workload, profile, calibration, measurement = (
            load(f"schemas/{name}-1.schema.json")["$defs"] for name in ARTIFACTS
        )
        self.assertLessEqual(workload.items(), profile.items())
        self.assertLessEqual({"profile", "workload"}, calibration.keys())
        self.assertLessEqual(profile.items(), calibration.items())
        self.assertLessEqual(workload.items(), measurement.items())
        for name in ("identity", "platform"):
            self.assertEqual(measurement[name], profile[name])
        members = [defs[name]["properties"] for defs, name in ((profile, "profile"), (measurement, "measurement"))]
        self.assertEqual(members[0]["build"], members[1]["build"])

    def test_companions_are_not_reports(self) -> None:
        self.assertFalse({identity(name) for name in ARTIFACTS} & set(REPORT_SCHEMAS))


class ExampleTest(CompanionTest):
    def test_valid_examples(self) -> None:
        for artifact, (_, _, examples) in ARTIFACTS.items():
            for name in examples:
                with self.subTest(artifact=artifact, name=name):
                    self.assert_valid(artifact, valid(artifact, f"{name}.json"))

    def test_invalid_examples(self) -> None:
        for artifact in ARTIFACTS:
            for case in load(f"examples/{artifact}-1/invalid.json"):
                with self.subTest(artifact=artifact, name=case["name"]):
                    findings = self.findings(artifact, patched(valid(artifact, case["base"]), case["patch"]))
                    # A schema can refuse several values, in no specified order. The rules have an order.
                    named = findings if case["code"].endswith(".invalid") else findings[:1]
                    self.assertIn((case["code"], case["pointer"]), named)

    def test_insufficient_calibrations(self) -> None:
        self.assertEqual(insufficient(valid("energy-calibration", "two-events.json")), [])
        for case in load("examples/energy-calibration-1/insufficient.json"):
            with self.subTest(case["name"]):
                calibration = patched(valid("energy-calibration", case["base"]), case["patch"])
                self.assert_valid("energy-calibration", calibration)
                self.assertEqual(insufficient(calibration), case["reasons"])

    def test_examples_claim_no_native_evidence(self) -> None:
        for artifact in ("energy-calibration", "performance-measurement"):
            for name in ARTIFACTS[artifact][2]:
                self.assertEqual(valid(artifact, f"{name}.json")["evidence"], "synthetic")


class CompatibilityTest(CompanionTest):
    def test_estimates(self) -> None:
        for case in load("examples/compatibility-1.json")["estimates"]:
            with self.subTest(case["name"]):
                profile = patched(valid("callgrind-profile", case["profile"]), case["patch"])
                calibration = valid("energy-calibration", case["calibration"])
                self.assert_valid("callgrind-profile", profile)
                reasons = estimate_refusals(profile, calibration)
                self.assertEqual(reasons, case["reasons"])
                expected = case["nj_per_operation"]
                self.assertEqual(expected is None, bool(reasons))
                if expected is not None:
                    self.assertEqual(energy(profile, calibration["model"]["coefficients"]), Fraction(expected))

    def test_two_joules_for_half_a_million_operations(self) -> None:
        profile = valid("callgrind-profile", "all-events.json")
        calibration = valid("energy-calibration", "two-events.json")
        operations = profile["workload"]["definition"]["operations"]
        nanojoules = energy(profile, calibration["model"]["coefficients"])
        self.assertEqual((operations, nanojoules * operations / 10**9), (500_000, 2))
        self.assertEqual(nanojoules * 1_000_000 / 10**9, 4)

    def test_comparisons(self) -> None:
        for case in load("examples/compatibility-1.json")["comparisons"]:
            with self.subTest(case["name"]):
                first = valid("callgrind-profile", case["first"])
                second = patched(valid("callgrind-profile", case["second"]), case["patch"])
                self.assert_valid("callgrind-profile", second)
                self.assertEqual(comparison_refusals(first, second), case["reasons"])
                self.assertEqual(comparison_refusals(second, first), case["reasons"])


class MeasurementTest(CompanionTest):
    def test_comparisons(self) -> None:
        for case in load("examples/performance-measurement-1/compatibility.json"):
            first = valid("performance-measurement", case["first"])
            second = patched(valid("performance-measurement", case["second"]), case["patch"])
            self.assert_valid("performance-measurement", second)
            for metric, reasons in case["metrics"].items():
                with self.subTest(case["name"], metric=metric):
                    self.assertEqual(measurement_refusals(first, second, metric), reasons)
                    self.assertEqual(measurement_refusals(second, first, metric), reasons)

    def test_every_reason_has_an_example(self) -> None:
        cases = load("examples/performance-measurement-1/compatibility.json")
        found = {reason for case in cases for reasons in case["metrics"].values() for reason in reasons}
        text = "metric evidence workload platform environment tool method byte-basis sample-process"
        self.assertEqual(found, {*text.split(), "timer-resolution", "counter-unavailable"})

    def test_each_metric_belongs_to_one_kind(self) -> None:
        definitions = load("schemas/performance-measurement-1.schema.json")["$defs"]
        for kind, metrics in METRICS.items():
            sample = definitions[f"{kind.replace('-', '_')}_sample"]
            self.assertEqual(sample["required"], ["id", *metrics])
        names = [name for metrics in METRICS.values() for name in metrics]
        self.assertEqual(len(names), len(set(names)))

    def test_time_and_throughput_of_the_small_example(self) -> None:
        measurement = valid("performance-measurement", "timing-small.json")
        definition = measurement["workload"]["definition"]
        elapsed = measurement["samples"][0]["elapsed_ns"]
        self.assertEqual((definition["operations"], definition["bytes"], elapsed), (1000, 64_000, 2_000_000))
        self.assertEqual(Fraction(elapsed, definition["operations"]), 2000)
        self.assertEqual(Fraction(definition["bytes"] * 1000, elapsed), 32)

    def test_energy_evidence_has_the_same_workload(self) -> None:
        profile = valid("callgrind-profile", "all-events.json")
        for name in ("timing", "allocation", "process-memory"):
            measurement = valid("performance-measurement", f"{name}.json")
            self.assertEqual(measurement["workload"]["digest"], profile["workload"]["digest"])

    def test_zero_and_unavailable_counters_differ(self) -> None:
        zero = valid("performance-measurement", "allocation-zero.json")["samples"][0]
        partial = valid("performance-measurement", "allocation-partial.json")["samples"]
        self.assertEqual(zero["allocations"], {"status": "counted", "value": 0})
        self.assertEqual(partial[0]["allocations"], {"status": "unsupported"})
        self.assertEqual(partial[1]["allocated_bytes"], {"status": "not-recorded"})


class WorkloadIdentityTest(CompanionTest):
    def test_every_member_of_the_definition_changes_the_identity(self) -> None:
        workload = valid("workload", "corpus-accept.json")
        changes: dict[str, Any] = {
            "/definition/operation/standard/rules": "tree",
            "/definition/operation/request/view": "tree",
            "/definition/operation/semantics": "Decode one message.",
            "/definition/outcome": "reject",
            "/definition/inputs/0/sha256": "0" * 64,
            "/definition/inputs/0/bytes": 1,
            "/definition/inputs/0/configuration": None,
            "/definition/inputs/0/check": None,
            "/definition/inputs/0/check/digest": "sha256:" + "0" * 64,
            "/definition/warm_up": 2,
            "/definition/repetitions": 2,
            "/definition/operations": 2,
            "/definition/bytes": 2,
            "/definition/region/loop": False,
        }
        digests = {workload_digest(workload)}
        for path, value in changes.items():
            digests.add(workload_digest(patched(workload, [{"op": "replace", "path": path, "value": value}])))
        self.assertEqual(len(digests), len(changes) + 1)

    def test_name_is_not_part_of_the_identity(self) -> None:
        workload = valid("workload", "corpus-accept.json")
        self.assertEqual(workload_digest(workload | {"name": "another name"}), workload["digest"])

    def test_zero_and_unavailable_counts_differ(self) -> None:
        events = valid("callgrind-profile", "all-events.json")["events"]
        self.assertEqual(events["Bi"], {"status": "counted", "count": 0})
        self.assertEqual(
            valid("callgrind-profile", "not-recorded.json")["events"]["Bi"], {"status": "not-recorded"}
        )
        profile = valid("callgrind-profile", "ir-only.json")
        self.assertEqual(profile["events"]["Bi"], {"status": "disabled"})
        self.assertEqual(per_operation(profile, "Ir"), 321)


if __name__ == "__main__":
    unittest.main()

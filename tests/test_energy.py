# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline reading of energy calibrations, and the estimate of energy.

The documents are the published examples and changed copies of them, whose
readings are invented. `companion_rules` is a separate transcription of the
specification, and the values of the main example are written out. No test
needs Valgrind or a sensor.
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from typing import Any
from unittest import mock

import companion_rules
from test_callgrind import change, example, found
from test_companion import EXAMPLES, load, patched, valid
from test_inspect import OFFLINE
from test_reader import encode

from opentlv_probe import workload
from opentlv_probe.callgrind import EVENTS, normalize, read_profile
from opentlv_probe.energy import Energy, EstimateResult, estimate, insufficiencies, read_calibration
from opentlv_probe.workload import SavedDocument


def calibration(name: str = "two-events", *patch: dict[str, Any]) -> SavedDocument:
    """A valid calibration: a published example with changes."""
    result = read_calibration(encode(patched(valid("energy-calibration", f"{name}.json"), list(patch))))
    assert result.document is not None, result.diagnostic
    return result


def refit(document: dict[str, Any], events: tuple[str, ...]) -> bool:
    """Write the model and baseline that follow from the samples. False when the events are not usable."""
    training, holdout = (companion_rules.with_role(document, role) for role in ("training", "holdout"))
    models = []
    for names in (events, ("Ir",)):
        solution = companion_rules.fit(training, names)
        if solution is None or min(solution) <= 0:
            return False
        texts = [companion_rules.decimal(value, 12) for value in solution]
        if "0" in texts:
            return False
        coefficients = dict(zip(names, texts, strict=True))
        models.append((coefficients, companion_rules.max_error(holdout, coefficients)))
    (coefficients, error), (baseline, baseline_error) = models
    document["model"] |= {"coefficients": coefficients, "max_error": error}
    document["baseline"] = {"coefficient": baseline["Ir"], "max_error": baseline_error}
    return True


def codes(result: EstimateResult) -> list[str]:
    return [reason.code for reason in result.reasons]


class CalibrationReaderTest(unittest.TestCase):
    def refused(self, data: bytes, code: str, location: str | None) -> None:
        result = read_calibration(data)
        self.assertEqual(found(result), (code, location), result.diagnostic)
        self.assertIsNone(result.document)

    def test_valid_examples(self) -> None:
        for entry in (EXAMPLES / "energy-calibration-1" / "valid").iterdir():
            with self.subTest(entry.name):
                data = entry.read_bytes()
                result = read_calibration(data)
                self.assertIsNone(result.diagnostic)
                self.assertEqual(result.document, json.loads(data))
                self.assertEqual((result.size, result.sha256), (len(data), hashlib.sha256(data).hexdigest()))

    def test_refused_examples(self) -> None:
        for case in load("examples/energy-calibration-1/invalid.json"):
            with self.subTest(case["name"]):
                data = encode(patched(valid("energy-calibration", case["base"]), case["patch"]))
                self.refused(data, case["code"], case["pointer"])

    def test_every_sample_and_reading_is_checked(self) -> None:
        # One change in each sample, compared with the first violation of `companion_rules`.
        base = valid("energy-calibration", "two-events.json")
        seen = set()
        for index in range(len(base["samples"])):
            at = f"/samples/{index}"
            changes = (
                change(f"{at}/profile/workload/definition/operations", 1),
                change(f"{at}/profile/workload/definition/region/loop", False),
                change(f"{at}/profile/events/Dr", {"status": "disabled"}),
                change(f"{at}/profile/events/Dr", {"status": "not-recorded"}),
                change(f"{at}/profile/events/D1mr", {"status": "counted", "count": 2**53 - 1}),
                change(f"{at}/profile/platform/system", "freebsd"),
                change(f"{at}/profile/valgrind/cache_simulation/ll/size", 1),
                change(f"{at}/readings/4/idle_uj", None),
                change(f"{at}/readings/4/idle_uj", base["samples"][index]["readings"][4]["energy_uj"]),
                change(f"{at}/readings/4/energy_uj", 50_000_000),
            )
            for patch in changes:
                with self.subTest(patch["path"], value=patch["value"]):
                    document = patched(base, [patch])
                    code, location = next(companion_rules.calibration_violations(document))
                    self.refused(encode(document), code, location)
                    seen.add(code)
        expected = {f"calibration.{name}" for name in ("sample", "reading", "fit", "validation")}
        expected |= {"workload.count", "workload.digest", "profile.event", "profile.count"}
        self.assertEqual(seen, expected)

    def test_the_idle_energy_of_an_included_policy_is_null(self) -> None:
        document = valid("energy-calibration", "two-events.json")
        document["measurement"]["idle"] = "included"
        self.refused(encode(document), "calibration.reading", "/samples/0/readings/0/idle_uj")
        for sample in document["samples"]:
            for reading in sample["readings"]:
                reading["idle_uj"] = None
        self.assertTrue(refit(document, ("Ir", "Dr")))
        self.assertIsNone(read_calibration(encode(document)).diagnostic)

    def test_documents_that_are_something_else(self) -> None:
        for document, location in (
            ([], "(document)"),
            ({}, "(document)"),
            ({"schema": None}, "/schema"),
            (valid("callgrind-profile", "all-events.json"), "/schema"),
        ):
            self.refused(encode(document), "calibration.unsupported", location)
        self.refused(b"", "json.syntax", "line 1 column 1")
        self.refused(b"\xef\xbb\xbf{}", "json.encoding", None)

    def test_every_member_is_required(self) -> None:
        base = valid("energy-calibration", "minimal.json")
        for name in base:
            if name != "schema":
                with self.subTest(name):
                    document = patched(base, [{"op": "remove", "path": f"/{name}"}])
                    self.refused(encode(document), "calibration.invalid", "(document)")

    def test_no_claim_of_validation_is_accepted(self) -> None:
        document = valid("energy-calibration", "minimal.json") | {"validated": True}
        self.refused(encode(document), "calibration.invalid", "(document)")

    def test_size_limit(self) -> None:
        data = encode(valid("energy-calibration", "minimal.json"))
        with mock.patch.object(workload, "DOCUMENT_LIMIT", len(data)):
            self.assertIsNone(read_calibration(data).diagnostic)
            self.refused(data + b"\n", "calibration.size", "(document)")

    def test_untrusted_text_is_escaped_and_shortened(self) -> None:
        base = valid("energy-calibration", "two-events.json")
        hostile = "\x1b[2J\u202e\r\n" + "x" * 5000
        for document in (
            base | {"schema": hostile},
            base | {hostile: 1},
            patched(base, [change("/target/name", hostile)]),
            patched(base, [change("/measurement/boundary", hostile)]),
        ):
            text = str(read_calibration(encode(document)).diagnostic)
            self.assertTrue(text.isprintable(), ascii(text))
            self.assertLess(len(text), 400)


class ModelTest(unittest.TestCase):
    def test_refused_values_name_the_right_one(self) -> None:
        base = valid("energy-calibration", "two-events.json")
        cases = (
            (change("/model/coefficients/Dr", "0.200000000001"), "the training samples give 0.2 for Dr"),
            (change("/baseline/coefficient", "0.197"), "the training samples give 0.197144809906 for Ir"),
            (change("/model/max_error", "0.0402"), "the holdout samples give 0.0403"),
            (change("/baseline/max_error", "0.242"), "the holdout samples give 0.2419"),
        )
        for patch, message in cases:
            diagnostic = read_calibration(encode(patched(base, [patch]))).diagnostic
            assert diagnostic is not None
            self.assertEqual(diagnostic.message, message)

    def test_random_calibrations_agree_with_the_transcription(self) -> None:
        # Other counts and readings in every sample. The expected model is that of `companion_rules`.
        rng = random.Random(95)
        usable = 0
        for number in range(60):
            document = valid("energy-calibration", "two-events.json")
            events = (("Ir", "Dr"), ("Ir", "Dw"), ("Ir", "Dr", "Dw"), ("Ir",))[number % 4]
            for sample in document["samples"]:
                counts = sample["profile"]["events"]
                counts["Ir"]["count"] = rng.randrange(10**9, 10**10)
                for event in ("Dr", "Dw"):
                    counts[event]["count"] = rng.randrange(10**8, 10**9)
                nanojoules = 0.15 * counts["Ir"]["count"] + 2 * counts["Dr"]["count"] + 3 * counts["Dw"]["count"]
                for reading in sample["readings"]:
                    reading["executions"] = rng.randrange(1, 20)
                    net = int(nanojoules * reading["executions"] * rng.uniform(0.9, 1.1) / 1000)
                    reading["energy_uj"] = net + reading["idle_uj"]
            if refit(document, events):
                usable += 1
                with self.subTest(number):
                    self.assertIsNone(read_calibration(encode(document)).diagnostic)
                    index = rng.randrange(5)
                    document["samples"][index]["readings"][0]["executions"] += 1
                    violation = next(companion_rules.calibration_violations(document), None)
                    self.assertEqual(found(read_calibration(encode(document))), violation)
        self.assertGreater(usable, 30)

    def test_events_without_a_unique_solution_are_not_usable(self) -> None:
        document = valid("energy-calibration", "two-events.json")
        for sample in document["samples"]:
            events = sample["profile"]["events"]
            events["Dr"]["count"] = events["Ir"]["count"] // 4
        result = read_calibration(encode(document))
        self.assertEqual(
            str(result.diagnostic),
            "calibration.fit: /model/coefficients: the training samples give no unique solution for Ir, Dr",
        )

    def test_fewer_samples_than_events_are_not_usable(self) -> None:
        document = valid("energy-calibration", "two-events.json")
        del document["samples"][1:4]
        self.assertIn("no unique solution", str(read_calibration(encode(document)).diagnostic))
        document = valid("energy-calibration", "two-events.json")
        document["model"]["coefficients"] = dict.fromkeys(EVENTS, "0.1")
        self.assertIn("no unique solution", str(read_calibration(encode(document)).diagnostic))

    def test_an_event_that_saves_energy_is_not_usable(self) -> None:
        document = valid("energy-calibration", "two-events.json")
        # The samples with more reads for each instruction now need less energy.
        for sample in document["samples"]:
            events = sample["profile"]["events"]
            net = (events["Ir"]["count"] // 2 - events["Dr"]["count"] // 2) // 1000
            for reading in sample["readings"]:
                reading |= {"executions": 1, "energy_uj": net + reading["idle_uj"]}
        self.assertEqual(
            str(read_calibration(encode(document)).diagnostic),
            "calibration.fit: /model/coefficients: the training samples give no positive coefficient for Dr",
        )

    def test_holdout_samples_never_change_the_coefficients(self) -> None:
        document = valid("energy-calibration", "two-events.json")
        document["samples"][6]["readings"][0]["energy_uj"] *= 2
        self.assertEqual(found(read_calibration(encode(document))), ("calibration.validation", "/model/max_error"))


class MinimumStandardTest(unittest.TestCase):
    def test_published_conditions(self) -> None:
        self.assertEqual(insufficiencies(calibration()), ())
        for case in load("examples/energy-calibration-1/insufficient.json"):
            with self.subTest(case["name"]):
                reasons = insufficiencies(calibration(case["base"].removesuffix(".json"), *case["patch"]))
                self.assertEqual([reason.code for reason in reasons], case["reasons"])

    def test_thresholds_are_inclusive(self) -> None:
        document = valid("energy-calibration", "two-events.json")
        smallest = min(companion_rules.net(r) for s in document["samples"] for r in s["readings"])
        for resolution, expected in ((smallest // 100, []), (smallest // 100 + 1, ["resolution"])):
            reasons = insufficiencies(calibration("two-events", change("/measurement/resolution_uj", resolution)))
            self.assertEqual([reason.code for reason in reasons], expected)

    def test_the_largest_error_of_a_quarter_is_accepted(self) -> None:
        # One holdout reading gets exactly this much more energy than the model predicts for it.
        for permille, expected in ((250, []), (251, ["error"])):
            document = valid("energy-calibration", "two-events.json")
            sample = document["samples"][6]
            counts = sample["profile"]["events"]
            predicted = Fraction("0.15") * counts["Ir"]["count"] + Fraction("0.2") * counts["Dr"]["count"]
            net = predicted * 10 * (1000 + permille) / 1000 / 1000
            self.assertEqual(net.denominator, 1)
            sample["readings"][0] |= {"executions": 10, "energy_uj": int(net), "idle_uj": 0}
            self.assertTrue(refit(document, ("Ir", "Dr")))
            self.assertEqual(Fraction(document["model"]["max_error"]), Fraction(permille, 1000))
            result = read_calibration(encode(document))
            self.assertEqual([reason.code for reason in insufficiencies(result)], expected)

    def test_an_invalid_calibration_has_no_conditions(self) -> None:
        for document in (read_calibration(b"{}"), example("all-events")):
            with self.assertRaises(ValueError):
                insufficiencies(document)


class EstimateTest(unittest.TestCase):
    def test_two_joules_for_half_a_million_operations(self) -> None:
        # The values of the specification, written out and not calculated.
        result = estimate(example("all-events"), calibration())
        self.assertEqual(result.reasons, ())
        found = result.estimate
        assert found is not None
        self.assertEqual(result.normalized.operations, 500_000)
        self.assertEqual(found.region, Energy(Fraction(2), Fraction("1.9194"), Fraction("2.0806"), "J"))
        self.assertEqual(
            found.per_million, Energy(Fraction(4), Fraction("3.8388"), Fraction("4.1612"), "J per million operations")
        )
        self.assertEqual(
            found.per_operation, Energy(Fraction(4000), Fraction("3838.8"), Fraction("4161.2"), "nJ per operation")
        )
        self.assertEqual((found.max_error, found.baseline_error), (Fraction("0.0403"), Fraction("0.2419")))

    def test_published_estimates_and_reasons(self) -> None:
        for case in load("examples/compatibility-1.json")["estimates"]:
            with self.subTest(case["name"]):
                profile = example(case["profile"].removesuffix(".json"), *case["patch"])
                result = estimate(profile, calibration(case["calibration"].removesuffix(".json")))
                self.assertEqual(codes(result), case["reasons"])
                # The counts are there with and without an estimate.
                self.assertEqual(result.normalized, normalize(profile))
                if case["nj_per_operation"] is None:
                    self.assertIsNone(result.estimate)
                else:
                    assert result.estimate is not None
                    self.assertEqual(result.estimate.per_operation.value, Fraction(case["nj_per_operation"]))

    def test_insufficient_calibrations_give_no_energy(self) -> None:
        for case in load("examples/energy-calibration-1/insufficient.json"):
            with self.subTest(case["name"]):
                model = calibration(case["base"].removesuffix(".json"), *case["patch"])
                result = estimate(example("all-events"), model)
                self.assertIsNone(result.estimate)
                self.assertEqual(result.reasons[0].code, "calibration-insufficient")
                self.assertIn(", ".join(case["reasons"]), result.reasons[0].message)

    def test_reasons_name_the_values(self) -> None:
        cases = {
            '/platform: the calibration has {"architecture": "x86_64", "system": "linux"}, '
            'and the profile has {"architecture": "aarch64", "system": "linux"}': change(
                "/platform/architecture", "aarch64"
            ),
            '/valgrind/version: the calibration has "3.22.0", and the profile has "3.26.0"': change(
                "/valgrind/version", "3.26.0"
            ),
            "/events/Dr: the model needs events that were not counted: Dr is not-recorded": change(
                "/events/Dr", {"status": "not-recorded"}
            ),
            "/events: outside the range of the holdout samples: Dr per Ir": change("/events/Dr/count", 10**10),
        }
        for text, patch in cases.items():
            (reason,) = estimate(example("all-events", patch), calibration()).reasons
            self.assertEqual(str(reason).split(": ", 1)[1], text)

    def test_the_range_includes_its_ends(self) -> None:
        # The holdout samples have 12,000 to 28,000 Ir per operation and 0.15 to 0.45 Dr per Ir.
        cases = {
            (12_000, 1_800): [],
            (28_000, 12_600): [],
            (11_999, 3_000): ["workload-range"],
            (28_001, 7_000): ["workload-range"],
            (20_000, 2_999): ["workload-range"],
            (20_000, 9_001): ["workload-range"],
        }
        for (instructions, reads), expected in cases.items():
            with self.subTest(instructions=instructions, reads=reads):
                profile = example(
                    "all-events",
                    change("/events/Ir/count", instructions * 500_000),
                    change("/events/Dr/count", reads * 500_000),
                )
                self.assertEqual(codes(estimate(profile, calibration())), expected)

    def test_synthetic_evidence_is_marked(self) -> None:
        for evidence in ("synthetic", "native"):
            found = estimate(example("all-events"), calibration("two-events", change("/evidence", evidence))).estimate
            assert found is not None
            self.assertIs(found.synthetic, evidence == "synthetic")

    def test_provenance_is_kept(self) -> None:
        directory = EXAMPLES / "energy-calibration-1" / "valid"
        data = (directory / "two-events.json").read_bytes()
        profile = example("all-events")
        for result in (
            estimate(profile, read_calibration(data)),
            estimate(example("all-events", change("/platform/system", "freebsd")), read_calibration(data)),
        ):
            self.assertEqual(result.calibration.sha256, hashlib.sha256(data).hexdigest())
            self.assertEqual(result.calibration.document, json.loads(data))
        self.assertIs(estimate(profile, read_calibration(data)).normalized.profile, profile)

    def test_the_order_of_members_has_no_effect(self) -> None:
        document = valid("energy-calibration", "two-events.json")
        document["model"]["coefficients"] = {"Dr": "0.2", "Ir": "0.15"}
        reordered = read_calibration(json.dumps(document).encode("utf-8"))
        self.assertIsNone(reordered.diagnostic)
        first, second = (estimate(example("all-events"), model) for model in (calibration(), reordered))
        self.assertEqual(first.estimate, second.estimate)

    def test_the_model_with_more_events_beats_the_baseline_on_the_holdout_samples(self) -> None:
        # Both models predict workloads that the fit did not use. The energies are recalculated here.
        document = valid("energy-calibration", "two-events.json")
        errors: dict[str, list[Fraction]] = {"model": [], "baseline": []}
        for sample in companion_rules.with_role(document, "holdout"):
            counts = sample["profile"]["events"]
            predictions = {
                "model": Fraction("0.15") * counts["Ir"]["count"] + Fraction("0.2") * counts["Dr"]["count"],
                "baseline": Fraction("0.197144809906") * counts["Ir"]["count"],
            }
            for reading in sample["readings"]:
                native = Fraction(1000 * (reading["energy_uj"] - reading["idle_uj"]), reading["executions"])
                for name, predicted in predictions.items():
                    errors[name].append(abs(native / predicted - 1))
        found = estimate(example("all-events"), calibration()).estimate
        assert found is not None
        for name, recorded in (("model", found.max_error), ("baseline", found.baseline_error)):
            self.assertLessEqual(max(errors[name]), recorded)
            self.assertLess(recorded - max(errors[name]), Fraction(1, 10_000))
        self.assertLess(found.max_error, found.baseline_error)

    def test_invalid_documents_have_no_result(self) -> None:
        profile, model = example("all-events"), calibration()
        for first, second in (
            (read_profile(b"{}"), model),
            (profile, read_calibration(b"{}")),
            (model, model),
            (profile, profile),
        ):
            with self.assertRaises(ValueError):
                estimate(first, second)

    def test_inputs_are_not_changed(self) -> None:
        profile, model = example("all-events"), calibration()
        before = copy.deepcopy((profile.document, model.document))
        estimate(profile, model)
        self.assertEqual((profile.document, model.document), before)


class SpecificationTest(unittest.TestCase):
    def test_the_python_example(self) -> None:
        text = (Path(__file__).parent.parent / "docs" / "energy-evidence.md").read_text(encoding="utf-8")
        code = text.split("<!-- estimate example -->\n\n```python\n")[1].split("```")[0]
        base = valid("callgrind-profile", "all-events.json")
        cases = {
            "x86_64": ["synthetic: 4.0000 (3.8388 to 4.1612) J per million operations"],
            "aarch64": ["Ir: 20000 events per operation", "no estimate: platform: /platform: the calibration has "],
        }
        for architecture, expected in cases.items():
            with self.subTest(architecture), tempfile.TemporaryDirectory(prefix="probe-energy-") as directory:
                profile = patched(base, [change("/platform/architecture", architecture)])
                (Path(directory) / "profile.json").write_bytes(encode(profile))
                (Path(directory) / "calibration.json").write_bytes(
                    encode(valid("energy-calibration", "two-events.json"))
                )
                result = subprocess.run(
                    [sys.executable, "-c", code], cwd=directory, capture_output=True, text=True, timeout=60, check=False
                )
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                lines = result.stdout.splitlines()
                self.assertEqual(len(lines), len(expected))
                for line, start in zip(lines, expected, strict=True):
                    self.assertTrue(line.startswith(start), line)

    def test_a_process_without_network_and_children_gives_the_same_result(self) -> None:
        code = OFFLINE.removesuffix("raise SystemExit(main())\n") + (
            "import json\n"
            "from opentlv_probe.callgrind import read_profile\n"
            "from opentlv_probe.energy import estimate, read_calibration\n"
            "profile, *models = [text.encode('utf-8') for text in json.loads(sys.stdin.buffer.read())]\n"
            "results = [estimate(read_profile(profile), read_calibration(model)) for model in models]\n"
            "sys.stdout.buffer.write(repr(results).encode('utf-8'))\n"
        )
        profile = encode(valid("callgrind-profile", "all-events.json"))
        models = [encode(valid("energy-calibration", f"{name}.json")) for name in ("two-events", "minimal")]
        texts = [data.decode("utf-8") for data in (profile, *models)]
        result = subprocess.run(
            [sys.executable, "-c", code], input=encode(texts), capture_output=True, timeout=60, check=False
        )
        self.assertEqual(result.stderr, b"")
        expected = [estimate(read_profile(profile), read_calibration(model)) for model in models]
        self.assertEqual([item.estimate is None for item in expected], [False, True])
        self.assertEqual(result.stdout.decode("utf-8"), repr(expected))


if __name__ == "__main__":
    unittest.main()

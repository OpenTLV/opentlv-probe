# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The energy comparison, its artifact, its Markdown view, and the `energy` command.

The documents are the published examples and changed copies of them.
`companion_rules` and `recalculated` give the expected values separately.
"""

from __future__ import annotations

import hashlib
import json
import random
import tempfile
import unittest
from collections.abc import Iterator
from fractions import Fraction
from importlib.resources import files
from pathlib import Path
from typing import Any
from unittest import mock

import companion_rules
from jsonschema import Draft202012Validator
from test_callgrind import change
from test_companion import load, patched, valid
from test_inspect import run
from test_reader import encode

from opentlv_probe import energy_compare
from opentlv_probe.callgrind import EVENTS, read_profile
from opentlv_probe.energy import Energy, Estimate, read_calibration
from opentlv_probe.energy_compare import (
    ENERGY_COMPARISON_SCHEMA,
    EnergyInput,
    EnergyResult,
    compare_energy,
    decimal_text,
    energy_comparison_text,
)
from opentlv_probe.views import energy_view

REFERENCE = valid("callgrind-profile", "all-events.json")
CALIBRATION = valid("energy-calibration", "two-events.json")
OPERATIONS = 500_000


def counts(instructions: int, reads: int) -> dict[str, Any]:
    """The reference with other counts per operation."""
    changes = [change("/events/Ir/count", instructions * OPERATIONS), change("/events/Dr/count", reads * OPERATIONS)]
    return patched(REFERENCE, changes)


def compared(*profiles: dict[str, Any], calibration: dict[str, Any] | None = CALIBRATION) -> dict[str, Any]:
    """Return the artifact as it is written, for profiles named by their index."""
    inputs = [EnergyInput(f"{index}.json", read_profile(encode(item))) for index, item in enumerate(profiles)]
    model = None if calibration is None else EnergyInput("calibration.json", read_calibration(encode(calibration)))
    document: dict[str, Any] = json.loads(energy_comparison_text(compare_energy(inputs, model)))
    return document


def leaves(value: Any) -> Iterator[Any]:
    """The values of an artifact. A list of plain values is one of them."""
    if isinstance(value, dict) or (isinstance(value, list) and value and isinstance(value[0], dict)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from leaves(item)
    else:
        yield value


def codes(item: dict[str, Any]) -> list[str]:
    return [reason["code"] for reason in item["reasons"]]


class NumberTest(unittest.TestCase):
    def test_written_numbers(self) -> None:
        for value, nearest, down, up in (
            ("0", "0", "0", "0"),
            ("4", "4", "4", "4"),
            ("1/3", "0.333333", "0.333333", "0.333334"),
            ("-1/3", "-0.333333", "-0.333334", "-0.333333"),
            ("2000001/2", "1000000", "1000000", "1000001"),
            ("123456789", "123456789", "123456789", "123456789"),
            ("9.9999996", "10", "9.99999", "10"),
            ("0.1", "0.1", "0.1", "0.1"),
            ("1/9007199254740991", "0.000000000000000111022", "0.000000000000000111022", "0.000000000000000111023"),
        ):
            with self.subTest(value):
                number = Fraction(value)
                self.assertEqual([decimal_text(number, way) for way in (0, -1, 1)], [nearest, down, up])

    def test_random_numbers_are_close_and_rounded_in_the_right_direction(self) -> None:
        rng = random.Random(96)
        for _ in range(3000):
            value = Fraction(rng.randrange(1, 10 ** rng.randrange(1, 18)), rng.randrange(1, 10 ** rng.randrange(1, 18)))
            value *= rng.choice((1, -1))
            low, near, high = (Fraction(decimal_text(value, way)) for way in (-1, 0, 1))
            self.assertLessEqual(low, value)
            self.assertLessEqual(value, high)
            self.assertIn(near, (low, high))
            self.assertLessEqual(high - low, abs(value) / 100_000)
            self.assertNotEqual(near, 0)


class ComparisonTest(unittest.TestCase):
    def test_a_supported_estimate(self) -> None:
        document = compared(REFERENCE)
        self.assertEqual(document["comparisons"], [])
        (item,) = document["runs"]
        self.assertEqual(item["reasons"], [])
        expected = {"value": "4", "low": "3.8388", "high": "4.1612", "unit": "J per million operations"}
        self.assertEqual(item["estimate"]["per_million"], expected)
        self.assertEqual(item["estimate"]["region"], {"value": "2", "low": "1.9194", "high": "2.0806", "unit": "J"})
        self.assertEqual(item["estimate"]["evidence"], "synthetic")

    def test_identity_and_evidence_are_kept(self) -> None:
        document = compared(REFERENCE, counts(14_000, 3_500))
        for item, source in zip(document["runs"], (REFERENCE, counts(14_000, 3_500)), strict=True):
            self.assertEqual(item["sha256"], hashlib.sha256(encode(source)).hexdigest())
            for name in ("source", "implementation", "build", "platform", "valgrind"):
                self.assertEqual(item[name], source[name])
            self.assertEqual(item["workload"]["digest"], source["workload"]["digest"])
            for event in EVENTS:
                recorded = item["counters"][event]
                per_operation = recorded.pop("per_operation", None)
                self.assertEqual(recorded, source["events"][event])
                if per_operation is not None:
                    self.assertEqual(Fraction(per_operation), companion_rules.per_operation(source, event))
        self.assertEqual(document["calibration"]["sha256"], hashlib.sha256(encode(CALIBRATION)).hexdigest())
        for name in ("id", "revision", "evidence", "target", "measurement", "model", "baseline"):
            self.assertEqual(document["calibration"][name], CALIBRATION[name])

    def test_counts_only(self) -> None:
        document = compared(REFERENCE, counts(14_000, 3_500), calibration=None)
        self.assertIsNone(document["calibration"])
        self.assertEqual([codes(item) for item in document["runs"]], [["no-calibration"]] * 2)
        (result,) = document["comparisons"]
        self.assertEqual((result["result"], result["difference"]), ("counts-only", None))
        self.assertEqual([reason["location"] for reason in result["reasons"]], ["/runs/0/reasons", "/runs/1/reasons"])

        document = compared(REFERENCE, patched(REFERENCE, [change("/events/Dr", {"status": "not-recorded"})]))
        self.assertEqual(codes(document["runs"][1]), ["event-unavailable"])
        self.assertIsNone(document["runs"][1]["estimate"])
        self.assertEqual(document["runs"][1]["counters"]["Dr"], {"status": "not-recorded"})
        self.assertEqual([r["location"] for r in document["comparisons"][0]["reasons"]], ["/runs/1/reasons"])

    def test_a_count_of_zero_is_not_a_missing_count(self) -> None:
        profile = patched(REFERENCE, [change("/events/Bim/count", 0)])
        event = compared(profile)["runs"][0]["counters"]["Bim"]
        self.assertEqual(event, {"status": "counted", "count": 0, "per_operation": "0"})

    def test_an_insufficient_calibration_gives_no_energy(self) -> None:
        document = compared(REFERENCE, REFERENCE, calibration=valid("energy-calibration", "minimal.json"))
        self.assertIn("calibration-insufficient", codes(document["runs"][0]))
        self.assertTrue(document["calibration"]["insufficiencies"])
        self.assertEqual(document["comparisons"][0]["result"], "counts-only")

    def test_incompatible_profiles_are_refused_with_every_published_reason(self) -> None:
        seen = set()
        for case in load("examples/compatibility-1.json")["comparisons"]:
            with self.subTest(case["name"]):
                first = valid("callgrind-profile", case["first"])
                second = patched(valid("callgrind-profile", case["second"]), case["patch"])
                (result,) = compared(first, second)["comparisons"]
                if case["reasons"]:
                    self.assertEqual((result["result"], codes(result)), ("refused", case["reasons"]))
                    self.assertIsNone(result["difference"])
                else:
                    self.assertNotEqual(result["result"], "refused")
                seen |= set(case["reasons"])
        version = patched(REFERENCE, [change("/valgrind/version", "3.26.0")])
        self.assertEqual(codes(compared(REFERENCE, version)["comparisons"][0]), ["valgrind-version"])
        self.assertEqual(seen, {"workload", "platform", "simulation-settings"})

    def test_results_and_differences(self) -> None:
        # The energies are 4 J and, in the order of the cases, 4, 3.92, 2.8, and 5 J per million operations.
        for (instructions, reads), expected, difference in (
            ((20_000, 5_000), "inconclusive", ("0", "-0.3224", "0.3224")),
            ((19_600, 4_900), "inconclusive", ("-0.08", "-0.399176", "0.239176")),
            ((14_000, 3_500), "lower", ("-1.2", "-1.47404", "-0.92596")),
            ((25_000, 6_250), "higher", ("1", "0.6373", "1.3627")),
        ):
            with self.subTest(instructions):
                (result,) = compared(REFERENCE, counts(instructions, reads))["comparisons"]
                self.assertEqual((result["result"], result["reasons"]), (expected, []))
                found = result["difference"]
                self.assertEqual((found["value"], found["low"], found["high"]), difference)

    def test_random_results_agree_with_the_transcription_and_exchange(self) -> None:
        rng, error = random.Random(96), Fraction(CALIBRATION["model"]["max_error"])
        coefficients = CALIBRATION["model"]["coefficients"]
        profiles = [counts(rng.randrange(18_000, 23_000), rng.randrange(4_000, 6_000)) for _ in range(40)]
        energies = [companion_rules.energy(item, coefficients) for item in profiles]
        found = set()
        for start in (0, 1):
            document = compared(profiles[start], *profiles)
            for other, result in zip(energies, document["comparisons"], strict=True):
                first = energies[start]
                lower, higher = other * (1 + error) < first * (1 - error), other * (1 - error) > first * (1 + error)
                expected = "lower" if lower else "higher" if higher else "inconclusive"
                self.assertEqual(result["result"], expected)
                found.add(expected)
        self.assertEqual(found, {"lower", "higher", "inconclusive"})
        opposite = {"lower": "higher", "higher": "lower", "inconclusive": "inconclusive"}
        for item in profiles[1:12]:
            (one,), (two,) = (compared(*pair)["comparisons"] for pair in ((profiles[0], item), (item, profiles[0])))
            self.assertEqual(two["result"], opposite[one["result"]])

    def test_intervals_that_touch_are_inconclusive(self) -> None:
        # With a largest error of a fifth, 24 has the bounds 19.2 and 28.8. The high of 16 is also 19.2, and the low of 36 is 28.8.
        def made(value: int) -> Estimate:
            energy = Energy(Fraction(value), Fraction(value * 4, 5), Fraction(value * 6, 5), "J per million operations")
            return Estimate(energy, energy, energy, Fraction(1, 5), Fraction(1, 5), True)

        with mock.patch.object(energy_compare, "decimal_text", lambda value, way=0: str(value)):
            for value, expected in ((16, "inconclusive"), (15, "lower"), (36, "inconclusive"), (37, "higher")):
                self.assertEqual(energy_compare._comparison(1, (), made(24), made(value))["result"], expected)

    def test_no_profile_and_invalid_documents(self) -> None:
        good, bad = (EnergyInput("p", read_profile(encode(item))) for item in (REFERENCE, {}))
        model = EnergyInput("c", read_calibration(b"{}"))
        for profiles, calibration in (((), None), ((bad,), None), ((good, bad), None), ((good,), model)):
            with self.assertRaises(ValueError):
                compare_energy(profiles, calibration)


class ArtifactTest(unittest.TestCase):
    schema = json.loads(
        (files("opentlv_probe") / "comparison" / "schemas" / "energy-comparison-1.schema.json").read_bytes()
    )

    def test_the_published_schema(self) -> None:
        Draft202012Validator.check_schema(self.schema)
        self.assertEqual(self.schema["$id"], ENERGY_COMPARISON_SCHEMA)
        definitions = self.schema["$defs"]
        results = definitions["result"]["properties"]["result"]["enum"]
        self.assertEqual(results, [result.value for result in EnergyResult])
        self.assertEqual(list(definitions["run"]["properties"]["counters"]["properties"]), list(EVENTS))
        # Definitions that the companion artifacts share are equal.
        shared = load("schemas/energy-calibration-1.schema.json")["$defs"]
        for name in ("platform", "valgrind", "cache", "operation", "region", "identity", "label", "digest", "sha256"):
            self.assertEqual(definitions[name], shared[name])

    def test_contradictory_artifacts_are_never_written(self) -> None:
        document = compared(REFERENCE, counts(14_000, 3_500))
        missing = compared(REFERENCE, REFERENCE, calibration=None)
        for base, patch in (
            (document, change("/runs/0/estimate", None)),
            (missing, change("/runs/0/reasons", [])),
            (document, change("/runs/0/estimate/per_million/value", "1e3")),
            (document, change("/runs/0/estimate/per_million/value", "4.0")),
            (document, change("/runs/0/estimate/per_million/unit", "J")),
            (document, change("/runs/0/counters/Dr", {"status": "disabled", "count": 0})),
            (document, change("/comparisons/0/result", "refused")),
            (missing, change("/comparisons/0/result", "lower")),
            (document, change("/comparisons/0/difference", None)),
            (document, change("/runs", [])),
        ):
            with self.subTest(patch["path"], value=patch["value"]), self.assertRaises(ValueError):
                energy_comparison_text(patched(base, [patch]))


class ViewTest(unittest.TestCase):
    def artifacts(self) -> list[dict[str, Any]]:
        unavailable = patched(REFERENCE, [change("/events/Dr", {"status": "not-recorded"})])
        other = patched(REFERENCE, [change("/platform/architecture", "aarch64")])
        return [
            compared(REFERENCE),
            compared(REFERENCE, calibration=None),
            compared(REFERENCE, counts(19_600, 4_900), counts(14_000, 3_500), counts(25_000, 6_250), unavailable, other),
            compared(REFERENCE, REFERENCE, calibration=valid("energy-calibration", "minimal.json")),
        ]

    def test_every_value_of_the_artifact_is_shown(self) -> None:
        for document in self.artifacts():
            text = energy_view(document)
            for item in document["comparisons"]:
                # The indexes are shown as the names of the runs.
                self.assertIn(f"| `run {item.pop('run')}` | `{item['result']}` |", text)
                self.assertEqual(item.pop("reference"), 0)
            for value in leaves(document):
                shown = json.dumps(value, ensure_ascii=False).replace("`", "\\u0060").replace("|", "\\u007c")
                # Enumeration values and the numbers of tables have no quotation marks.
                # The code of a reason can also be a label.
                forms = (f"`{shown}`", f"`{value}`", f"`{shown} (", f"- {value}:")
                self.assertTrue(any(form in text for form in forms), value)

    def test_synthetic_evidence_is_prominent(self) -> None:
        for evidence in ("synthetic", "native"):
            text = energy_view(compared(REFERENCE, calibration=CALIBRATION | {"evidence": evidence}))
            self.assertEqual("**Synthetic evidence:**" in text.split("## ")[0], evidence == "synthetic")
            self.assertIn(f"| `0.0403` | `{evidence}` |", text)

    def test_a_missing_estimate_is_never_shown_as_a_number(self) -> None:
        text = energy_view(compared(REFERENCE, calibration=None))
        cells = " | ".join(["`no estimate`"] * 4)
        self.assertIn(f"| `reference` | {cells} | `no-calibration` |", text)
        self.assertNotIn(" J per million operations`", text)

    def test_untrusted_text_never_becomes_markup(self) -> None:
        hostile = "`|<b>[x](y)**\u202e"
        profile = patched(REFERENCE, [change("/implementation/name", hostile), change("/source/run", hostile)])
        model = patched(CALIBRATION, [change("/target/name", hostile)])
        text = energy_view(compared(profile, REFERENCE, calibration=model))
        self.assertIn("\\u0060\\u007c<b>", text)
        for line in text.splitlines():
            self.assertEqual(line.count("`") % 2, 0, line)
            self.assertNotIn("<b>", "".join(line.split("`")[::2]))
        self.assertNotIn("\u202e", text)


class CommandTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-energy-compare-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.first = self.file("first.json", encode(REFERENCE))
        self.second = self.file("second.json", encode(counts(14_000, 3_500)))
        self.model = self.file("calibration.json", encode(CALIBRATION))
        self.target = str(self.directory / "out.json")

    def file(self, name: str, data: bytes) -> str:
        path = self.directory / name
        path.write_bytes(data)
        return str(path)

    def test_outputs(self) -> None:
        view = str(self.directory / "out.md")
        inputs = (self.first, self.second, "--calibration", self.model)
        code, out, err = run("energy", *inputs, "--json", self.target, "--markdown", view)
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(err.splitlines()[-1], "run 1 compared with run 0: lower")
        written = Path(self.target).read_bytes().decode("utf-8")
        self.assertEqual(Path(view).read_bytes().decode("utf-8"), energy_view(json.loads(written)))
        self.assertEqual(run("energy", *inputs, "--json", "-")[1], written)
        self.assertEqual([item["path"] for item in json.loads(written)["runs"]], [self.first, self.second])

    def test_the_exit_code_never_depends_on_the_result(self) -> None:
        other = self.file("other.json", encode(patched(REFERENCE, [change("/platform/system", "freebsd")])))
        for inputs in ((self.first,), (self.first, other), (self.first, self.second, "--calibration", self.model)):
            self.assertEqual(run("energy", *inputs, "--markdown", "-")[0], 0)

    def test_invalid_documents(self) -> None:
        bad = self.file("bad.json", b"{}")
        for inputs in ((self.first, bad), (bad, bad), (self.first, "--calibration", bad)):
            code, out, err = run("energy", *inputs, "--json", self.target)
            self.assertEqual((code, out), (1, ""))
            self.assertIn(f"{bad}: ", err)
            self.assertIn(".unsupported: (document)", err)
        code, _, err = run("energy", self.model, "--json", self.target)
        self.assertEqual((code, "profile.unsupported: /schema" in err), (1, True))
        self.assertFalse(Path(self.target).exists())

    def test_misuse(self) -> None:
        missing = str(self.directory / "missing.json")
        before = {path.name: path.read_bytes() for path in self.directory.iterdir()}
        for arguments in (
            (),
            (self.first,),
            ("--json", self.target),
            (missing, "--json", self.target),
            (self.first, "--calibration", missing, "--json", self.target),
            (self.first, "--json", self.first),
            (self.first, "--calibration", self.model, "--markdown", self.model),
            (self.first, "--json", self.target, "--markdown", self.target),
            (self.first, "--json", "-", "--markdown", "-"),
            (self.first, "--json", str(self.directory)),
        ):
            with self.subTest(arguments):
                code, out, err = run("energy", *arguments)
                self.assertEqual((code, out), (2, ""), err)
        # Misuse takes precedence over an invalid document.
        self.assertEqual(run("energy", missing, self.file("bad.json", b"{}"), "--json", self.target)[0], 2)
        (self.directory / "bad.json").unlink()
        self.assertEqual({path.name: path.read_bytes() for path in self.directory.iterdir()}, before)


if __name__ == "__main__":
    unittest.main()

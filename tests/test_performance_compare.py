# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The performance comparison, its artifact, its Markdown view, and the `performance` command.

The measurements are the published examples with other invented samples.
`companion_rules` gives the expected decisions separately.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import random
import statistics
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from fractions import Fraction
from importlib.resources import files
from pathlib import Path
from typing import Any

import companion_rules
from jsonschema import Draft202012Validator
from test_callgrind import change
from test_companion import load, patched, valid
from test_energy_compare import leaves
from test_inspect import OFFLINE, run
from test_reader import DATA, encode

from opentlv_probe.decimals import decimal_text
from opentlv_probe.performance import METRICS, UNITS, Incompatibility, Quantity, incompatibilities, read_measurement
from opentlv_probe.performance_compare import (
    MINIMUM_SAMPLES,
    PERFORMANCE_COMPARISON_SCHEMA,
    ContradictorySide,
    PerformanceInput,
    PerformanceResult,
    central_rank,
    compare_performance,
    performance_comparison_text,
)
from opentlv_probe.reporting import package_version
from opentlv_probe.views import performance_view

ARTIFACT = "performance-measurement"
OPERATIONS = 500_000
COUNTERS = ("allocations", "allocated_bytes", "peak_live_bytes")
UNSUPPORTED, NOT_RECORDED = {"status": "unsupported"}, {"status": "not-recorded"}
STEADY = [1_000_000_000 + step * 1_000_000 for step in (0, 4, -2, 1, 10, 3)]

Counter = int | dict[str, Any]


def counter(value: Counter) -> dict[str, Any]:
    return value if isinstance(value, dict) else {"status": "counted", "value": value}


def timing(times: Sequence[int], *patch: dict[str, Any]) -> dict[str, Any]:
    samples = [{"id": f"sample-{index}", "elapsed_ns": time} for index, time in enumerate(times, 1)]
    return patched(valid(ARTIFACT, "timing.json"), [change("/samples", samples), *patch])


def allocation(rows: Sequence[tuple[Counter, Counter, Counter]], *patch: dict[str, Any]) -> dict[str, Any]:
    samples = [
        {"id": f"sample-{index}", **dict(zip(COUNTERS, map(counter, row), strict=True))}
        for index, row in enumerate(rows, 1)
    ]
    base = patched(valid(ARTIFACT, "allocation.json"), [change("/samples", samples), *patch])
    return base | {"implementation": valid(ARTIFACT, "timing.json")["implementation"]}


def process_memory(peaks: Sequence[Counter], *patch: dict[str, Any]) -> dict[str, Any]:
    samples = [{"id": f"sample-{index}", "peak_process_bytes": counter(peak)} for index, peak in enumerate(peaks, 1)]
    base = patched(valid(ARTIFACT, "process-memory.json"), [change("/samples", samples), *patch])
    return base | {"implementation": valid(ARTIFACT, "timing.json")["implementation"]}


def inputs(name: str, documents: Sequence[dict[str, Any]]) -> list[PerformanceInput]:
    found = [PerformanceInput(f"{name}-{i}.json", read_measurement(encode(item))) for i, item in enumerate(documents)]
    for item in found:
        assert item.saved.document is not None, item.saved.diagnostic
    return found


def compared(baseline: Sequence[dict[str, Any]], candidate: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Return the artifact as it is written."""
    document: dict[str, Any] = json.loads(
        performance_comparison_text(compare_performance(inputs("b", baseline), inputs("c", candidate)))
    )
    return document


def metric(document: dict[str, Any], quantity: str) -> dict[str, Any]:
    (found,) = (item for item in document["metrics"] if item["quantity"] == quantity)
    return dict(found)


def results(document: dict[str, Any]) -> dict[str, str]:
    return {item["quantity"]: item["result"] for item in document["metrics"]}


def codes(item: dict[str, Any]) -> list[str]:
    return [reason["code"] for reason in item["reasons"]]


def golden() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """A baseline and a candidate whose comparison has every result but `equal`."""
    bytes_, live = 64_000_000, 192
    baseline = [
        timing(STEADY),
        allocation([(1_000_000, bytes_ + step * OPERATIONS, live) for step in (0, 9, 2, 5, 1, 4)]),
        process_memory([3_145_728] * 6),
    ]
    candidate = [
        timing([time * 4 // 5 for time in STEADY]),
        allocation([(1_500_000, bytes_ + step * OPERATIONS, UNSUPPORTED) for step in (3, 7, 12, 8, 5, 6)]),
        process_memory([3_000_000] * 6, change("/method/window", "measured-region")),
    ]
    new = {"name": "example-library", "version": "2.0.0"}
    return baseline, [item | {"implementation": new} for item in candidate]


class CompatibilityTest(unittest.TestCase):
    def test_every_published_example(self) -> None:
        seen = set()
        for case in load(f"examples/{ARTIFACT}-1/compatibility.json"):
            first = valid(ARTIFACT, case["first"])
            second = patched(valid(ARTIFACT, case["second"]), case["patch"])
            one, two = (read_measurement(encode(item)) for item in (first, second))
            for name, expected in case["metrics"].items():
                with self.subTest(case["name"], metric=name):
                    for pair in ((one, two), (two, one)):
                        found = incompatibilities(*pair, name)
                        self.assertEqual(list(dict.fromkeys(item.code for item in found)), expected)
                    self.assertEqual(companion_rules.measurement_refusals(first, second, name), expected)
                    seen |= set(expected)
        self.assertEqual(seen, {item.value for item in Incompatibility})

    def test_random_conditions_agree_with_the_transcription(self) -> None:
        rng = random.Random(112)
        shared = [
            change("/evidence", "native"),
            change("/platform/architecture", "aarch64"),
            change("/environment/cpu", "other"),
            change("/environment/configuration", "other"),
            change("/environment/runtime", []),
            change("/method/tool/version", "9"),
        ]
        own = {
            "timing": [change("/method/clock/name", "other"), change("/method/clock/resolution_ns", 10_000_001)],
            "allocation": [change("/method/threads", "all"), change("/method/byte_basis", "reserved")],
            "process-memory": [change("/method/quantity", "peak-cgroup-memory"), change("/method/processes", "tree")],
        }
        for _ in range(300):
            kind = rng.choice(list(own))
            changes = [*shared, *own[kind]]
            base = valid(ARTIFACT, f"{kind}.json")
            first, second = (patched(base, rng.sample(changes, rng.randrange(4))) for _ in range(2))
            for name in companion_rules.METRICS[kind]:
                found = incompatibilities(read_measurement(encode(first)), read_measurement(encode(second)), name)
                expected = companion_rules.measurement_refusals(first, second, name)
                self.assertEqual(list(dict.fromkeys(item.code for item in found)), expected)

    def test_invalid_documents(self) -> None:
        good = read_measurement(encode(valid(ARTIFACT, "timing.json")))
        for pair in ((good, read_measurement(b"{}")), (read_measurement(b"{}"), good)):
            with self.assertRaises(ValueError):
                incompatibilities(*pair, "elapsed_ns")


class PolicyTest(unittest.TestCase):
    def test_the_central_range_covers_the_median_of_independent_samples(self) -> None:
        # The chance that fewer than `rank` of `count` values are on one side of the median, twice.
        for count in range(1, 400):
            rank = central_rank(count)
            self.assertEqual(rank is None, count < MINIMUM_SAMPLES)
            if rank is not None:
                self.assertGreaterEqual(rank, 1)
                missed = Fraction(2 * sum(math.comb(count, k) for k in range(rank)), 2**count)
                self.assertLessEqual(missed, Fraction(5, 100), count)
                self.assertGreaterEqual(count - 2 * (rank - 1), count / 2)
        # With one sample fewer than the minimum, even the range of all samples does not suffice.
        self.assertGreater(Fraction(2, 2 ** (MINIMUM_SAMPLES - 1)), Fraction(5, 100))
        self.assertEqual([central_rank(count) for count in (6, 8, 9, 12, 15, 20, 100, 10_000)], [1, 1, 2, 3, 4, 5, 25, 2500])

    def test_random_samples_agree_with_the_transcription_and_exchange(self) -> None:
        rng, seen = random.Random(112), set()
        opposite = {"improvement": "regression", "regression": "improvement"}
        for _ in range(80):
            width = rng.choice((1, 60))
            first, second = (
                [center + rng.randrange(width) for _ in range(rng.choice((5, 6, 7, 9, 14, 31)))]
                for center in (1_000_000, 1_000_000 + rng.choice((-50, -20, 0, 0, 20, 50)))
            )
            document = compared([timing(first)], [timing(second)])
            time, throughput = metric(document, "time-per-operation"), metric(document, "throughput")
            expected = companion_rules.separation(list(map(Fraction, first)), list(map(Fraction, second)), False)
            self.assertEqual(time["result"], expected)
            # Both follow from the same times, so they never disagree.
            self.assertEqual(throughput["result"], expected)
            back = results(compared([timing(second)], [timing(first)]))["time-per-operation"]
            self.assertEqual(back, opposite.get(expected, expected))
            seen.add(expected)
            for side, times in (("baseline", first), ("candidate", second)):
                values = [Fraction(item, OPERATIONS) for item in times]
                self.assertEqual(time[side]["median"], decimal_text(statistics.median(values)))
                self.assertEqual(time[side]["minimum"], decimal_text(min(values), -1))
                self.assertEqual(time[side]["maximum"], decimal_text(max(values), 1))
        self.assertEqual(seen, {"improvement", "regression", "inconclusive", "equal"})

    def test_the_order_of_samples_has_no_effect(self) -> None:
        first = metric(compared([timing(STEADY)], [timing(STEADY[::-1])]), "throughput")
        self.assertEqual(first["baseline"], first["candidate"])

    def test_ranges_that_touch_are_inconclusive(self) -> None:
        low, high = [1000, 1001, 1002, 1003, 1004, 1005], [1005, 1006, 1007, 1008, 1009, 1010]
        self.assertEqual(codes(metric(compared([timing(low)], [timing(high)]), "throughput")), ["overlap"])
        apart = compared([timing(low)], [timing([time + 1 for time in high])])
        self.assertEqual(results(apart)["throughput"], "regression")

    def test_one_outlier_among_many_samples_hides_no_difference(self) -> None:
        slow, fast = [2000 + index for index in range(20)], [1000 + index for index in range(19)] + [90_000]
        self.assertEqual(results(compared([timing(slow)], [timing(fast)]))["time-per-operation"], "improvement")

    def test_too_few_samples_never_have_a_winner(self) -> None:
        few, enough = timing([1000] * 5), timing([9000] * 6)
        for pair, sides in (
            ((few, enough), ["baseline"]),
            ((enough, few), ["candidate"]),
            ((few, few), ["baseline", "candidate"]),
        ):
            item = metric(compared([pair[0]], [pair[1]]), "time-per-operation")
            self.assertEqual((item["result"], set(codes(item))), ("inconclusive", {"too-few-samples"}))
            self.assertEqual(
                [reason["location"] for reason in item["reasons"]], [f"/{side}/measurements/0" for side in sides]
            )
            self.assertEqual((item["difference"]["low"], item["difference"]["high"]), (None, None))
            self.assertIsNotNone(item["difference"]["absolute"])


class ComparisonTest(unittest.TestCase):
    maxDiff = None

    def test_every_result_of_one_comparison(self) -> None:
        document = compared(*golden())
        self.assertEqual(
            results(document),
            {
                "time-per-operation": "improvement",
                "throughput": "improvement",
                "allocations-per-operation": "regression",
                "allocated-bytes-per-operation": "inconclusive",
                "peak-live-bytes": "unavailable",
                "peak-process-bytes": "incompatible",
            },
        )
        self.assertEqual([item["quantity"] for item in document["metrics"]], list(Quantity))
        for item in document["metrics"]:
            quantity = Quantity(item["quantity"])
            self.assertEqual((item["unit"], item["source"]), (UNITS[quantity], METRICS[quantity]))
        expected = {"absolute": "1", "low": "1", "high": "1", "relative_percent": "50"}
        self.assertEqual(metric(document, "allocations-per-operation")["difference"], expected)

    def test_differences(self) -> None:
        # 2,000 to 2,005 ns/op and 1,000 to 1,005 ns/op, with 3,072 bytes in each operation.
        slow, fast = ([(base + step) * OPERATIONS for step in range(6)] for base in (2000, 1000))
        document = compared([timing(slow)], [timing(fast)])
        time, throughput = metric(document, "time-per-operation"), metric(document, "throughput")
        self.assertEqual(time["baseline"]["median"], "2002.5")
        self.assertEqual(time["baseline"]["central_range"], {"rank": 1, "low": "2000", "high": "2005"})
        expected = {"absolute": "-1000", "low": "-1005", "high": "-995", "relative_percent": "-49.9376"}
        self.assertEqual(time["difference"], expected)
        self.assertEqual((time["better"], throughput["better"]), ("lower", "higher"))
        self.assertEqual(Fraction(throughput["baseline"]["maximum"]), Fraction(1536))
        self.assertTrue(throughput["difference"]["relative_percent"].startswith("99."))

    def test_zero_is_a_value_and_has_no_percentage(self) -> None:
        none, some = allocation([(0, 0, 0)] * 6), allocation([(OPERATIONS, 64 * OPERATIONS, 64)] * 6)
        for quantity, amount in (
            ("allocations-per-operation", "1"),
            ("allocated-bytes-per-operation", "64"),
            ("peak-live-bytes", "64"),
        ):
            worse, better = (metric(compared(*pair), quantity) for pair in (([none], [some]), ([some], [none])))
            self.assertEqual(worse["result"], "regression")
            self.assertEqual(
                worse["difference"], {"absolute": amount, "low": amount, "high": amount, "relative_percent": None}
            )
            self.assertEqual((better["result"], better["difference"]["relative_percent"]), ("improvement", "-100"))
            same = metric(compared([none], [none]), quantity)
            self.assertEqual((same["result"], same["difference"]["relative_percent"]), ("equal", None))
        text = performance_view(compared([none], [some]))
        self.assertIn("`null (the median of the baseline is 0)`", text)

    def test_missing_measurements_are_not_zero(self) -> None:
        document = compared([allocation([(0, 0, 0)] * 6)], [timing(STEADY)])
        self.assertEqual(set(results(document).values()), {"unavailable"})
        time, count, peak = (
            metric(document, name) for name in ("throughput", "allocations-per-operation", "peak-process-bytes")
        )
        self.assertIsNone(time["baseline"])
        self.assertIsNotNone(time["candidate"]["median"])
        self.assertEqual([reason["location"] for reason in time["reasons"]], ["/baseline/measurements"])
        self.assertEqual([reason["location"] for reason in count["reasons"]], ["/candidate/measurements"])
        self.assertEqual(codes(peak), ["no-measurement"] * 2)
        self.assertEqual([item["difference"] for item in (time, count, peak)], [None] * 3)

    def test_incomplete_counters_are_shown_and_not_compared(self) -> None:
        full = [(5, 500, 50)] * 7
        document = compared([allocation(full)], [allocation([*full[:-1], (5, NOT_RECORDED, 50)])])
        item = metric(document, "allocated-bytes-per-operation")
        self.assertEqual((item["result"], codes(item)), ("unavailable", ["counter-unavailable"]))
        self.assertEqual((item["candidate"]["samples"], item["candidate"]["available"]), (7, 6))
        self.assertEqual(item["candidate"]["missing"], {"not-recorded": 1})
        self.assertEqual((item["candidate"]["median"], item["difference"]), ("0.001", None))
        self.assertEqual(results(document)["allocations-per-operation"], "equal")
        gone = metric(
            compared([allocation(full)], [allocation([(5, UNSUPPORTED, 50)] * 7)]), "allocated-bytes-per-operation"
        )
        self.assertEqual((gone["candidate"]["median"], gone["candidate"]["available"]), (None, 0))

    def test_a_workload_without_bytes_has_no_throughput(self) -> None:
        document = timing(STEADY)
        definition = document["workload"]["definition"]
        definition |= {"bytes": 0, "inputs": [item | {"bytes": 0} for item in definition["inputs"]]}
        document["workload"]["digest"] = companion_rules.workload_digest(document["workload"])
        found = compared([document], [document])
        item = metric(found, "throughput")
        self.assertEqual((item["result"], codes(item)), ("unavailable", ["no-bytes"]))
        self.assertEqual(item["baseline"]["missing"], {"no-bytes": 6})
        self.assertEqual(results(found)["time-per-operation"], "inconclusive")

    def test_different_work_is_never_rescaled(self) -> None:
        small = valid(ARTIFACT, "timing-small.json")
        for quantity in ("time-per-operation", "throughput"):
            item = metric(compared([timing(STEADY)], [small]), quantity)
            self.assertEqual((item["result"], codes(item), item["difference"]), ("incompatible", ["workload"], None))

    def test_identity_and_evidence_are_kept(self) -> None:
        sides = golden()
        document = compared(*sides)
        for name, documents in zip(("baseline", "candidate"), sides, strict=True):
            side = document[name]
            self.assertEqual(side["implementation"], documents[0]["implementation"])
            self.assertEqual(side["workload"]["digest"], documents[0]["workload"]["digest"])
            for found, source in zip(side["measurements"], documents, strict=True):
                self.assertEqual(found["sha256"], hashlib.sha256(encode(source)).hexdigest())
                self.assertEqual(found["samples"], len(source["samples"]))
                for member in ("evidence", "kind", "source", "build", "platform", "environment", "method"):
                    self.assertEqual(found[member], source[member])
            for item in document["metrics"]:
                place = side["measurements"][item[name]["measurement"]]
                self.assertIn(item["source"], companion_rules.METRICS[place["kind"]])

    def test_exclusions_are_kept(self) -> None:
        source = valid(ARTIFACT, "timing-reject.json")
        excluded = source["source"]["selection"]["excluded"]
        self.assertTrue(excluded)
        document = compared([source], [source])
        self.assertEqual(document["baseline"]["measurements"][0]["source"]["selection"]["excluded"], excluded)
        self.assertIn(json.dumps(excluded[0]["reason"]), performance_view(document))

    def test_sides_that_do_not_belong_together(self) -> None:
        time, other = timing(STEADY), allocation([(1, 1, 1)] * 6)
        cases = (
            ([time, time], "two timing measurements"),
            ([time, other | {"implementation": {"name": "other", "version": "1"}}], "different implementations"),
            ([valid(ARTIFACT, "timing-small.json"), other], "different workloads"),
        )
        for side, message in cases:
            for pair in ((side, [time]), ([time], side)):
                with self.subTest(message), self.assertRaisesRegex(ContradictorySide, message):
                    compared(*pair)
        invalid = PerformanceInput("x", read_measurement(b"{}"))
        for first, second in (([], inputs("c", [time])), (inputs("b", [time]), []), ([invalid], inputs("c", [time]))):
            with self.assertRaises(ValueError):
                compare_performance(first, second)


class ArtifactTest(unittest.TestCase):
    schema = json.loads(
        (files("opentlv_probe") / "comparison" / "schemas" / "performance-comparison-1.schema.json").read_bytes()
    )

    def test_the_published_schema(self) -> None:
        Draft202012Validator.check_schema(self.schema)
        self.assertEqual(self.schema["$id"], PERFORMANCE_COMPARISON_SCHEMA)
        definitions = self.schema["$defs"]
        self.assertEqual(
            definitions["metric"]["properties"]["result"]["enum"], [item.value for item in PerformanceResult]
        )
        # Definitions that the measurement shares are equal.
        shared = load(f"schemas/{ARTIFACT}-1.schema.json")["$defs"]
        for name in (
            "timing_method",
            "allocation_method",
            "process_memory_method",
            "environment",
            "selection",
            "region",
        ):
            self.assertEqual(definitions[name], shared[name])

    def test_contradictory_artifacts_are_never_written(self) -> None:
        document = compared(*golden())
        few = compared([timing([1000] * 5)], [timing([9000] * 6)])
        for base, patch in (
            (few, change("/metrics/0/result", "regression")),
            (few, change("/metrics/0/reasons", [])),
            (few, change("/metrics/2/result", "equal")),
            (document, change("/metrics/0/difference", None)),
            (document, change("/metrics/0/difference/absolute", "1e3")),
            (document, change("/metrics/0/baseline", None)),
            (document, change("/metrics/0/baseline/central_range", None)),
            (document, change("/metrics/0/baseline/missing", {"not-recorded": 1})),
            (document, change("/metrics/4/candidate/median", "0")),
            (document, change("/metrics/4/result", "improvement")),
            (document, change("/metrics/1/better", "lower")),
            (document, change("/metrics", document["metrics"][:5])),
            (document, change("/baseline/measurements", [])),
            (document, change("/baseline/measurements/0/kind", "allocation")),
        ):
            with self.subTest(patch["path"], value=patch["value"]), self.assertRaises(ValueError):
                performance_comparison_text(patched(base, [patch]))


class ViewTest(unittest.TestCase):
    def test_every_value_of_the_artifact_is_shown(self) -> None:
        reject = valid(ARTIFACT, "timing-reject.json")
        for document in (
            compared(*golden()),
            compared([timing([5] * 5)], [allocation([(0, 0, 0)])]),
            compared([reject], [reject]),
        ):
            text = performance_view(document)
            for value in leaves(document):
                shown = json.dumps(value, ensure_ascii=False).replace("`", "\\u0060").replace("|", "\\u007c")
                forms = (f"`{shown}`", f"`{value}`", f"- {value}:", f": {value}`")
                self.assertTrue(value in (None, {}) or any(form in text for form in forms), value)

    def test_tables_agree_with_the_artifact(self) -> None:
        document = compared(*golden())
        text = performance_view(document)
        for item in document["metrics"]:
            row = f"| `{item['quantity']}` | `{item['unit']}` | `{item['better']}` | `{item['result']}` |"
            (line,) = (line for line in text.splitlines() if line.startswith(row))
            self.assertEqual(item["difference"] is None, line.count("`not compared`") == 4)
            for side in ("baseline", "candidate"):
                start = f"| `{item['quantity']}` | `{item['unit']}` | `{side}` | "
                (line,) = (line for line in text.splitlines() if line.startswith(start))
                median = item[side]["median"]
                self.assertTrue(line.startswith(f"{start}`{'no value' if median is None else median}`"))
                self.assertIn(document[side]["measurements"][item[side]["measurement"]]["sha256"], line)

    def test_synthetic_evidence_is_prominent(self) -> None:
        native = change("/evidence", "native")
        for patch, expected in (((), True), ((native,), False)):
            text = performance_view(compared([timing(STEADY, *patch)], [timing(STEADY, *patch)]))
            self.assertEqual("**Synthetic evidence:**" in text.split("## ")[0], expected)

    def test_untrusted_text_never_becomes_markup(self) -> None:
        hostile = "`|<b>[x](y)**\u202e"
        side = [timing(STEADY, change("/implementation/name", hostile), change("/environment/cpu", hostile))]
        text = performance_view(compared(side, [timing(STEADY)]))
        self.assertIn("\\u0060\\u007c<b>", text)
        for line in text.splitlines():
            self.assertEqual(line.count("`") % 2, 0, line)
            self.assertNotIn("<b>", "".join(line.split("`")[::2]))
        self.assertNotIn("\u202e", text)


class CommandTest(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-performance-compare-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        # Relative paths, so that the output does not depend on the directory.
        working = contextlib.chdir(self.directory)
        working.__enter__()
        self.addCleanup(working.__exit__, None, None, None)
        self.arguments: list[str] = []
        for side, documents in zip(("baseline", "candidate"), golden(), strict=True):
            self.arguments.append(f"--{side}")
            for document in documents:
                name = f"{side}-{document['kind']}.json"
                Path(name).write_bytes(encode(document))
                self.arguments.append(name)

    def test_expected_output(self) -> None:
        code, out, err = run("performance", *self.arguments, "--json", "out.json", "--markdown", "out.md")
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(
            err.splitlines(),
            [
                "note: synthetic evidence has invented values",
                "time-per-operation: improvement",
                "throughput: improvement",
                "allocations-per-operation: regression",
                "allocated-bytes-per-operation: inconclusive: overlap",
                "peak-live-bytes: unavailable: counter-unavailable",
                "peak-process-bytes: incompatible: method",
            ],
        )
        version = json.dumps(package_version("opentlv-probe"))
        for name in ("json", "md"):
            expected = (DATA / f"performance-comparison.{name}").read_bytes().decode("utf-8")
            self.assertEqual(Path(f"out.{name}").read_bytes().decode("utf-8"), expected.replace('"VERSION"', version))

    def test_offline_processes_give_the_same_bytes(self) -> None:
        for option in ("--json", "--markdown"):
            expected = run("performance", *self.arguments, option, "-")[1].encode("utf-8")
            for _ in range(2):
                command = [sys.executable, "-c", OFFLINE, "performance", *self.arguments, option, "-"]
                result = subprocess.run(command, capture_output=True, timeout=60, check=False)
                self.assertEqual((result.returncode, result.stdout), (0, expected), result.stderr)

    def test_the_exit_code_never_depends_on_the_result(self) -> None:
        one, two = "baseline-timing.json", "candidate-timing.json"
        for pair in ((one, two), (two, one), (one, one), (one, "candidate-allocation.json")):
            code, _, _ = run("performance", "--baseline", pair[0], "--candidate", pair[1], "--json", "-")
            self.assertEqual(code, 0)

    def test_invalid_measurements(self) -> None:
        Path("bad.json").write_bytes(b"{}")
        code, out, err = run("performance", *self.arguments, "bad.json", "--json", "out.json")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("bad.json: measurement.unsupported: (document)", err)
        code, _, err = run("performance", *self.arguments, "candidate-timing.json", "--json", "out.json")
        self.assertEqual((code, "the candidate has two timing measurements" in err), (1, True))
        self.assertFalse(Path("out.json").exists())

    def test_misuse(self) -> None:
        before = {path.name: path.read_bytes() for path in self.directory.iterdir()}
        output = ("--json", "out.json")
        for arguments in (
            (),
            output,
            self.arguments,
            (*self.arguments[:4], *output),
            (*self.arguments[4:], *output),
            (*self.arguments, "missing.json", *output),
            (*self.arguments, "--json", "baseline-timing.json"),
            (*self.arguments, "--markdown", "candidate-allocation.json"),
            (*self.arguments, *output, "--markdown", "out.json"),
            (*self.arguments, "--json", "-", "--markdown", "-"),
        ):
            with self.subTest(arguments):
                code, out, err = run("performance", *arguments)
                self.assertEqual((code, out), (2, ""), err)
        self.assertEqual({path.name: path.read_bytes() for path in self.directory.iterdir()}, before)


if __name__ == "__main__":
    unittest.main()

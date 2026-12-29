# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline reading and normalizing of time and memory measurements.

The documents are the published examples and changed copies of them, with
invented values. No test measures anything.
"""

from __future__ import annotations

import copy
import hashlib
import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from typing import Any
from unittest import mock

import companion_rules
from test_callgrind import change, found
from test_companion import EXAMPLES, load, patched, valid
from test_inspect import OFFLINE
from test_reader import encode

from opentlv_probe import workload
from opentlv_probe.callgrind import read_profile
from opentlv_probe.performance import (
    UNITS,
    Missing,
    NormalizedMeasurement,
    Quantity,
    Value,
    normalize,
    read_measurement,
)
from opentlv_probe.workload import SavedDocument

ARTIFACT = "performance-measurement"
NAMES = (
    "allocation",
    "allocation-partial",
    "allocation-zero",
    "process-memory",
    "timing",
    "timing-reject",
    "timing-small",
)
LARGEST = 2**53 - 1


def counted(value: int) -> dict[str, Any]:
    return {"status": "counted", "value": value}


def example(name: str, *patch: dict[str, Any]) -> SavedDocument:
    """A valid measurement: a published example with changes."""
    measurement = read_measurement(encode(patched(valid(ARTIFACT, f"{name}.json"), list(patch))))
    assert measurement.document is not None, measurement.diagnostic
    return measurement


def with_definition(name: str, **members: Any) -> SavedDocument:
    """An example whose workload has other members and the digest that belongs to them."""
    document = valid(ARTIFACT, f"{name}.json")
    document["workload"]["definition"] |= members
    document["workload"]["digest"] = companion_rules.workload_digest(document["workload"])
    measurement = read_measurement(encode(document))
    assert measurement.document is not None, measurement.diagnostic
    return measurement


def column(normalized: NormalizedMeasurement, quantity: Quantity) -> list[Fraction | Missing | None]:
    """The value of each sample, or why there is none."""
    return [
        item.missing if item.value is None else item.value
        for item in (sample.values[quantity] for sample in normalized.samples)
    ]


class ReaderTest(unittest.TestCase):
    def refused(self, data: bytes, code: str, location: str | None) -> None:
        result = read_measurement(data)
        self.assertEqual(found(result), (code, location), result.diagnostic)
        self.assertIsNone(result.document)

    def test_valid_examples(self) -> None:
        self.assertEqual(
            sorted(entry.name for entry in (EXAMPLES / f"{ARTIFACT}-1" / "valid").iterdir()),
            sorted(f"{name}.json" for name in NAMES),
        )
        for name in NAMES:
            with self.subTest(name):
                data = (EXAMPLES / f"{ARTIFACT}-1" / "valid" / f"{name}.json").read_bytes()
                result = read_measurement(data)
                self.assertIsNone(result.diagnostic)
                self.assertEqual(result.document, json.loads(data))
                self.assertEqual((result.size, result.sha256), (len(data), hashlib.sha256(data).hexdigest()))

    def test_refused_examples(self) -> None:
        for case in load(f"examples/{ARTIFACT}-1/invalid.json"):
            with self.subTest(case["name"]):
                data = encode(patched(valid(ARTIFACT, case["base"]), case["patch"]))
                self.refused(data, case["code"], case["pointer"] or "(document)")

    def test_every_combination_of_counters_agrees_with_the_transcription(self) -> None:
        # The counters of the second sample in every combination, compared with `companion_rules`.
        states = [{"status": "unsupported"}, {"status": "not-recorded"}, *map(counted, (0, 1, 2, LARGEST))]
        seen = set()
        for first in ("allocation", "allocation-partial"):
            base = valid(ARTIFACT, f"{first}.json")
            for values in itertools.product(states, repeat=3):
                with self.subTest(first, values=values):
                    document = copy.deepcopy(base)
                    document["samples"][1] |= dict(zip(companion_rules.ALLOCATION_METRICS, values, strict=True))
                    violation = next(companion_rules.measurement_violations(document), None)
                    self.assertEqual(found(read_measurement(encode(document))), violation)
                    seen.add(violation and violation[0])
        self.assertEqual(seen, {None, "measurement.counter", "measurement.count"})

    def test_text_that_is_no_strict_json(self) -> None:
        plain = json.dumps(valid(ARTIFACT, "timing-small.json"))
        sample = '"elapsed_ns": 2000000'
        self.assertEqual(plain.count(sample), 1)
        for text in ("NaN", "Infinity", "-Infinity", "1.5", "2e6", "-0", str(LARGEST + 1), "9" * 5000):
            with self.subTest(text[:20]):
                self.refused(plain.replace(sample, f'"elapsed_ns": {text}').encode(), "json.number", None)
        self.refused(plain.replace(sample, f"{sample}, {sample}").encode(), "json.duplicate-member", None)
        self.refused(b"", "json.syntax", "line 1 column 1")
        self.refused(plain.encode("utf-16"), "json.encoding", None)
        self.assertIn("a measurement is UTF-8", str(read_measurement(plain.encode("utf-16")).diagnostic))

    def test_invalid_times_and_denominators(self) -> None:
        base = valid(ARTIFACT, "timing-small.json")
        for path in (
            "/samples/0/elapsed_ns",
            "/method/clock/resolution_ns",
            "/workload/definition/operations",
            "/workload/definition/repetitions",
        ):
            for value in (0, -1, None, True, "1"):
                with self.subTest(path, value=value):
                    self.refused(encode(patched(base, [change(path, value)])), "measurement.invalid", path)

    def test_documents_that_are_something_else(self) -> None:
        for document, location in (
            ([], "(document)"),
            ({}, "(document)"),
            ({"schema": None}, "/schema"),
            (valid("callgrind-profile", "all-events.json"), "/schema"),
        ):
            self.refused(encode(document), "measurement.unsupported", location)

    def test_every_member_is_required(self) -> None:
        for name in ("timing", "allocation", "process-memory"):
            base = valid(ARTIFACT, f"{name}.json")
            for member in base.keys() - {"schema"}:
                with self.subTest(name, missing=member):
                    document = patched(base, [{"op": "remove", "path": f"/{member}"}])
                    self.refused(encode(document), "measurement.invalid", "(document)")

    def test_the_first_broken_rule_is_named(self) -> None:
        base = valid(ARTIFACT, "process-memory.json")
        steps = [
            ("measurement.counter", "/samples/1/peak_process_bytes", {"status": "unsupported"}),
            ("measurement.sample", "/samples/1/id", "sample-1"),
            ("measurement.method", "/method/process", "shared"),
            ("measurement.selection", "/source/selection", {"snapshot_sha256": "0" * 64, "excluded": []}),
            ("workload.digest", "/workload/digest", "sha256:" + "0" * 64),
        ]
        for code, path, value in steps:
            base = patched(base, [change(path, value)])
            self.refused(encode(base), code, path)

    def test_untrusted_text_is_escaped_and_shortened(self) -> None:
        base = valid(ARTIFACT, "timing.json")
        hostile = "\x1b[2J\u202e\r\n" + "x" * 5000
        for document in (
            base | {"schema": hostile},
            base | {hostile: 1},
            base | {"kind": hostile},
            patched(base, [change("/samples/0/id", hostile)]),
        ):
            text = str(read_measurement(encode(document)).diagnostic)
            self.assertTrue(text.isprintable(), ascii(text))
            self.assertLess(len(text), 400)

    def test_limits(self) -> None:
        data = encode(valid(ARTIFACT, "timing.json"))
        with mock.patch.object(workload, "DOCUMENT_LIMIT", len(data)):
            self.assertIsNone(read_measurement(data).diagnostic)
            self.refused(data + b"\n", "measurement.size", "(document)")
        many = [{"id": str(index), "elapsed_ns": 1} for index in range(10_001)]
        self.assertEqual(len(normalize(example("timing", change("/samples", many[:-1]))).samples), 10_000)
        document = patched(valid(ARTIFACT, "timing.json"), [change("/samples", many)])
        self.refused(encode(document), "measurement.invalid", "/samples")


class NormalizeTest(unittest.TestCase):
    # The expected values are written out, not calculated.

    def test_time_and_throughput(self) -> None:
        # 1,000 operations on 64,000 bytes in 2 ms.
        normalized = normalize(example("timing-small"))
        self.assertEqual((normalized.operations, normalized.bytes), (1_000, 64_000))
        (sample,) = normalized.samples
        source = "/samples/0/elapsed_ns"
        self.assertEqual(sample.id, "sample-1")
        self.assertEqual(
            sample.values,
            {
                Quantity.TIME: Value(source, 2_000_000, Fraction(2_000)),
                Quantity.THROUGHPUT: Value(source, 2_000_000, Fraction(32)),
            },
        )
        self.assertEqual((UNITS[Quantity.TIME], UNITS[Quantity.THROUGHPUT]), ("ns/op", "MB/s"))

    def test_values_are_exact(self) -> None:
        normalized = normalize(example("timing-small", change("/samples/0/elapsed_ns", 3_000_001)))
        self.assertEqual(column(normalized, Quantity.TIME), [Fraction(3_000_001, 1_000)])
        self.assertEqual(column(normalized, Quantity.THROUGHPUT), [Fraction(64_000_000, 3_000_001)])
        longest = normalize(example("timing-small", change("/samples/0/elapsed_ns", LARGEST)))
        self.assertEqual(column(longest, Quantity.TIME), [Fraction(9_007_199_254_740_991, 1_000)])

    def test_each_sample_is_kept_in_order(self) -> None:
        # 500,000 operations on 1,536,000,000 bytes.
        normalized = normalize(example("timing"))
        self.assertEqual([sample.id for sample in normalized.samples], [f"sample-{i}" for i in range(1, 6)])
        self.assertEqual(column(normalized, Quantity.TIME), [2_000, 2_008, 1_996, 2_002, 2_020])
        self.assertEqual(column(normalized, Quantity.THROUGHPUT)[0], 1_536)

    def test_a_workload_without_bytes_has_no_throughput(self) -> None:
        document = valid(ARTIFACT, "timing-small.json")
        inputs = [item | {"bytes": 0} for item in document["workload"]["definition"]["inputs"]]
        normalized = normalize(with_definition("timing-small", inputs=inputs, bytes=0))
        self.assertEqual(column(normalized, Quantity.TIME), [2_000])
        throughput = normalized.samples[0].values[Quantity.THROUGHPUT]
        self.assertEqual(throughput, Value("/samples/0/elapsed_ns", 2_000_000, missing=Missing.NO_BYTES))

    def test_cumulative_allocations_and_the_peak(self) -> None:
        # 1,000,000 allocations of 64,000,000 bytes in 500,000 operations, with at most 192 bytes at one time.
        normalized = normalize(example("allocation"))
        self.assertEqual(
            normalized.samples[1].values,
            {
                Quantity.ALLOCATIONS: Value("/samples/1/allocations", 1_000_000, Fraction(2)),
                Quantity.ALLOCATED_BYTES: Value("/samples/1/allocated_bytes", 64_000_000, Fraction(128)),
                Quantity.PEAK_LIVE_BYTES: Value("/samples/1/peak_live_bytes", 192, Fraction(192)),
            },
        )
        units = [UNITS[quantity] for quantity in normalized.samples[1].values]
        self.assertEqual(units, ["allocations/op", "bytes/op", "bytes"])

    def test_peaks_do_not_depend_on_the_operations(self) -> None:
        for name, quantity, peak in (
            ("allocation", Quantity.PEAK_LIVE_BYTES, 192),
            ("process-memory", Quantity.PEAK_PROCESS_BYTES, 3_145_728),
        ):
            twice = {"repetitions": 500_000, "operations": 1_000_000, "bytes": 3_072_000_000}
            for measurement in (example(name), with_definition(name, **twice)):
                self.assertEqual(column(normalize(measurement), quantity)[0], peak)
        halved = normalize(with_definition("allocation", **twice))
        self.assertEqual(column(halved, Quantity.ALLOCATED_BYTES)[0], 64)

    def test_the_scope_of_each_peak_is_kept(self) -> None:
        scope = {"window": "measured-region", "processes": "tree"}
        process = example("process-memory", *(change(f"/method/{name}", value) for name, value in scope.items()))
        method = (normalize(process).measurement.document or {})["method"]
        self.assertEqual((method["window"], method["processes"]), ("measured-region", "tree"))
        self.assertEqual(set(normalize(process).samples[0].values), {Quantity.PEAK_PROCESS_BYTES})

    def test_zero_is_not_missing(self) -> None:
        zero = normalize(example("allocation-zero"))
        for quantity in (Quantity.ALLOCATIONS, Quantity.ALLOCATED_BYTES, Quantity.PEAK_LIVE_BYTES):
            self.assertEqual(column(zero, quantity), [0, 0, 0])
            self.assertEqual({sample.values[quantity].raw for sample in zero.samples}, {0})
        partial = normalize(example("allocation-partial"))
        self.assertEqual(column(partial, Quantity.ALLOCATIONS), [Missing.UNSUPPORTED] * 2)
        self.assertEqual(column(partial, Quantity.ALLOCATED_BYTES), [128, Missing.NOT_RECORDED])
        self.assertEqual(column(partial, Quantity.PEAK_LIVE_BYTES), [Missing.UNSUPPORTED] * 2)
        self.assertIsNone(partial.samples[0].values[Quantity.ALLOCATIONS].raw)
        process = example("process-memory", change("/samples/1/peak_process_bytes", {"status": "not-recorded"}))
        self.assertEqual(
            column(normalize(process), Quantity.PEAK_PROCESS_BYTES), [3_145_728, Missing.NOT_RECORDED, 3_145_728]
        )

    def test_each_quantity_comes_from_one_kind(self) -> None:
        quantities = [
            quantity for name in ("timing", "allocation", "process-memory")
            for quantity in normalize(example(name)).samples[0].values
        ]
        self.assertEqual(quantities, list(Quantity))
        self.assertEqual(list(UNITS), list(Quantity))

    def test_values_trace_to_unchanged_evidence(self) -> None:
        for name in NAMES:
            with self.subTest(name):
                data = (EXAMPLES / f"{ARTIFACT}-1" / "valid" / f"{name}.json").read_bytes()
                normalized = normalize(read_measurement(data))
                self.assertEqual(normalized.measurement.sha256, hashlib.sha256(data).hexdigest())
                document = json.loads(data)
                self.assertEqual(normalized.measurement.document, document)
                self.assertEqual([s.id for s in normalized.samples], [s["id"] for s in document["samples"]])
                for sample in normalized.samples:
                    for value in sample.values.values():
                        _, member, index, metric = value.source.split("/")
                        source = document[member][int(index)]
                        self.assertEqual(source["id"], sample.id)
                        raw = source[metric]
                        self.assertEqual(value.raw, raw if isinstance(raw, int) else raw.get("value"))
                        self.assertIsNot(value.value is None, value.missing is None)

    def test_only_a_valid_measurement_has_values(self) -> None:
        profile = read_profile(encode(valid("callgrind-profile", "all-events.json")))
        self.assertIsNotNone(profile.document)
        for document in (read_measurement(b"{}"), profile):
            with self.assertRaises(ValueError):
                normalize(document)

    def test_a_process_without_network_and_children_gives_the_same_result(self) -> None:
        code = OFFLINE.removesuffix("raise SystemExit(main())\n") + (
            "import json\n"
            "from opentlv_probe.performance import normalize, read_measurement\n"
            "texts = json.loads(sys.stdin.buffer.read())\n"
            "results = [normalize(read_measurement(text.encode('utf-8'))) for text in texts]\n"
            "sys.stdout.buffer.write(repr(results).encode('utf-8'))\n"
        )
        texts = [encode(valid(ARTIFACT, f"{name}.json")).decode("utf-8") for name in NAMES]
        result = subprocess.run(
            [sys.executable, "-c", code], input=encode(texts), capture_output=True, timeout=60, check=False
        )
        self.assertEqual(result.stderr, b"")
        expected = [normalize(read_measurement(text.encode("utf-8"))) for text in texts]
        self.assertEqual(result.stdout.decode("utf-8"), repr(expected))


class SpecificationTest(unittest.TestCase):
    def run_example(self, data: bytes) -> tuple[int, str, str]:
        text = (Path(__file__).parent.parent / "docs" / "performance-evidence.md").read_text(encoding="utf-8")
        code = text.split("<!-- example -->\n\n```python\n")[1].split("```")[0]
        with tempfile.TemporaryDirectory(prefix="probe-performance-") as directory:
            (Path(directory) / "measurement.json").write_bytes(data)
            result = subprocess.run(
                [sys.executable, "-c", code], cwd=directory, capture_output=True, text=True, timeout=60, check=False
            )
        return result.returncode, result.stdout, result.stderr

    def test_the_python_example(self) -> None:
        small = encode(valid(ARTIFACT, "timing-small.json"))
        partial = encode(valid(ARTIFACT, "allocation-partial.json"))
        cases = (
            (small, ["sample-1 time-per-operation 2000 ns/op", "sample-1 throughput 32 MB/s"]),
            (
                partial,
                [
                    "sample-1 allocations-per-operation unsupported",
                    "sample-1 allocated-bytes-per-operation 128 bytes/op",
                    "sample-1 peak-live-bytes unsupported",
                    "sample-2 allocations-per-operation unsupported",
                    "sample-2 allocated-bytes-per-operation not-recorded",
                    "sample-2 peak-live-bytes unsupported",
                ],
            ),
        )
        for data, lines in cases:
            prefix = hashlib.sha256(data).hexdigest()[:8]
            expected = "".join(f"{prefix} {line}\n" for line in lines)
            self.assertEqual(self.run_example(data), (0, expected, ""))
        code, output, error = self.run_example(b"{}")
        self.assertEqual((code, output), (1, ""))
        self.assertTrue(error.startswith("measurement.unsupported: (document): "), error)


if __name__ == "__main__":
    unittest.main()

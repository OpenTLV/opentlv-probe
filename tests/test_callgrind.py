# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline reading, checking, normalizing, and matching of Callgrind profiles.

The documents are the published examples and changed copies of them. The
Callgrind output is a short text in the form that Callgrind 3.26.0 writes,
with invented numbers. No test needs Valgrind.
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any
from unittest import mock

import companion_rules
from test_companion import EXAMPLES, load, patched, valid
from test_inspect import OFFLINE
from test_reader import encode

from opentlv_probe import callgrind, workload
from opentlv_probe.callgrind import (
    COUNT_UNIT,
    EVENTS,
    Counter,
    EventStatus,
    Incompatibility,
    check_output,
    compare_counts,
    incompatibilities,
    normalize,
    read_profile,
)
from opentlv_probe.workload import SavedDocument, read_workload

COUNTED, DISABLED, NOT_RECORDED = EventStatus.COUNTED, EventStatus.DISABLED, EventStatus.NOT_RECORDED

OUTPUT = """\
# callgrind format
version: 1
creator: callgrind-3.22.0
pid: 459
cmd:  ./driver totals: 7
part: 1


desc: I1 cache: 32768 B, 64 B, 8-way associative
desc: D1 cache: 32768 B, 64 B, 8-way associative
desc: LL cache: 8388608 B, 64 B, 16-way associative

desc: Timerange: Basic block 0 - 9433433
desc: Trigger: Client Request: decode

positions: line
events: Ir Dr Dw I1mr D1mr D1mw ILmr DLmr DLmw Bc Bcm Bi Bim
summary: 1000009 200000 100000 6 50 7 4 30 5 90000 11


ob=(1) /tmp/driver
fl=(1) driver.c
fn=(1) decode
12 1000000 200000 100000 5 50 7 3 30 5 90000 11

totals: 1000000 200000 100000 5 50 7 3 30 5 90000 11
"""
"""Output whose `summary:` differs from `totals:`, and whose last two counts are zeros that the format drops."""

TOTALS = (1_000_000, 200_000, 100_000, 5, 50, 7, 3, 30, 5, 90_000, 11, 0, 0)

IR_OUTPUT = """\
version: 1
creator: callgrind-3.22.0
desc: I1 cache:
desc: D1 cache:
desc: LL cache:
events: Ir
totals: 1000000
""".replace("cache:\n", "cache: \n")
"""Output without simulation. Callgrind leaves a space at the end of the lines of the caches."""


def change(path: str, value: Any) -> dict[str, Any]:
    return {"op": "replace", "path": path, "value": value}


def example(name: str, *patch: dict[str, Any]) -> SavedDocument:
    """A valid profile: a published example with changes."""
    profile = read_profile(encode(patched(valid("callgrind-profile", f"{name}.json"), list(patch))))
    assert profile.document is not None, profile.diagnostic
    return profile


def found(document: SavedDocument) -> tuple[str, str | None] | None:
    return None if document.diagnostic is None else (document.diagnostic.code, document.diagnostic.location)


class ReaderTest(unittest.TestCase):
    readers: dict[str, Callable[[bytes], SavedDocument]] = {
        "workload": read_workload,
        "callgrind-profile": read_profile,
    }

    def refused(self, data: bytes, code: str, location: str | None, read: Any = read_profile) -> None:
        result = read(data)
        self.assertEqual(found(result), (code, location), result.diagnostic)
        self.assertIsNone(result.document)

    def test_valid_examples(self) -> None:
        for artifact, read in self.readers.items():
            for entry in (EXAMPLES / f"{artifact}-1" / "valid").iterdir():
                with self.subTest(entry.name):
                    data = entry.read_bytes()
                    result = read(data)
                    self.assertIsNone(result.diagnostic)
                    self.assertEqual(result.document, json.loads(data))
                    self.assertEqual((result.size, result.sha256), (len(data), hashlib.sha256(data).hexdigest()))

    def test_refused_examples(self) -> None:
        for artifact, read in self.readers.items():
            for case in load(f"examples/{artifact}-1/invalid.json"):
                with self.subTest(artifact=artifact, name=case["name"]):
                    data = encode(patched(valid(artifact, case["base"]), case["patch"]))
                    self.refused(data, case["code"], case["pointer"] or "(document)", read)

    def test_every_rule_agrees_with_its_transcription(self) -> None:
        # Each event as each status, and each count beyond its bound, compared with `companion_rules`.
        seen = set()
        for name in ("all-events", "ir-only"):
            base = valid("callgrind-profile", f"{name}.json")
            for event in EVENTS[1:]:
                values = [{"status": status} for status in ("disabled", "not-recorded")]
                values += [{"status": "counted", "count": count} for count in (0, 2**53 - 1)]
                for value in values:
                    with self.subTest(name, event=event, value=value):
                        document = patched(base, [change(f"/events/{event}", value)])
                        violations = list(companion_rules.profile_violations(document))
                        result = read_profile(encode(document))
                        if violations:
                            # The order of the codes is specified, and that of the events of one code is not.
                            code = violations[0][0]
                            self.assertIn(found(result), [item for item in violations if item[0] == code])
                            seen.add(code)
                        else:
                            self.assertIsNone(result.diagnostic)
        self.assertEqual(seen, {"profile.event", "profile.count"})

    def test_text_that_is_no_strict_json(self) -> None:
        data = encode(valid("callgrind-profile", "ir-only.json"))
        text = data.decode("utf-8")
        plain = json.dumps(json.loads(text))
        self.assertIn('"Bi": {"status": "disabled"}', plain)
        cases = {
            "duplicate event": (
                plain.replace('"Bi": {', '"Bi": {"status": "disabled"}, "Bi": {'),
                "json.duplicate-member",
                None,
            ),
            "overflow": (plain.replace('"count": ', '"count": 9007199254740992'), "json.number", None),
            "thousands of digits": (plain.replace('"count": ', '"count": ' + "9" * 5000), "json.number", None),
            "fraction": (plain.replace('"count": ', '"count": 0.5'), "json.number", None),
            "exponent": (plain.replace('"count": ', '"count": 1e'), "json.number", None),
            "not a number": (plain.replace("false", "NaN"), "json.number", None),
            "truncated": (plain[:-1], "json.syntax", f"line 1 column {len(plain)}"),
            "empty": ("", "json.syntax", "line 1 column 1"),
            "nested": ("[" * 200_000, "json.syntax", None),
        }
        for name, (changed, code, location) in cases.items():
            with self.subTest(name):
                self.assertNotEqual(changed, plain)
                self.refused(changed.encode("utf-8"), code, location)
        self.refused(b"\xef\xbb\xbf" + data, "json.encoding", None)
        self.refused(text.encode("utf-16"), "json.encoding", None)
        self.assertIn("a profile is UTF-8", str(read_profile(text.encode("utf-16")).diagnostic))

    def test_documents_that_are_something_else(self) -> None:
        for read, prefix in ((read_profile, "profile"), (read_workload, "workload")):
            for document, location in (
                ([], "(document)"),
                ({}, "(document)"),
                ({"schema": None}, "/schema"),
                ({"schema": ["urn"]}, "/schema"),
                (valid("energy-calibration", "minimal.json"), "/schema"),
            ):
                with self.subTest(prefix, location=location):
                    self.refused(encode(document), f"{prefix}.unsupported", location, read)
        self.refused(encode(valid("workload", "synthetic.json")), "profile.unsupported", "/schema")

    def test_missing_members_and_invalid_values(self) -> None:
        base = valid("callgrind-profile", "all-events.json")
        for name in base:
            if name != "schema":
                with self.subTest(missing=name):
                    self.refused(
                        encode(patched(base, [{"op": "remove", "path": f"/{name}"}])), "profile.invalid", "(document)"
                    )
        changes = {
            "/events/Ir/count": "10000000000",
            "/events/Ir/status": "disabled",
            "/source/raw_sha256": "0" * 63,
            "/valgrind/branch_simulation": 1,
            "/workload/definition/operations": 0,
            "/workload/definition/region/loop": None,
            "/workload/schema": "urn:opentlv:probe:schema:workload:2",
        }
        for path, value in changes.items():
            with self.subTest(path):
                self.refused(encode(patched(base, [change(path, value)])), "profile.invalid", path)

    def test_a_line_feed_at_the_end_of_a_value_is_refused(self) -> None:
        base = valid("callgrind-profile", "all-events.json")
        paths = (
            "/platform/system",
            "/valgrind/version",
            "/source/run",
            "/source/raw_sha256",
            "/implementation/name",
            "/workload/digest",
            "/workload/definition/operation/semantics",
        )
        for path in paths:
            with self.subTest(path):
                value = base
                for part in path.split("/")[1:]:
                    value = value[part]
                self.refused(encode(patched(base, [change(path, f"{value}\n")])), "profile.invalid", path)

    def test_inconsistent_workload_in_a_profile(self) -> None:
        base = valid("callgrind-profile", "all-events.json")
        for member in ("operations", "bytes"):
            path = f"/workload/definition/{member}"
            self.refused(encode(patched(base, [change(path, 1)])), "workload.count", path)
        self.refused(
            encode(patched(base, [change("/workload/definition/region/loop", False)])),
            "workload.digest",
            "/workload/digest",
        )

    def test_untrusted_text_is_escaped_and_shortened(self) -> None:
        base = valid("callgrind-profile", "all-events.json")
        hostile = "\x1b[2J\u202e\r\n" + "x" * 5000
        documents = (
            base | {"schema": hostile},
            base | {hostile: 1},
            patched(base, [change("/platform/system", hostile)]),
            patched(base, [{"op": "add", "path": f"/events/{hostile}", "value": 1}]),
        )
        for document in documents:
            text = str(read_profile(encode(document)).diagnostic)
            self.assertTrue(text.isprintable(), ascii(text))
            self.assertLess(len(text), 400)

    def test_limits(self) -> None:
        data = encode(valid("callgrind-profile", "ir-only.json"))
        with mock.patch.object(workload, "DOCUMENT_LIMIT", len(data)):
            self.assertIsNone(read_profile(data).diagnostic)
            self.refused(data + b"\n", "profile.size", "(document)")
            self.refused(b" " * (len(data) + 1), "workload.size", "(document)", read_workload)
        # The items of an array that is too long are not checked one by one.
        many = patched(valid("workload", "synthetic.json"), [change("/definition/inputs", [1] * 1_000_000)])
        self.refused(encode(many), "workload.invalid", "/definition/inputs", read_workload)
        nested: Any = None
        for _ in range(900):
            nested = [nested]
        document = valid("workload", "synthetic.json")
        document["definition"]["inputs"][0]["configuration"] = {"nested": nested}
        # Some Python versions can read this depth. The workload then has the wrong digest.
        self.assertIn(found(read_workload(encode(document))), [("json.syntax", None), ("workload.digest", "/digest")])


class OutputTest(unittest.TestCase):
    maxDiff = None

    def profile(self, output: str, *patch: dict[str, Any], base: str = "all-events") -> SavedDocument:
        """A profile with the counts of `OUTPUT` that names the given output."""
        digest = hashlib.sha256(output.encode("utf-8")).hexdigest()
        changes = [change("/source/raw_sha256", digest)]
        if base == "all-events":
            counts = zip(EVENTS, TOTALS, strict=True)
            changes += [change(f"/events/{name}", {"status": "counted", "count": count}) for name, count in counts]
        else:
            changes.append(change("/events/Ir/count", TOTALS[0]))
        return example(base, *changes, *patch)

    def check(self, output: str, *patch: dict[str, Any], base: str = "all-events") -> tuple[str, str | None] | None:
        result = check_output(self.profile(output, *patch, base=base), io.BytesIO(output.encode("utf-8")))
        return None if result is None else (result.code, result.location)

    def test_agreeing_output(self) -> None:
        self.assertIsNone(self.check(OUTPUT))
        self.assertIsNone(self.check(IR_OUTPUT, base="ir-only"))
        # The format line, the version, and the descriptions of caches that are not simulated are optional.
        self.assertIsNone(self.check("creator: callgrind-3.22.0\nevents: Ir\ntotals: 1000000", base="ir-only"))

    def test_direct_mapped_cache(self) -> None:
        output = OUTPUT.replace("D1 cache: 32768 B, 64 B, 8-way associative", "D1 cache: 32768 B, 64 B, direct-mapped")
        path = "/valgrind/cache_simulation/d1/associativity"
        self.assertIsNone(self.check(output, change(path, 1)))
        self.assertEqual(self.check(output), ("output.settings", "/valgrind/cache_simulation/d1"))

    def test_another_file(self) -> None:
        profile = self.profile(OUTPUT)
        for data in (b"", OUTPUT.replace("pid: 459", "pid: 460").encode()):
            result = check_output(profile, io.BytesIO(data))
            assert result is not None
            self.assertEqual((result.code, result.location), ("output.sha256", "/source/raw_sha256"))
            self.assertIn(hashlib.sha256(data).hexdigest(), result.message)

    def test_unusable_format(self) -> None:
        def line(text: str, output: str = OUTPUT) -> str:
            return f"line {output.splitlines().index(text) + 1}"

        events, totals = (next(x for x in OUTPUT.splitlines() if x.startswith(k)) for k in ("events", "totals"))
        two_parts = OUTPUT + "part: 2\nevents: Ir\ntotals: 5\n"
        cases = {
            "no creator": (OUTPUT.replace("creator: callgrind-3.22.0\n", ""), None),
            "no events": (OUTPUT.replace(events, ""), None),
            "summary only": (OUTPUT.replace(totals, ""), None),
            "another tool": (OUTPUT.replace("callgrind-3", "cachegrind-3"), "line 3"),
            "another version": (OUTPUT.replace("version: 1", "version: 2"), "line 2"),
            "two parts": (two_parts, line("events: Ir", two_parts)),
            "duplicate event": (OUTPUT.replace("Bi Bim\n", "Bi Dr\n"), line(events)),
            "too many counts": (OUTPUT.replace(totals, totals + " 0 0 0"), line(totals)),
            "negative count": (OUTPUT.replace(totals, "totals: -5"), line(totals)),
            "count that is no integer": (OUTPUT.replace(totals, "totals: 1e6"), line(totals)),
            "count without an end": (OUTPUT.replace(totals, "totals: " + "9" * 5000), line(totals)),
            "digits of another script": (OUTPUT.replace(totals, "totals: \u0661"), line(totals)),
        }
        for name, (output, location) in cases.items():
            with self.subTest(name):
                self.assertNotEqual(output, OUTPUT)
                self.assertEqual(self.check(output), ("output.format", location))

    def test_a_long_line_is_refused(self) -> None:
        with mock.patch.object(callgrind, "LINE_LIMIT", 80):
            self.assertIsNone(self.check(OUTPUT))
            self.assertEqual(self.check(OUTPUT.replace("./driver", "x" * 200)), ("output.format", "line 5"))

    def test_settings_that_differ(self) -> None:
        self.assertEqual(self.check(OUTPUT.replace("-3.22.0", "-3.26.0")), ("output.version", "/valgrind/version"))
        for name, member in (("I1", "i1"), ("D1", "d1"), ("LL", "ll")):
            description = next(x for x in OUTPUT.splitlines() if x.startswith(f"desc: {name}"))
            valid_text = " 32768 B, 64 B, 8-way associative"
            for text in ("", " 1 B, 64 B, 8-way associative", " unknown", f"{valid_text}, sectored"):
                with self.subTest(name, text=text):
                    output = OUTPUT.replace(description, f"desc: {name} cache:{text}")
                    location = f"/valgrind/cache_simulation/{member}"
                    self.assertEqual(self.check(output), ("output.settings", location))
        simulated = IR_OUTPUT.replace("LL cache: ", "LL cache: 8388608 B, 64 B, 16-way associative")
        self.assertEqual(
            self.check(simulated, base="ir-only"), ("output.settings", "/valgrind/cache_simulation")
        )

    def test_events_that_differ(self) -> None:
        extended = OUTPUT.replace(" Bi Bim\n", " Bi Bim ILdmr\n")
        self.assertEqual(self.check(extended), ("output.event", "line 17"))
        for event, total in zip(EVENTS, TOTALS, strict=True):
            with self.subTest(event):
                # One less keeps every bound of the last events, and one more every bound of the others.
                count = total + 1 if event in ("Ir", "Dr", "Dw", "Bc", "Bi") else max(total - 1, 0)
                if event in ("I1mr", "D1mr", "D1mw"):
                    count = total + 1
                if count != total:
                    patch = change(f"/events/{event}/count", count)
                    self.assertEqual(self.check(OUTPUT, patch), ("output.count", f"/events/{event}"))

    def test_zero_and_unavailable_counts_are_different(self) -> None:
        without = OUTPUT.replace(" Bi Bim\n", " Bi\n")
        missing = change("/events/Bim", {"status": "not-recorded"})
        self.assertIsNone(self.check(without, missing))
        self.assertEqual(self.check(without), ("output.count", "/events/Bim"))
        self.assertEqual(self.check(OUTPUT, missing), ("output.count", "/events/Bim"))
        counted = IR_OUTPUT.replace("events: Ir", "events: Ir Bc")
        self.assertEqual(self.check(counted, base="ir-only"), ("output.count", "/events/Bc"))

    def test_summary_is_not_used(self) -> None:
        self.assertEqual(
            self.check(OUTPUT, change("/events/Ir/count", 1_000_009)), ("output.count", "/events/Ir")
        )

    def test_messages_escape_the_output(self) -> None:
        for old, new in (("3.22.0", "\x1b[2J\u202e"), ("Bi Bim", "Bi \x1b]0;x"), ("8-way", "\x07" * 5000)):
            output = OUTPUT.replace(old, new)
            result = check_output(self.profile(output), io.BytesIO(output.encode("utf-8")))
            self.assertTrue(str(result).isprintable(), ascii(str(result)))
            self.assertLess(len(str(result)), 400)

    def test_an_invalid_profile_has_no_output(self) -> None:
        for document in (read_profile(b"{}"), read_workload(encode(valid("workload", "synthetic.json")))):
            with self.assertRaises(ValueError):
                check_output(document, io.BytesIO())


class NormalizeTest(unittest.TestCase):
    def test_exact_counts_per_operation(self) -> None:
        # 500,000 operations. The expected values are written out, not calculated.
        normalized = normalize(example("all-events", change("/events/Dw/count", 1_000_001)))
        counters = normalized.counters
        self.assertEqual(normalized.operations, 500_000)
        self.assertEqual(counters["Ir"], Counter(COUNTED, 10_000_000_000, Fraction(20_000)))
        self.assertEqual(counters["Dr"], Counter(COUNTED, 2_500_000_000, Fraction(5_000)))
        self.assertEqual(counters["Dw"], Counter(COUNTED, 1_000_001, Fraction(1_000_001, 500_000)))

    def test_every_event_is_present_in_order(self) -> None:
        for name in ("all-events", "ir-only", "not-recorded"):
            self.assertEqual(tuple(normalize(example(name)).counters), EVENTS)

    def test_zero_is_not_unavailable(self) -> None:
        zero = normalize(example("all-events")).counters["Bi"]
        self.assertEqual(zero, Counter(COUNTED, 0, Fraction(0)))
        self.assertEqual(normalize(example("not-recorded")).counters["Bi"], Counter(NOT_RECORDED))
        disabled = normalize(example("ir-only")).counters
        self.assertEqual({disabled[event] for event in EVENTS[1:]}, {Counter(DISABLED)})
        for counter in (disabled["Bi"], Counter(NOT_RECORDED)):
            self.assertIsNone(counter.count)
            self.assertIsNone(counter.per_operation)

    def test_evidence_is_kept(self) -> None:
        data = (EXAMPLES / "callgrind-profile-1" / "valid" / "all-events.json").read_bytes()
        normalized = normalize(read_profile(data))
        self.assertEqual(normalized.unit, COUNT_UNIT)
        self.assertEqual(normalized.profile.sha256, hashlib.sha256(data).hexdigest())
        self.assertEqual(normalized.profile.document, json.loads(data))

    def test_the_order_of_members_has_no_effect(self) -> None:
        document = valid("callgrind-profile", "not-recorded.json")
        reordered = json.dumps(document, sort_keys=True).encode("utf-8")
        first, second = normalize(read_profile(encode(document))), normalize(read_profile(reordered))
        self.assertEqual(list(first.counters.items()), list(second.counters.items()))
        self.assertNotEqual(first.profile.sha256, second.profile.sha256)

    def test_an_invalid_profile_has_no_counts(self) -> None:
        with self.assertRaises(ValueError):
            normalize(read_profile(b"{}"))


class SpecificationTest(unittest.TestCase):
    def test_the_python_example(self) -> None:
        text = (Path(__file__).parent.parent / "docs" / "energy-evidence.md").read_text(encoding="utf-8")
        code = text.split("<!-- example -->\n\n```python\n")[1].split("```")[0]
        digest = hashlib.sha256(OUTPUT.encode("utf-8")).hexdigest()
        counts = [change(f"/events/{name}/count", count) for name, count in zip(EVENTS, TOTALS, strict=True)]
        base = valid("callgrind-profile", "all-events.json")
        first = encode(patched(base, [change("/source/raw_sha256", digest), *counts]))
        names = [hashlib.sha256(first).hexdigest()[:8]]
        for reason, value in ((None, "linux"), ("platform: /platform: ", "freebsd")):
            second = encode(patched(base, [change("/platform/system", value)]))
            names[1:] = [hashlib.sha256(second).hexdigest()[:8]]
            with tempfile.TemporaryDirectory(prefix="probe-callgrind-") as directory:
                for name, data in (("first.json", first), ("second.json", second), ("first.out", OUTPUT.encode())):
                    (Path(directory) / name).write_bytes(data)
                result = subprocess.run(
                    [sys.executable, "-c", code], cwd=directory, capture_output=True, text=True, timeout=60, check=False
                )
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            lines = result.stdout.splitlines()
            self.assertEqual(lines[:2], ["output: agrees", f"{names[0]} Ir counted 2 events per operation"])
            if reason is None:
                self.assertEqual(len(lines), 1 + 2 * len(EVENTS))
                self.assertIn(f"{names[1]} Ir counted 20000 events per operation", lines)
            else:
                self.assertEqual(len(lines), 2 + len(EVENTS))
                self.assertTrue(lines[-1].startswith(f"{names[1]} excluded: {reason}"), lines[-1])


class CompareTest(unittest.TestCase):
    def test_published_reasons(self) -> None:
        for case in load("examples/compatibility-1.json")["comparisons"]:
            with self.subTest(case["name"]):
                first = example(case["first"].removesuffix(".json"))
                second = example(case["second"].removesuffix(".json"), *case["patch"])
                for pair in ((first, second), (second, first)):
                    self.assertEqual([reason.code for reason in incompatibilities(*pair)], case["reasons"])

    def test_each_target_and_configuration_mismatch(self) -> None:
        settings = Incompatibility.SIMULATION_SETTINGS
        cases = (
            ("/platform/architecture", "aarch64", Incompatibility.PLATFORM, "/platform"),
            ("/platform/system", "freebsd", Incompatibility.PLATFORM, "/platform"),
            ("/valgrind/version", "3.26.0", Incompatibility.VALGRIND_VERSION, "/valgrind/version"),
            ("/valgrind/cache_simulation/i1/size", 65536, settings, "/valgrind"),
            ("/valgrind/cache_simulation/d1/associativity", 4, settings, "/valgrind"),
            ("/valgrind/cache_simulation/ll/line_size", 128, settings, "/valgrind"),
            ("/valgrind/cache_simulation/hardware_prefetch", True, settings, "/valgrind"),
        )
        reference = example("all-events")
        for path, value, reason, location in cases:
            with self.subTest(path):
                (diagnostic,) = incompatibilities(reference, example("all-events", change(path, value)))
                self.assertEqual((diagnostic.code, diagnostic.location), (reason.value, location))
                self.assertIn(json.dumps(value), diagnostic.message)

    def test_another_build_and_missing_events_can_be_compared(self) -> None:
        other = example(
            "all-events",
            change("/implementation/version", "9.9.9"),
            change("/build/options", ["-Os"]),
            change("/source/run", "another"),
            change("/events/Bi", {"status": "not-recorded"}),
            change("/events/Bim", {"status": "not-recorded"}),
        )
        comparison = compare_counts(example("all-events"), [other])
        self.assertEqual(comparison.excluded, ())
        # The gap stays visible on the side that has it.
        self.assertEqual(comparison.reference.counters["Bi"].count, 0)
        self.assertEqual(comparison.comparable[0].counters["Bi"], Counter(NOT_RECORDED))

    def test_unmatched_workloads_are_excluded_visibly(self) -> None:
        reference = example("all-events")
        same = example("all-events", change("/source/run", "repeated"))
        document = valid("callgrind-profile", "all-events.json")
        document["workload"]["definition"]["warm_up"] = 2
        document["workload"]["digest"] = companion_rules.workload_digest(document["workload"])
        document["platform"]["system"] = "freebsd"
        warm = read_profile(encode(document))
        comparison = compare_counts(reference, [warm, same, example("ir-only")])

        self.assertEqual(comparison.reference, normalize(reference))
        self.assertEqual(comparison.comparable, (normalize(same),))
        first, second = comparison.excluded
        self.assertEqual(first.normalized, normalize(warm))
        self.assertEqual(
            [str(reason) for reason in first.reasons],
            [
                "workload: /workload/digest: the definitions differ in: warm_up",
                'platform: /platform: the reference has {"architecture": "x86_64", "system": "linux"}, '
                'and this profile has {"architecture": "x86_64", "system": "freebsd"}',
            ],
        )
        self.assertIn("simulation-settings", [reason.code for reason in second.reasons])

    def test_equal_python_values_are_not_equal_configurations(self) -> None:
        profiles = []
        for value in (True, 1):
            document = valid("callgrind-profile", "all-events.json")
            document["workload"]["definition"]["inputs"][0]["configuration"] = {"flag": value}
            document["workload"]["digest"] = companion_rules.workload_digest(document["workload"])
            profiles.append(read_profile(encode(document)))
        (reason,) = incompatibilities(*profiles)
        self.assertEqual(str(reason), "workload: /workload/digest: the definitions differ in: inputs")

    def test_an_invalid_profile_cannot_be_compared(self) -> None:
        profile, invalid = example("all-events"), read_profile(b"{}")
        for reference, other in ((profile, invalid), (invalid, profile)):
            with self.assertRaises(ValueError):
                compare_counts(reference, [other])

    def test_a_process_without_network_and_children_gives_the_same_result(self) -> None:
        code = OFFLINE.removesuffix("raise SystemExit(main())\n") + (
            "import json\n"
            "from opentlv_probe.callgrind import compare_counts, read_profile\n"
            "texts = json.loads(sys.stdin.buffer.read())\n"
            "first, *others = [read_profile(text.encode('utf-8')) for text in texts]\n"
            "sys.stdout.buffer.write(repr(compare_counts(first, others)).encode('utf-8'))\n"
        )
        texts = [
            encode(valid("callgrind-profile", f"{name}.json")).decode("utf-8")
            for name in ("all-events", "ir-only", "not-recorded")
        ]
        result = subprocess.run(
            [sys.executable, "-c", code], input=encode(texts), capture_output=True, timeout=60, check=False
        )
        self.assertEqual(result.stderr, b"")
        first, *others = [read_profile(text.encode("utf-8")) for text in texts]
        self.assertEqual(result.stdout.decode("utf-8"), repr(compare_counts(first, others)))


if __name__ == "__main__":
    unittest.main()

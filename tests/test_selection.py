# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Lifecycle selection, explicitly named cases, and metadata filters."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import unittest
from pathlib import Path
from typing import Any

from helpers import (
    CONFORMANCE_LOG,
    DIGEST_COMPLETE,
    DIGEST_EXAMPLE_2,
    EXAMPLE_2,
    EXAMPLE_LOG,
    PINNED,
    REGISTRY,
    SNAPSHOT,
    SnapshotCopy,
)

from opentlv_probe import Collection, Exclusion, SelectionPolicy, State, load_snapshot, select
from opentlv_probe.cli import main
from opentlv_probe.provenance import preflight
from opentlv_probe.reader import ReadStatus, read_report

DEPRECATED = "example.case.000003"


class ExampleSelectionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.snapshot = load_snapshot(SNAPSHOT, Collection.EXAMPLE)

    def check_ids(self, policy: SelectionPolicy) -> list[str]:
        return [check.check_id for check in select(self.snapshot, policy).checks]

    def test_default_selects_active_cases_only(self) -> None:
        selection = select(self.snapshot)
        self.assertEqual(
            [(check.check_id, check.digest, check.state) for check in selection.checks],
            [
                ("example.case.000001/decode", DIGEST_COMPLETE, State.ACTIVE),
                ("example.case.000002/decode", DIGEST_EXAMPLE_2, State.ACTIVE),
            ],
        )
        self.assertEqual([(item.case_id, item.reason) for item in selection.excluded], [(DEPRECATED, Exclusion.DEPRECATED)])

    def test_deprecated_cases_on_explicit_inclusion(self) -> None:
        self.assertEqual(
            self.check_ids(SelectionPolicy(include_deprecated=True)),
            ["example.case.000001/decode", "example.case.000002/decode", f"{DEPRECATED}/decode"],
        )

    def test_naming_a_deprecated_case_does_not_include_it(self) -> None:
        selection = select(self.snapshot, SelectionPolicy.of([DEPRECATED]))
        self.assertEqual(selection.checks, ())
        self.assertEqual([item.reason for item in selection.excluded], [Exclusion.DEPRECATED])

    def test_named_deprecated_case_with_inclusion(self) -> None:
        self.assertEqual(self.check_ids(SelectionPolicy.of([DEPRECATED], True)), [f"{DEPRECATED}/decode"])

    def test_named_cases_restrict_the_selection(self) -> None:
        self.assertEqual(
            self.check_ids(SelectionPolicy.of(["example.case.000002"], True)), ["example.case.000002/decode"]
        )

    def test_unknown_case_is_reported(self) -> None:
        selection = select(self.snapshot, SelectionPolicy.of(["example.case.000009", "example.case.000001"]))
        self.assertEqual(selection.unknown, ("example.case.000009",))
        self.assertEqual([check.case_id for check in selection.checks], ["example.case.000001"])

    def test_examples_are_never_conformance_evidence(self) -> None:
        self.assertFalse(any(check.conformance_evidence for check in select(self.snapshot).checks))

    def test_check_carries_the_common_members(self) -> None:
        check = select(self.snapshot).checks[0]
        self.assertEqual((check.case_id, check.key, check.collection), ("example.case.000001", "decode", Collection.EXAMPLE))
        self.assertEqual((check.standard_ref, check.rules), ("urn:opentlv:corpus:standard:fixed", "flat"))
        self.assertEqual(
            (check.request.operation, check.request.strictness, check.request.view), ("decode", "strict", "sequence")
        )
        self.assertEqual(check.requires, frozenset())


class InvalidAndDefectiveSelectionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.copy = SnapshotCopy(self)

    def test_invalid_case_is_never_selected(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG, event="invalidate", case="example.case.000002", digest=DIGEST_EXAMPLE_2, reason="incorrect"
        )
        snapshot = load_snapshot(self.copy.root, Collection.EXAMPLE)
        for policy in (
            SelectionPolicy(),
            SelectionPolicy(include_deprecated=True),
            SelectionPolicy.of(["example.case.000002"]),
            SelectionPolicy.of(["example.case.000002"], True),
        ):
            with self.subTest(policy=policy):
                selection = select(snapshot, policy)
                self.assertNotIn("example.case.000002", [check.case_id for check in selection.checks])
                self.assertIn(
                    ("example.case.000002", Exclusion.INVALID), [(item.case_id, item.reason) for item in selection.excluded]
                )

    def test_defective_case_is_never_selected(self) -> None:
        self.copy.write_bytes(EXAMPLE_2, b"[]")
        snapshot = load_snapshot(self.copy.root, Collection.EXAMPLE)
        selection = select(snapshot, SelectionPolicy.of(["example.case.000002"], True))
        self.assertEqual(selection.checks, ())
        self.assertFalse(snapshot.usable)
        self.assertEqual(selection.excluded, ())

    def test_unsupported_case_is_never_selected(self) -> None:
        document = self.copy.read(EXAMPLE_2)
        document["schema"] = "urn:opentlv:corpus:schema:case:2"
        self.copy.write(EXAMPLE_2, document)
        selection = select(load_snapshot(self.copy.root, Collection.EXAMPLE))
        self.assertEqual(selection.checks, ())
        self.assertEqual(selection.excluded, ())

    def test_conformance_checks_are_conformance_evidence(self) -> None:
        self.copy.add_demo_domain()
        case_id = self.copy.write_demo_case(2)
        (check,) = select(load_snapshot(self.copy.root)).checks
        self.assertEqual(check.case_id, case_id)
        self.assertTrue(check.conformance_evidence)

    def test_empty_collection_selects_nothing(self) -> None:
        selection = select(load_snapshot(self.copy.root))
        self.assertEqual((selection.checks, selection.excluded, selection.unknown), ((), (), ()))


FIXED = "urn:opentlv:corpus:standard:fixed"
BER = "urn:opentlv:corpus:standard:ber"
DECODE = ("decode", "strict", "sequence")
TREE = ("decode", "strict", "tree")
STUB = [getattr(sys, "_base_executable", sys.executable), "-I", str(Path(__file__).with_name("stub_adapter.py"))]
F1, F2, F3, F4, F5 = (f"fixed.flat.{serial:06d}" for serial in range(1, 6))
B1, B2, B3 = (f"ber.framing.{serial:06d}" for serial in range(1, 4))


class MetadataSelectionTest(unittest.TestCase):
    """Filters on a snapshot of Fixed TLV and BER-TLV cases with synthetic tags and capabilities.

    | Case | Tags       | Checks, with their capabilities                 | State      |
    | ---- | ---------- | ----------------------------------------------- | ---------- |
    | F1   | one, both  | decode                                          | active     |
    | F2   | two        | decode                                          | active     |
    | F3   | none       | decode: cap-a                                   | active     |
    | F4   | one        | decode                                          | deprecated |
    | F5   | one        | decode                                          | invalid    |
    | B1   | one        | decode: cap-a; plain; tree: cap-a, cap-b        | active     |
    | B2   | both, two  | decode; tree: cap-b                             | active     |
    | B3   | old        | decode: cap-a                                   | deprecated |
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.copy = copy = SnapshotCopy(cls)
        pinned = json.loads((PINNED / REGISTRY).read_bytes())
        registry = copy.read(REGISTRY)
        registry["standards"] = pinned["standards"]
        registry["namespaces"] = pinned["namespaces"]
        registry["capabilities"] = [{"id": name, "description": "Synthetic"} for name in ("cap-a", "cap-b", "cap-c")]
        for standard in registry["standards"]:
            for rules in standard["rules"]:
                for request in rules["requests"]:
                    request["capabilities"] = ["cap-a", "cap-b", "cap-c"]
        copy.write(REGISTRY, registry)
        # The released payload schemas permit no `requires`, because no capability is registered.
        for name in ("fixed", "ber"):
            copy.write(f"schemas/{name}.schema.json", {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$id": f"urn:opentlv:corpus:schema:{name}",
                "type": "object",
            })
        cls.write_case(F1, ["one", "both"], [("decode", DECODE, [])])
        cls.write_case(F2, ["two"], [("decode", DECODE, [])])
        cls.write_case(F3, [], [("decode", DECODE, ["cap-a"])])
        cls.write_case(F4, ["one"], [("decode", DECODE, [])])
        cls.write_case(F5, ["one"], [("decode", DECODE, [])])
        # The file order differs from the order of the check IDs.
        cls.write_case(B1, ["one"], [("tree", TREE, ["cap-a", "cap-b"]), ("plain", DECODE, []), ("decode", DECODE, ["cap-a"])])
        cls.write_case(B2, ["both", "two"], [("decode", DECODE, []), ("tree", TREE, ["cap-b"])])
        cls.write_case(B3, ["old"], [("decode", DECODE, ["cap-a"])])
        for case_id, event, reason in ((F4, "deprecate", "retired"), (B3, "deprecate", "retired"), (F5, "invalidate", "incorrect")):
            copy.append_event(CONFORMANCE_LOG, event=event, case=case_id, digest=copy.digest(cls.case_path(case_id)), reason=reason)
        cls.snapshot = load_snapshot(copy.root)

    @staticmethod
    def case_path(case_id: str) -> str:
        return f"{case_id.partition('.')[0]}/cases/{case_id}.json"

    @classmethod
    def write_case(cls, case_id: str, tags: list[str], checks: list[tuple[str, tuple[str, str, str], list[str]]]) -> None:
        """Write the empty input, which both formats decode to no elements."""
        path = cls.case_path(case_id)
        source = "fixed/cases/fixed.flat.000001.json" if case_id.startswith("fixed") else "ber/cases/ber.framing.000001.json"
        document = json.loads((PINNED / source).read_bytes())
        document["id"] = case_id
        document["informative"]["tags"] = tags
        template = document["normative"]["assertions"][0]
        document["normative"]["assertions"] = [
            {
                "key": key,
                "request": dict(zip(("operation", "strictness", "view"), request)),
                "clauses": ["sequence.empty"],
                **({"requires": requires} if requires else {}),
                "expect": template["expect"],
            }
            for key, request, requires in checks
        ]
        cls.copy.write(path, document)

    def selected(self, *args: Any, **filters: Any) -> list[str]:
        selection = select(self.snapshot, SelectionPolicy.of(*args, **filters))
        self.assertEqual((selection.unknown, selection.unknown_filters), ((), ()))
        return [check.check_id for check in selection.checks]

    def command(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            code = main(args, out, err)
        return code, out.getvalue(), err.getvalue()

    ALL = [f"{B1}/decode", f"{B1}/plain", f"{B1}/tree", f"{B2}/decode", f"{B2}/tree", f"{F1}/decode", f"{F2}/decode", f"{F3}/decode"]

    def test_no_filter_selects_every_active_check(self) -> None:
        self.assertEqual(self.snapshot.defects, ())
        self.assertEqual(self.selected(), self.ALL)
        self.assertEqual(SelectionPolicy.of(), SelectionPolicy())

    def test_filters(self) -> None:
        fixed = (FIXED, "flat", *DECODE)
        ber_tree = (BER, "framing", *TREE)
        for filters, expected in (
            ({"formats": [FIXED]}, [f"{F1}/decode", f"{F2}/decode", f"{F3}/decode"]),
            ({"formats": [BER, FIXED]}, self.ALL),
            ({"rules": ["framing"]}, self.ALL[:5]),
            ({"rules": ["framing", "flat"]}, self.ALL),
            ({"tags": ["one"]}, [f"{B1}/decode", f"{B1}/plain", f"{B1}/tree", f"{F1}/decode"]),
            # Repeated values are alternatives, and a case with both is selected once.
            ({"tags": ["both", "two"]}, [f"{B2}/decode", f"{B2}/tree", f"{F1}/decode", f"{F2}/decode"]),
            # A capability selects checks, not cases.
            ({"required_capabilities": ["cap-a"]}, [f"{B1}/decode", f"{B1}/tree", f"{F3}/decode"]),
            ({"required_capabilities": ["cap-b"]}, [f"{B1}/tree", f"{B2}/tree"]),
            ({"required_capabilities": ["cap-a", "cap-b"]}, [f"{B1}/decode", f"{B1}/tree", f"{B2}/tree", f"{F3}/decode"]),
            # Different filters must all match.
            ({"formats": [BER], "tags": ["two"]}, [f"{B2}/decode", f"{B2}/tree"]),
            ({"formats": [BER], "tags": ["one"], "required_capabilities": ["cap-b"]}, [f"{B1}/tree"]),
            ({"requests": [fixed, ber_tree], "tags": ["one"]}, [f"{B1}/tree", f"{F1}/decode"]),
            ({"requests": [(BER, "framing", *DECODE)], "required_capabilities": ["cap-a"]}, [f"{B1}/decode"]),
            ({"case_ids": [B1, F2], "formats": [FIXED]}, [f"{F2}/decode"]),
            # Known values without a common check select nothing.
            ({"formats": [FIXED], "rules": ["framing"]}, []),
            ({"required_capabilities": ["cap-c"]}, []),
            ({"case_ids": [F3], "tags": ["one", "two"]}, []),
        ):
            with self.subTest(filters=filters):
                self.assertEqual(self.selected(**filters), expected)
                self.assertEqual(self.selected(**{name: [*values, *reversed(values)] for name, values in filters.items()}), expected)

    def test_lifecycle_stays_authoritative(self) -> None:
        self.assertEqual(self.selected(tags=["old"]), [])
        self.assertEqual(self.selected((), True, tags=["old"]), [f"{B3}/decode"])
        for include in (False, True):
            for filters in ({"tags": ["one"]}, {"case_ids": [F5]}, {"formats": [FIXED]}):
                with self.subTest(include=include, filters=filters):
                    policy = SelectionPolicy.of(include_deprecated=include, **filters)
                    selection = select(self.snapshot, policy)
                    self.assertNotIn(F5, [check.case_id for check in selection.checks])
                    self.assertIn((F5, Exclusion.INVALID), [(item.case_id, item.reason) for item in selection.excluded])

    def test_only_matching_cases_are_listed_as_excluded(self) -> None:
        def excluded(**filters: Any) -> list[str]:
            return [item.case_id for item in select(self.snapshot, SelectionPolicy.of(**filters)).excluded]

        self.assertEqual(excluded(), [B3, F4, F5])
        self.assertEqual(excluded(formats=[FIXED]), [F4, F5])
        self.assertEqual(excluded(tags=["two"]), [])
        # Filters for checks leave the exclusions of cases as they are.
        self.assertEqual(excluded(required_capabilities=["cap-b"]), [B3, F4, F5])

    def test_unusable_case_stays_excluded_under_every_filter(self) -> None:
        copy = SnapshotCopy(self)
        shutil.copytree(self.copy.root, copy.root, dirs_exist_ok=True)
        document = copy.read(self.case_path(F2))
        document["informative"]["title"] = ""
        copy.write(self.case_path(F2), document)
        snapshot = load_snapshot(copy.root)
        self.assertTrue(snapshot.usable)
        for filters in ({}, {"formats": [BER]}, {"tags": ["one"]}, {"required_capabilities": ["cap-a"]}):
            with self.subTest(filters=filters):
                selection = select(snapshot, SelectionPolicy.of(**filters))
                self.assertNotIn(F2, [check.case_id for check in selection.checks])
                self.assertIn((F2, Exclusion.CORPUS_DEFECT), [(item.case_id, item.reason) for item in selection.excluded])

    def test_unknown_values(self) -> None:
        selection = select(
            self.snapshot,
            SelectionPolicy.of(
                formats=["urn:opentlv:corpus:standard:other", FIXED], rules=["other"], tags=["zzz", "none", "one"],
                required_capabilities=["cap-z"],
            ),
        )
        self.assertEqual(
            selection.unknown_filters,
            (
                ("format", "urn:opentlv:corpus:standard:other"), ("rule set", "other"), ("tag", "none"), ("tag", "zzz"),
                ("required capability", "cap-z"),
            ),
        )
        for option, value, name in (
            ("--format", "urn:opentlv:corpus:standard:other", "format"),
            ("--rules", "other", "rule set"),
            ("--tag", "none", "tag"),
            ("--required-capability", "cap-z", "required capability"),
        ):
            with self.subTest(option=option):
                code, out, err = self.command("select", "--corpus", str(self.copy.root), option, value)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(f"the conformance collection has no {name} {value}\n", err)

    def test_invalid_values(self) -> None:
        for option, name, values in (
            ("--format", "formats", ("fixed", FIXED + ":1", FIXED + "\n", "")),
            ("--rules", "rules", ("Flat", "a" * 17, "flat-x", "")),
            ("--tag", "tags", ("One", "a--b", "a" * 33, "one\n", "")),
            ("--required-capability", "required_capabilities", ("cap_a", "a" * 33, "")),
        ):
            for value in values:
                with self.subTest(option=option, value=value):
                    with self.assertRaisesRegex(ValueError, "^invalid "):
                        SelectionPolicy.of(**{name: [value]})
                    code, out, err = self.command("select", "--corpus", str(self.copy.root), option, value)
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn("error: invalid ", err)
        with self.assertRaises(ValueError):
            SelectionPolicy.of(tags=[1])  # type: ignore[list-item]

    def test_command_and_python_api_agree(self) -> None:
        for options, filters in (
            ([], {}),
            (["--format", BER, "--tag", "one", "--tag", "two"], {"formats": [BER], "tags": ["one", "two"]}),
            (["--rules", "flat", "--required-capability", "cap-a"], {"rules": ["flat"], "required_capabilities": ["cap-a"]}),
            (["--include-deprecated", "--tag", "old"], {"include_deprecated": True, "tags": ["old"]}),
            (["--format", FIXED, "--rules", "framing"], {"formats": [FIXED], "rules": ["framing"]}),
        ):
            with self.subTest(options=options):
                expected = self.selected(**filters)
                code, out, _ = self.command("select", "--corpus", str(self.copy.root), *options)
                self.assertEqual([line.split("\t")[0] for line in out.splitlines()], expected)
                self.assertEqual(code, 0 if expected else 1)

    def run_report(self, *options: str) -> tuple[int, bytes]:
        code, out, _ = self.command("run", "--corpus", str(self.copy.root), *options, "--report", "-", "--", *STUB, "unsupported")
        source = read_report(out.encode())
        self.assertEqual((source.status, source.diagnostics), (ReadStatus.VALID, ()))
        return code, out.encode()

    def test_report_records_the_filtered_cases_and_requests(self) -> None:
        for options, cases, requests, count, replayable in (
            ([], [], [], 8, True),
            (["--tag", "one"], [B1, F1, F4, F5], [], 4, True),
            (["--format", BER, "--tag", "two", "--required-capability", "cap-b"], [B2], [[BER, "framing", *TREE]], 1, True),
            # `plain` has the request of `decode` but no capability, which cases and requests cannot express.
            (["--case", B1, "--required-capability", "cap-a"], [B1], [[BER, "framing", *DECODE], [BER, "framing", *TREE]], 2, False),
        ):
            with self.subTest(options=options):
                _, data = self.run_report(*options)
                selection = json.loads(data)["selection"]
                self.assertEqual(set(selection), {"cases", "include_deprecated", "requests", "checks", "excluded"})
                self.assertEqual((selection["cases"], selection["requests"], selection["checks"]), (cases, requests, count))
                (item,) = (item for item in preflight(read_report(data), self.copy.root).items if item.name == "selection")
                self.assertEqual(item.state.value, "verified" if replayable else "changed")

    def test_run_without_a_match_is_insufficient_evidence(self) -> None:
        code, data = self.run_report("--case", F3, "--tag", "one")
        document = json.loads(data)
        self.assertEqual(code, 1)
        self.assertEqual((document["selection"]["cases"], document["selection"]["checks"]), ([F3], 0))
        self.assertIn("no-judged-checks", document["ci"]["reasons"])


if __name__ == "__main__":
    unittest.main()

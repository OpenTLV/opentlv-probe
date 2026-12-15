# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Lifecycle selection, including explicitly named cases."""

from __future__ import annotations

import unittest

from helpers import DIGEST_COMPLETE, DIGEST_EXAMPLE_2, EXAMPLE_2, EXAMPLE_LOG, SNAPSHOT, SnapshotCopy

from opentlv_probe import Collection, Exclusion, SelectionPolicy, State, load_snapshot, select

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
        self.assertEqual((check.standard_ref, check.rules), ("urn:opentlv:corpus:standard:fixed:1", "flat"))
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
        self.assertEqual([item.reason for item in selection.excluded], [Exclusion.CORPUS_DEFECT])

    def test_unsupported_case_is_never_selected(self) -> None:
        document = self.copy.read(EXAMPLE_2)
        document["schema"] = "urn:opentlv:corpus:schema:case:2"
        self.copy.write(EXAMPLE_2, document)
        selection = select(load_snapshot(self.copy.root, Collection.EXAMPLE))
        self.assertIn(("example.case.000002", Exclusion.UNSUPPORTED), [(i.case_id, i.reason) for i in selection.excluded])

    def test_conformance_checks_are_conformance_evidence(self) -> None:
        self.copy.add_demo_domain()
        case_id = self.copy.write_demo_case(2)
        (check,) = select(load_snapshot(self.copy.root)).checks
        self.assertEqual(check.case_id, case_id)
        self.assertTrue(check.conformance_evidence)

    def test_empty_collection_selects_nothing(self) -> None:
        selection = select(load_snapshot(self.copy.root))
        self.assertEqual((selection.checks, selection.excluded, selection.unknown), ((), (), ()))


if __name__ == "__main__":
    unittest.main()

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Generic support and applicability decisions."""

from __future__ import annotations

import unittest

from helpers import DEMO_REF, FIRST, SnapshotCopy, demo_assertion

from opentlv_probe import (
    Applicability,
    Request,
    StandardSupport,
    SupportDeclaration,
    decide,
    load_snapshot,
    select,
)

SEQUENCE_REQUEST = Request("decode", "strict", "sequence")
FIRST_REQUEST = Request("decode", "strict", "first")


class SupportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        copy = SnapshotCopy(cls)
        copy.add_demo_domain()
        copy.write_demo_case(1, [demo_assertion("decode"), demo_assertion("first", FIRST, requires=["view-first"])])
        cls.decode, cls.first = select(load_snapshot(copy.root)).checks

    def declaration(self, *, rules=("flat",), requests=(SEQUENCE_REQUEST, FIRST_REQUEST), capabilities=()):
        return SupportDeclaration(
            (StandardSupport(DEMO_REF, frozenset(rules), frozenset(requests)),), frozenset(capabilities)
        )

    def test_applicable(self) -> None:
        declaration = self.declaration(capabilities=["view-first"])
        self.assertEqual(decide(self.decode, declaration).applicability, Applicability.APPLICABLE)
        self.assertEqual(decide(self.first, declaration).applicability, Applicability.APPLICABLE)

    def test_missing_capability_is_not_applicable(self) -> None:
        decision = decide(self.first, self.declaration())
        self.assertEqual(decision.applicability, Applicability.NOT_APPLICABLE)
        self.assertIn("view-first", decision.detail)
        self.assertEqual(decide(self.decode, self.declaration()).applicability, Applicability.APPLICABLE)

    def test_unsupported_standard(self) -> None:
        self.assertEqual(decide(self.decode, SupportDeclaration()).applicability, Applicability.UNSUPPORTED)

    def test_unsupported_rule_set(self) -> None:
        decision = decide(self.decode, self.declaration(rules=("nested",)))
        self.assertEqual(decision.applicability, Applicability.UNSUPPORTED)

    def test_unsupported_request(self) -> None:
        decision = decide(self.first, self.declaration(requests=(SEQUENCE_REQUEST,), capabilities=["view-first"]))
        self.assertEqual(decision.applicability, Applicability.UNSUPPORTED)

    def test_unsupported_takes_precedence_over_not_applicable(self) -> None:
        decision = decide(self.first, self.declaration(requests=(SEQUENCE_REQUEST,)))
        self.assertEqual(decision.applicability, Applicability.UNSUPPORTED)


if __name__ == "__main__":
    unittest.main()

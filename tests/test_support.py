# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Generic support and applicability decisions."""

from __future__ import annotations

import unittest
from typing import Any

from helpers import DEMO_REF, FIRST, SnapshotCopy, demo_assertion

from opentlv_probe import (
    Applicability,
    InvalidDeclaration,
    Request,
    StandardSupport,
    SupportDeclaration,
    decide,
    load_snapshot,
    select,
)

SEQUENCE_REQUEST = Request("decode", "strict", "sequence")
FIRST_REQUEST = Request("decode", "strict", "first")
CONFIGURATION = {"mode": "plain"}
"""The configuration of the demo case."""


class SupportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        copy = SnapshotCopy(cls)
        copy.add_demo_domain()
        copy.write_demo_case(1, [demo_assertion("decode"), demo_assertion("first", FIRST, requires=["view-first"])])
        cls.decode, cls.first = select(load_snapshot(copy.root)).checks

    def declaration(
        self,
        *,
        rules: Any = ("flat",),
        requests: Any = (SEQUENCE_REQUEST, FIRST_REQUEST),
        capabilities: Any = (),
        configurations: Any = True,
    ) -> SupportDeclaration:
        return SupportDeclaration(
            (
                StandardSupport(
                    DEMO_REF, frozenset(rules), frozenset(requests), frozenset(capabilities), configurations
                ),
            )
        )

    def applicability(self, check: Any, declaration: SupportDeclaration) -> Applicability:
        return decide(check, declaration, CONFIGURATION).applicability

    def test_applicable(self) -> None:
        declaration = self.declaration(capabilities=["view-first"])
        self.assertEqual(self.applicability(self.decode, declaration), Applicability.APPLICABLE)
        self.assertEqual(self.applicability(self.first, declaration), Applicability.APPLICABLE)

    def test_missing_capability_is_not_applicable(self) -> None:
        decision = decide(self.first, self.declaration(), CONFIGURATION)
        self.assertEqual(decision.applicability, Applicability.NOT_APPLICABLE)
        self.assertIn("view-first", decision.detail)
        self.assertEqual(self.applicability(self.decode, self.declaration()), Applicability.APPLICABLE)

    def test_capabilities_belong_to_their_edition(self) -> None:
        other = StandardSupport(
            "urn:opentlv:corpus:standard:other:1", frozenset({"flat"}), frozenset({FIRST_REQUEST}), frozenset({"view-first"})
        )
        declaration = SupportDeclaration(self.declaration().standards + (other,))
        self.assertEqual(self.applicability(self.first, declaration), Applicability.NOT_APPLICABLE)

    def test_unsupported_standard(self) -> None:
        self.assertEqual(self.applicability(self.decode, SupportDeclaration()), Applicability.UNSUPPORTED)

    def test_unsupported_rule_set(self) -> None:
        self.assertEqual(self.applicability(self.decode, self.declaration(rules=("nested",))), Applicability.UNSUPPORTED)

    def test_unsupported_request(self) -> None:
        declaration = self.declaration(requests=(SEQUENCE_REQUEST,), capabilities=["view-first"])
        self.assertEqual(self.applicability(self.first, declaration), Applicability.UNSUPPORTED)

    def test_configuration(self) -> None:
        supported = {"properties": {"mode": {"enum": ["plain", "packed"]}}}
        unsupported = {"properties": {"mode": {"const": "packed"}}}
        self.assertEqual(
            self.applicability(self.decode, self.declaration(configurations=supported)), Applicability.APPLICABLE
        )
        decision = decide(self.decode, self.declaration(configurations=unsupported), CONFIGURATION)
        self.assertEqual(decision.applicability, Applicability.UNSUPPORTED)
        self.assertIn("configuration", decision.detail)
        self.assertEqual(self.applicability(self.decode, self.declaration(configurations=False)), Applicability.UNSUPPORTED)

    def test_configuration_formats_are_not_checked(self) -> None:
        schema = {"properties": {"mode": {"format": "email"}}}
        self.assertEqual(self.applicability(self.decode, self.declaration(configurations=schema)), Applicability.APPLICABLE)

    def test_configuration_schema_that_cannot_be_applied(self) -> None:
        for schema in ({"$ref": "#/$defs/missing"}, {"$ref": "https://example.com/schema"}):
            with self.subTest(schema), self.assertRaises(InvalidDeclaration):
                decide(self.decode, self.declaration(configurations=schema), CONFIGURATION)

    def test_unsupported_takes_precedence_over_not_applicable(self) -> None:
        declaration = self.declaration(requests=(SEQUENCE_REQUEST,))
        self.assertEqual(self.applicability(self.first, declaration), Applicability.UNSUPPORTED)
        declaration = self.declaration(configurations=False)
        self.assertEqual(self.applicability(self.first, declaration), Applicability.UNSUPPORTED)


if __name__ == "__main__":
    unittest.main()

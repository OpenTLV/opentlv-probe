# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Canonical JSON and the definition digest against published values.

The expected digests and the canonical line are the digest vectors that the
universal test case contract of the pinned Corpus release publishes. The
canonical forms of the RFC 8785 examples were derived by hand from the RFC
rules. No expected value is computed by Probe.
"""

from __future__ import annotations

import json
import unittest

from helpers import (
    DIGEST_CLAUSE_REMOVED,
    DIGEST_COMPLETE,
    DIGEST_EXAMPLE_2,
    DIGEST_EXAMPLE_3,
    DIGEST_SUBJECT_CHANGED,
    EXAMPLE_1,
    EXAMPLE_2,
    EXAMPLE_3,
    SNAPSHOT,
)

from opentlv_probe import StrictJsonError, canonicalize, definition_digest, file_digest

# The canonical form of the complete case, as published in the contract.
PUBLISHED_CANONICAL_FORM = (
    '{"id":"example.case.000001","normative":{"assertions":[{"clauses":["sequence.layout","element.tag",'
    '"element.length","element.value","representation.tag"],"expect":{"result":{"elements":[{"tag":"0000",'
    '"value":""},{"tag":"1234","value":"aa"},{"tag":"1234","value":"bbcc"}],"outcome":"accept"}},"key":"decode",'
    '"request":{"operation":"decode","strictness":"strict","view":"sequence"}}],"configuration":{"length":'
    '{"byte_order":"big-endian","width":2},"tag":{"byte_order":"little-endian","width":2}},"input":{"octets":'
    '"0000000034120001aa34120002bbcc"},"standard":{"ref":"urn:opentlv:corpus:standard:fixed:1","rules":"flat"}},'
    '"schema":"urn:opentlv:corpus:schema:case:1"}'
)


def complete_case_text() -> str:
    return (SNAPSHOT / EXAMPLE_1).read_text(encoding="utf-8")


def complete_case() -> dict:
    return json.loads(complete_case_text())


def digest_of(document: dict) -> str:
    return file_digest(json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8"))


class DigestVectorTest(unittest.TestCase):
    """The digest vectors of the universal test case contract."""

    def test_canonical_form_of_the_complete_case(self) -> None:
        document = complete_case()
        definition = {name: document[name] for name in ("schema", "id", "normative")}
        self.assertEqual(canonicalize(definition), PUBLISHED_CANONICAL_FORM)

    def test_complete_case(self) -> None:
        self.assertEqual(file_digest((SNAPSHOT / EXAMPLE_1).read_bytes()), DIGEST_COMPLETE)

    def test_informative_edit_keeps_the_digest(self) -> None:
        document = complete_case()
        document["informative"]["title"] = "Another title"
        document["informative"]["tags"].append("another-tag")
        self.assertEqual(digest_of(document), DIGEST_COMPLETE)

    def test_reformatting_keeps_the_digest(self) -> None:
        document = complete_case()
        reversed_members = dict(reversed(list(document.items())))
        text = json.dumps(reversed_members, ensure_ascii=False, separators=(",", ":"))
        self.assertEqual(file_digest(text.encode("utf-8")), DIGEST_COMPLETE)

    def test_clause_removed(self) -> None:
        document = complete_case()
        document["normative"]["assertions"][0]["clauses"].remove("representation.tag")
        self.assertEqual(digest_of(document), DIGEST_CLAUSE_REMOVED)

    def test_subject_changed(self) -> None:
        document = complete_case()
        document["normative"]["input"]["octets"] = "0000000034120001aa34120002bbcd"
        document["normative"]["assertions"][0]["expect"]["result"]["elements"][2]["value"] = "bbcd"
        self.assertEqual(digest_of(document), DIGEST_SUBJECT_CHANGED)

    def test_other_example_cases(self) -> None:
        self.assertEqual(file_digest((SNAPSHOT / EXAMPLE_2).read_bytes()), DIGEST_EXAMPLE_2)
        self.assertEqual(file_digest((SNAPSHOT / EXAMPLE_3).read_bytes()), DIGEST_EXAMPLE_3)

    def test_documents_without_a_digest(self) -> None:
        text = complete_case_text()
        width = '"width": 2,'
        self.assertIn(width, text)
        variants = {
            "duplicate member": text.replace('"schema":', '"schema": "x", "schema":', 1),
            "fraction": text.replace(width, '"width": 1.0,', 1),
            "NaN": text.replace(width, '"width": NaN,', 1),
            "2^53": text.replace(width, '"width": 9007199254740992,', 1),
        }
        for name, variant in variants.items():
            with self.subTest(name), self.assertRaises(StrictJsonError):
                file_digest(variant.encode("utf-8"))

    def test_a_tampered_definition_changes_the_digest(self) -> None:
        document = complete_case()
        document["normative"]["configuration"]["tag"]["byte_order"] = "big-endian"
        self.assertNotIn(digest_of(document), {DIGEST_COMPLETE, DIGEST_CLAUSE_REMOVED, DIGEST_SUBJECT_CHANGED})

    def test_digest_requires_the_definition_members(self) -> None:
        document = complete_case()
        del document["normative"]
        with self.assertRaises(ValueError):
            definition_digest(document)


class CanonicalJsonTest(unittest.TestCase):
    """RFC 8785 rules that matter for Corpus documents."""

    def test_members_sort_by_utf16_code_units(self) -> None:
        value = {"Ａ": 1, "\U0001d11e": 2, "a": 3, "é": 4, "": 5}
        self.assertEqual(canonicalize(value), '{"":5,"a":3,"é":4,"\U0001d11e":2,"Ａ":1}')

    def test_strings_escape_only_what_rfc8785_requires(self) -> None:
        value = '"\\\x00\x1f\x7f\b\t\n\f\r/€ '
        expected = '"\\"\\\\\\u0000\\u001f\x7f\\b\\t\\n\\f\\r/€ "'
        self.assertEqual(canonicalize(value), expected)

    def test_literals_and_empty_values(self) -> None:
        self.assertEqual(canonicalize([True, False, None, [], {}, [[]], {"a": {}}]), '[true,false,null,[],{},[[]],{"a":{}}]')

    def test_integer_limits(self) -> None:
        self.assertEqual(
            canonicalize([2**53 - 1, -(2**53 - 1), 0, -1]), "[9007199254740991,-9007199254740991,0,-1]"
        )

    def test_arrays_keep_their_order(self) -> None:
        self.assertEqual(canonicalize(["b", "a", "b"]), '["b","a","b"]')

    def test_refuses_values_outside_the_contract(self) -> None:
        with self.assertRaises(ValueError):
            canonicalize(2**53)
        with self.assertRaises(TypeError):
            canonicalize(1.5)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The published known-defect declaration contract: schema, examples, and reading.

The schema and examples are read from the installed package, so the tests
also show that a clean installation ships them.
"""

from __future__ import annotations

import hashlib
import json
import unittest
from dataclasses import FrozenInstanceError
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator

from opentlv_probe import (
    KNOWN_DEFECTS_SCHEMAS,
    Identity,
    InvalidKnownDefects,
    ReviewStatus,
    canonicalize,
    load_known_defects,
    read_known_defects,
)
from opentlv_probe.strictjson import parse

DECLARATIONS = files("opentlv_probe") / "declarations"
EXAMPLES = DECLARATIONS / "examples" / "2"
DIALECT = "https://json-schema.org/draft/2020-12/schema"
IDENTITY = "urn:opentlv:probe:schema:known-defects:2"

DIGEST_1 = "sha256:b409eb4522ccd9bf53000b27fbec8bac1802c963555dba9f3a3b7ca830be0163"
REVISION = "0123456789abcdef0123456789abcdef01234567"
LIBRARY = Identity("example-library", "2.4.1", REVISION)

VALID = ("empty", "proposed", "reviewed")

# Each negative example and the rule that refuses it. The schema refuses
# those with `known-defects.invalid`; the others are valid against the
# schema, and only the rules of the contract refuse them.
INVALID = {
    "check-without-key": "known-defects.invalid",
    "conflict-digest": "known-defects.conflict",
    "conflict-finding": "known-defects.conflict",
    "conflict-observation": "known-defects.conflict",
    "digest-uppercase": "known-defects.invalid",
    "duplicate": "known-defects.duplicate",
    "execution-error": "known-defects.invalid",
    "finding-url": "known-defects.invalid",
    "missing-review": "known-defects.invalid",
    "missing-version": "known-defects.invalid",
    "proposed-required": "known-defects.invalid",
    "rejection-with-result": "known-defects.invalid",
    "reviewed-without-reviewers": "known-defects.invalid",
    "unsupported-version": "known-defects.unsupported",
    "wildcard-member": "known-defects.invalid",
}


def load_schema() -> Any:
    return parse((DECLARATIONS / "schemas" / "known-defects-2.schema.json").read_bytes())


def example(kind: str, name: str) -> bytes:
    return (EXAMPLES / kind / f"{name}.json").read_bytes()


def encode(document: Any) -> bytes:
    return json.dumps(document).encode("utf-8")


def declaration(**members: Any) -> dict[str, Any]:
    item = {
        "finding": "EX-2026-001",
        "implementation": {"name": "example-library", "version": "2.4.1", "revision": REVISION},
        "check_id": "example.case.000001/decode",
        "digest": DIGEST_1,
        "descriptor": ['urn:opentlv:corpus:standard:fixed', 'flat', 'decode', 'strict', 'sequence'],
        "snapshot_sha256": "2e30ad1ce2bd0596019718ac2a226f7b674182c43242f9c25e91e9e0e2cdae5f",
        "observation": {"outcome": "reject", "reason": "truncated.value"},
        "review": {"status": "reviewed", "reviewers": ["example-reviewer"], "date": "2026-12-15"},
        "required": True,
    }
    item.update(members)
    return item


def document(*declarations: dict[str, Any]) -> dict[str, Any]:
    return {"schema": IDENTITY, "declarations": list(declarations)}


class SchemaTest(unittest.TestCase):
    def test_published_schema(self) -> None:
        names = sorted(entry.name for entry in (DECLARATIONS / "schemas").iterdir())
        self.assertEqual(names, ["known-defects-2.schema.json"])
        self.assertEqual(KNOWN_DEFECTS_SCHEMAS, frozenset({IDENTITY}))

    def test_schema_is_self_contained_draft_2020_12(self) -> None:
        schema = load_schema()
        self.assertEqual(schema["$schema"], DIALECT)
        self.assertEqual(schema["$id"], IDENTITY)
        Draft202012Validator.check_schema(schema)
        pending: list[Any] = [schema]
        while pending:
            item = pending.pop()
            if isinstance(item, dict):
                for name, value in item.items():
                    if name in ("$ref", "$dynamicRef"):
                        self.assertTrue(value.startswith("#"), value)
                    pending.append(value)
            elif isinstance(item, list):
                pending.extend(item)


class ExampleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.validator = Draft202012Validator(load_schema(), format_checker=Draft202012Validator.FORMAT_CHECKER)

    def test_published_examples(self) -> None:
        for kind, names in (("valid", VALID), ("invalid", INVALID)):
            with self.subTest(kind):
                found = sorted(entry.name for entry in (EXAMPLES / kind).iterdir())
                self.assertEqual(found, sorted(f"{name}.json" for name in names))

    def test_valid_examples(self) -> None:
        for name in VALID:
            with self.subTest(name):
                self.assertTrue(self.validator.is_valid(parse(example("valid", name))))
                read_known_defects(example("valid", name))

    def test_invalid_examples(self) -> None:
        for name, code in INVALID.items():
            with self.subTest(name):
                with self.assertRaises(InvalidKnownDefects) as raised:
                    read_known_defects(example("invalid", name))
                self.assertEqual(raised.exception.code, code)
                # Only the rules that a schema cannot express need the reader.
                schema_valid = self.validator.is_valid(parse(example("invalid", name)))
                self.assertEqual(schema_valid, code in ("known-defects.duplicate", "known-defects.conflict"))

    def test_reviewed_example(self) -> None:
        first, second, third = read_known_defects(example("valid", "reviewed"))
        self.assertEqual(first.implementation, LIBRARY)
        self.assertEqual(first.check_id, "example.case.000001/decode")
        self.assertEqual(first.digest, DIGEST_1)
        self.assertTrue(first.reviewed)
        self.assertTrue(first.required)
        self.assertEqual(first.review.reviewers, ("example-reviewer",))
        self.assertEqual(first.review.date, "2026-12-15")
        self.assertFalse(second.required)
        # One finding can cover several implementations; an absent revision
        # is an identity of its own.
        self.assertEqual(third.finding, first.finding)
        self.assertEqual(third.implementation, Identity("example-library", "2.4.0"))
        self.assertEqual(third.canonical_observation, first.canonical_observation)

    def test_proposed_example(self) -> None:
        (proposed,) = read_known_defects(example("valid", "proposed"))
        self.assertIs(proposed.review.status, ReviewStatus.PROPOSED)
        self.assertFalse(proposed.reviewed)
        self.assertFalse(proposed.required)
        self.assertEqual(proposed.review.reviewers, ())
        self.assertIsNone(proposed.review.date)

    def test_conflict_index(self) -> None:
        with self.assertRaises(InvalidKnownDefects) as raised:
            read_known_defects(example("invalid", "duplicate"))
        self.assertEqual(raised.exception.index, 2)


class ReadTest(unittest.TestCase):
    def assertRefused(self, data: bytes, code: str) -> None:
        with self.assertRaises(InvalidKnownDefects) as raised:
            read_known_defects(data)
        self.assertEqual(raised.exception.code, code, raised.exception.message)

    def test_strict_json(self) -> None:
        valid = encode(document(declaration()))
        self.assertRefused(b"\xef\xbb\xbf" + valid, "json.encoding")
        self.assertRefused(valid.replace(b'"required": true', b'"required": true, "required": true'), "json.duplicate-member")
        number = document(declaration(observation={"outcome": "accept", "elements": [{"tag": 1.5}]}))
        self.assertRefused(encode(number), "json.number")
        self.assertRefused(b"[]", "known-defects.invalid")
        self.assertRefused(encode({"declarations": []}), "known-defects.unsupported")
        self.assertRefused(encode({"schema": "urn:opentlv:probe:schema:report:1", "declarations": []}), "known-defects.unsupported")

    def test_observation_is_compared_canonically(self) -> None:
        observation = {"outcome": "accept", "elements": [{"tag": "01", "value": ""}]}
        reordered = {"elements": [{"value": "", "tag": "01"}], "outcome": "accept"}
        (read,) = read_known_defects(encode(document(declaration(observation=observation))))
        self.assertEqual(read.canonical_observation, canonicalize(reordered))
        self.assertEqual(read.observation, observation)
        twice = document(declaration(observation=observation), declaration(observation=reordered))
        self.assertRefused(encode(twice), "known-defects.duplicate")

    def test_identities_are_exact(self) -> None:
        # Declarations of different identities never conflict.
        implementations = [
            {"name": "example-library", "version": "2.4.1", "revision": REVISION},
            {"name": "example-library", "version": "2.4.1"},
            {"name": "example-library", "version": "2.4.1", "revision": REVISION.upper()},
            {"name": "Example-Library", "version": "2.4.1"},
            {"name": "example-library", "version": "2.4.1 "},
            {"name": "example-library", "version": "v2.4.1"},
        ]
        declarations = [declaration(implementation=item) for item in implementations]
        read = read_known_defects(encode(document(*declarations)))
        self.assertEqual(len({item.key for item in read}), len(implementations))

    def test_one_declaration_per_implementation_and_check(self) -> None:
        other_check = declaration(check_id="example.case.000002/decode")
        self.assertEqual(len(read_known_defects(encode(document(declaration(), other_check)))), 2)
        for change in (
            {"required": False},
            {"review": {"status": "reviewed", "reviewers": ["another-reviewer"], "date": "2026-12-16"}},
            {"observation": {"outcome": "reject"}},
        ):
            with self.subTest(change):
                self.assertRefused(encode(document(declaration(), declaration(**change))), "known-defects.conflict")

    def test_review(self) -> None:
        valid = [
            {"status": "reviewed", "reviewers": ["a", "b"], "date": "2026-02-28"},
            {"status": "proposed"},
        ]
        for review in valid:
            with self.subTest(review):
                read_known_defects(encode(document(declaration(review=review, required=False))))
        invalid = [
            {"status": "reviewed", "reviewers": [], "date": "2026-12-15"},
            {"status": "reviewed", "reviewers": ["a", "a"], "date": "2026-12-15"},
            {"status": "reviewed", "reviewers": ["a"]},
            {"status": "reviewed", "reviewers": ["a"], "date": "2026-02-30"},
            {"status": "reviewed", "reviewers": ["a"], "date": "2026-12-15T00:00:00Z"},
            {"status": "reviewed", "reviewers": ["a\nb"], "date": "2026-12-15"},
            {"status": "proposed", "reviewers": ["a"]},
            {"status": "proposed", "date": "2026-12-15"},
            {"status": "approved"},
            {"status": "reviewed", "reviewers": ["a"], "date": "2026-12-15", "note": "x"},
        ]
        for review in invalid:
            with self.subTest(review):
                self.assertRefused(encode(document(declaration(review=review, required=False))), "known-defects.invalid")

    def test_members(self) -> None:
        valid = [
            {"finding": "TL-2026-001"},
            {"finding": "urn:example:finding:7"},
            {"finding": "x" * 64},
            {"check_id": "fixed.flat.000018/decode"},
            {"check_id": "example.case.000001/" + "k" * 32},
            {"observation": {"outcome": "reject"}},
            {"observation": {"outcome": "accept"}},
            {"observation": {"outcome": "accept", "elements": [], "extra": {"nested": [1, None, True]}}},
        ]
        for change in valid:
            with self.subTest(change):
                read_known_defects(encode(document(declaration(**change))))
        invalid = [
            {"finding": ""},
            {"finding": "x" * 65},
            {"finding": "EX 2026 001"},
            {"finding": "-EX"},
            {"implementation": {"name": "", "version": "1"}},
            {"implementation": {"name": "a", "version": "1", "commit": REVISION}},
            {"check_id": "example.case.000001/" + "k" * 33},
            {"check_id": "example.case.000001/Decode"},
            {"digest": "d9b1d4f77ae609c1ceea8e298c9ebc2818bb70b788bd15b83cfb82269d33febe"},
            {"digest": "sha256:" + "0" * 63},
            {"observation": {"outcome": "accept", "reason": "truncated"}},
            {"observation": {"outcome": "reject", "reason": "Truncated"}},
            {"observation": {"outcome": "reject", "reason": "truncated", "native_code": "E"}},
            {"observation": {"reason": "truncated"}},
            {"required": "yes"},
            {"verdict": "pass"},
        ]
        for change in invalid:
            with self.subTest(change):
                self.assertRefused(encode(document(declaration(**change))), "known-defects.invalid")
        for name in ("finding", "implementation", "check_id", "digest", "observation", "review", "required"):
            with self.subTest(missing=name):
                item = declaration()
                del item[name]
                self.assertRefused(encode(document(item)), "known-defects.invalid")

    def test_document_members(self) -> None:
        self.assertEqual(read_known_defects(encode(document())), ())
        self.assertRefused(encode({"schema": IDENTITY}), "known-defects.invalid")
        self.assertRefused(encode(dict(document(), note="x")), "known-defects.invalid")
        self.assertRefused(encode({"schema": IDENTITY, "declarations": {}}), "known-defects.invalid")

    def test_observations_are_those_of_the_document(self) -> None:
        data = example("valid", "reviewed")
        declarations = read_known_defects(data)
        expected = [item["observation"] for item in parse(data)["declarations"]]
        self.assertEqual([item.observation for item in declarations], expected)

    def test_loaded_document_keeps_its_identity_and_hash(self) -> None:
        for name in VALID:
            with self.subTest(name):
                data = example("valid", name)
                loaded = load_known_defects(data)
                self.assertEqual(loaded.schema, IDENTITY)
                self.assertEqual(loaded.sha256, hashlib.sha256(data).hexdigest())
                self.assertEqual(loaded.declarations, read_known_defects(data))
        for name, code in INVALID.items():
            with self.subTest(name), self.assertRaises(InvalidKnownDefects) as raised:
                load_known_defects(example("invalid", name))
            self.assertEqual(raised.exception.code, code)

    def test_declarations_are_immutable(self) -> None:
        # Regression: the observation that matching compares and the one
        # that a consumer reads must never diverge after reading.
        (read,) = read_known_defects(example("valid", "proposed"))
        canonical = read.canonical_observation
        original = read.observation
        observation = read.observation
        observation["outcome"] = "reject"
        observation["elements"].append({"tag": "00", "value": ""})
        self.assertEqual(read.observation, original)
        self.assertEqual(read.canonical_observation, canonical)
        self.assertEqual(canonicalize(read.observation), canonical)
        self.assertIsNot(read.observation, read.observation)
        for name, value in (("canonical_observation", "{}"), ("required", True), ("finding", "EX-2026-999")):
            with self.subTest(name), self.assertRaises(FrozenInstanceError):
                setattr(read, name, value)
        # The property has no setter. A frozen dataclass with slots refuses
        # the assignment with TypeError on CPython 3.11 and AttributeError
        # on later versions.
        with self.assertRaises((AttributeError, TypeError)):
            read.observation = {}  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            read.review.date = "2026-12-16"  # type: ignore[misc]
        self.assertIsInstance(read.review.reviewers, tuple)
        self.assertEqual(hash(read), hash(read_known_defects(example("valid", "proposed"))[0]))


if __name__ == "__main__":
    unittest.main()

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The published adapter protocol: its schemas and example transcripts.

The schemas and transcripts are read from the installed package, so the
tests also show that a clean installation ships them.
"""

from __future__ import annotations

import copy
import unittest
from importlib.resources import files
from importlib.resources.abc import Traversable
from typing import Any

from jsonschema import Draft202012Validator

from opentlv_probe.strictjson import parse

PROTOCOL = files("opentlv_probe") / "protocol"
DIALECT = "https://json-schema.org/draft/2020-12/schema"
VERSION = 1
SCHEMA_NAMES = ("adapter-hello", "adapter-handshake", "adapter-request", "adapter-response")
TRANSCRIPTS = ("decode", "limits")
SUBJECT_MEMBERS = {"standard", "configuration", "input", "request"}

FIXED = {"ref": "urn:opentlv:corpus:standard:fixed:1", "rules": "flat"}
SEQUENCE = {"operation": "decode", "strictness": "strict", "view": "sequence"}
CONFIGURATION = {"tag": {"width": 1, "byte_order": "big-endian"}, "length": {"width": 1, "byte_order": "big-endian"}}


def schema_file(name: str) -> Traversable:
    return PROTOCOL / "schemas" / f"{name}-{VERSION}.schema.json"


def load_schema(name: str) -> Any:
    return parse(schema_file(name).read_bytes())


def validator(name: str) -> Draft202012Validator:
    return Draft202012Validator(load_schema(name), format_checker=Draft202012Validator.FORMAT_CHECKER)


def external_references(schema: Any) -> list[str]:
    found = []
    pending = [schema]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            for name, value in item.items():
                if name in ("$ref", "$dynamicRef") and isinstance(value, str) and not value.startswith("#"):
                    found.append(value)
                pending.append(value)
        elif isinstance(item, list):
            pending.extend(item)
    return found


def read_records(stream: Traversable) -> list[Any]:
    """Read a JSON Lines stream as the protocol defines it."""
    data = stream.read_bytes()
    if not data:
        return []
    if not data.endswith(b"\n"):
        raise AssertionError(f"{stream.name}: the last record has no line feed")
    records = []
    for number, line in enumerate(data[:-1].split(b"\n"), start=1):
        if not line or b"\r" in line:
            raise AssertionError(f"{stream.name}:{number}: empty line or carriage return")
        records.append(parse(line))
    return records


class SchemaTest(unittest.TestCase):
    def test_published_schemas(self) -> None:
        names = sorted(entry.name for entry in (PROTOCOL / "schemas").iterdir())
        self.assertEqual(names, sorted(f"{name}-{VERSION}.schema.json" for name in SCHEMA_NAMES))

    def test_schemas_are_self_contained_draft_2020_12(self) -> None:
        for name in SCHEMA_NAMES:
            with self.subTest(name):
                schema = load_schema(name)
                self.assertEqual(schema["$schema"], DIALECT)
                self.assertEqual(schema["$id"], f"urn:opentlv:probe:schema:{name}:{VERSION}")
                self.assertEqual(external_references(schema), [])
                Draft202012Validator.check_schema(schema)


class TranscriptTest(unittest.TestCase):
    """Every example record is valid, and each transcript is a valid session."""

    def setUp(self) -> None:
        self.validators = {name: validator(name) for name in SCHEMA_NAMES}

    def assertValid(self, name: str, record: Any) -> None:
        errors = [error.message for error in self.validators[name].iter_errors(record)]
        self.assertEqual(errors, [], f"{name}: {record}")

    def test_published_transcripts(self) -> None:
        names = sorted(entry.name for entry in (PROTOCOL / "transcripts" / str(VERSION)).iterdir())
        expected = sorted(f"{name}.{stream}.jsonl" for name in TRANSCRIPTS for stream in ("stdin", "stdout"))
        self.assertEqual(names, expected)

    def test_transcripts(self) -> None:
        for name in TRANSCRIPTS:
            with self.subTest(name):
                directory = PROTOCOL / "transcripts" / str(VERSION)
                self.check_session(
                    read_records(directory / f"{name}.stdin.jsonl"),
                    read_records(directory / f"{name}.stdout.jsonl"),
                )

    def check_session(self, sent: list[Any], received: list[Any]) -> None:
        hello, requests = sent[0], sent[1:]
        handshake, responses = received[0], received[1:]
        self.assertValid("adapter-hello", hello)
        self.assertValid("adapter-handshake", handshake)
        self.assertIn(handshake["version"], hello["versions"])
        self.check_declaration(handshake)

        self.assertGreater(len(requests), 0)
        ids = [request["id"] for request in requests]
        self.assertEqual(len(set(ids)), len(ids), "request ids are unique in a session")
        self.assertEqual([response["id"] for response in responses], ids, "one response per request, in order")
        standards = {standard["ref"]: standard for standard in handshake["standards"]}
        limits = {limit["id"] for limit in handshake["limits"]["known"]}
        for request, response in zip(requests, responses):
            self.assertValid("adapter-request", request)
            self.assertValid("adapter-response", response)
            self.assertEqual(set(request) - {"type", "id"}, SUBJECT_MEMBERS)
            # Probe sends only requests that the declaration supports.
            standard = standards[request["standard"]["ref"]]
            self.assertIn(request["standard"]["rules"], standard["rules"])
            self.assertIn(request["request"], standard["requests"])
            self.assertTrue(Draft202012Validator(standard["configurations"]).is_valid(request["configuration"]))
            # The transcripts show declared limits by their declared ids.
            if "limit" in response:
                self.assertIn(response["limit"], limits)

    def check_declaration(self, handshake: Any) -> None:
        refs = [standard["ref"] for standard in handshake["standards"]]
        self.assertEqual(len(set(refs)), len(refs), "standard refs are distinct")
        limits = [limit["id"] for limit in handshake["limits"]["known"]]
        self.assertEqual(len(set(limits)), len(limits), "limit ids are distinct")
        for standard in handshake["standards"]:
            configurations = standard["configurations"]
            Draft202012Validator.check_schema(configurations if isinstance(configurations, dict) else {})
            self.assertEqual(external_references(configurations), [])


class RequestSchemaTest(unittest.TestCase):
    """A request can carry the subject and the request, and nothing else."""

    def setUp(self) -> None:
        self.validator = validator("adapter-request")
        self.request = {
            "type": "request",
            "id": "1",
            "standard": FIXED,
            "configuration": CONFIGURATION,
            "input": {"octets": ""},
            "request": SEQUENCE,
        }

    def test_valid(self) -> None:
        self.assertTrue(self.validator.is_valid(self.request))

    def test_no_oracle_or_identity_member(self) -> None:
        for member in ("expect", "case", "check", "key", "clauses", "requires", "informative", "digest"):
            with self.subTest(member):
                request = dict(self.request, **{member: "x"})
                self.assertFalse(self.validator.is_valid(request))
        for member in ("standard", "request"):
            with self.subTest(member):
                request = copy.deepcopy(self.request)
                request[member]["expect"] = "x"
                self.assertFalse(self.validator.is_valid(request))

    def test_every_subject_member_is_required(self) -> None:
        for member in SUBJECT_MEMBERS | {"type", "id"}:
            with self.subTest(member):
                request = dict(self.request)
                del request[member]
                self.assertFalse(self.validator.is_valid(request))

    def test_id(self) -> None:
        for value in ("a", "0", "r-1.2_3", "x" * 64):
            with self.subTest(value):
                self.assertTrue(self.validator.is_valid(dict(self.request, id=value)))
        for value in ("", "-1", "a b", "x" * 65, "a/b", 1):
            with self.subTest(value):
                self.assertFalse(self.validator.is_valid(dict(self.request, id=value)))


class ResponseSchemaTest(unittest.TestCase):
    def setUp(self) -> None:
        self.validator = validator("adapter-response")

    def response(self, **members: Any) -> dict[str, Any]:
        return {"type": "response", "id": "1", **members}

    def test_valid(self) -> None:
        valid = [
            self.response(status="completed", observation={"outcome": "accept", "elements": []}),
            self.response(status="completed", observation={"outcome": "reject"}),
            self.response(status="completed", observation={"outcome": "reject", "reason": "truncated.value"}),
            self.response(status="completed", observation={"outcome": "reject"}, native_code="-7", detail="bad"),
            self.response(status="unsupported", cause="configuration"),
            self.response(status="unsupported", cause="limit"),
            self.response(status="unsupported", cause="limit", limit="value-length", native_code="E2BIG"),
            self.response(status="bad-request"),
            self.response(status="bad-request", detail="unknown member tag.signed"),
        ]
        for record in valid:
            with self.subTest(record):
                self.assertTrue(self.validator.is_valid(record))

    def test_invalid(self) -> None:
        invalid = [
            self.response(status="completed"),
            self.response(status="completed", observation={"outcome": "accept", "reason": "truncated"}),
            self.response(status="completed", observation={"outcome": "reject", "elements": []}),
            self.response(status="completed", observation={"outcome": "reject", "reason": "Truncated"}),
            self.response(status="completed", observation={"outcome": "error"}),
            self.response(status="completed", observation={"outcome": "accept"}, cause="limit"),
            self.response(status="completed", observation={"outcome": "accept"}, verdict="pass"),
            self.response(status="unsupported"),
            self.response(status="unsupported", cause="crash"),
            self.response(status="unsupported", cause="configuration", limit="value-length"),
            self.response(status="unsupported", cause="limit", observation={"outcome": "reject"}),
            self.response(status="bad-request", cause="request"),
            self.response(status="timeout"),
            self.response(status="bad-request", detail="two\nlines"),
            self.response(status="bad-request", native_code=""),
            {"type": "response", "status": "bad-request"},
        ]
        for record in invalid:
            with self.subTest(record):
                self.assertFalse(self.validator.is_valid(record))


class HandshakeSchemaTest(unittest.TestCase):
    def setUp(self) -> None:
        self.validator = validator("adapter-handshake")
        self.handshake = {
            "type": "handshake",
            "version": 1,
            "adapter": {"name": "a", "version": "1"},
            "implementation": {"name": "b", "version": "2"},
            "standards": [
                {"ref": FIXED["ref"], "rules": ["flat"], "requests": [SEQUENCE], "configurations": True, "capabilities": []}
            ],
            "limits": {"complete": True, "known": []},
        }

    def test_valid(self) -> None:
        self.assertTrue(self.validator.is_valid(self.handshake))
        for limits in ({"complete": False, "known": []}, {"complete": True, "known": [{"id": "x", "description": "y"}]}):
            with self.subTest(limits):
                self.assertTrue(self.validator.is_valid(dict(self.handshake, limits=limits)))

    def test_limits_must_be_stated(self) -> None:
        # No known limits and missing information are distinct and explicit.
        handshake = dict(self.handshake)
        del handshake["limits"]
        self.assertFalse(self.validator.is_valid(handshake))
        self.assertFalse(self.validator.is_valid(dict(self.handshake, limits={"known": []})))

    def test_invalid_standards(self) -> None:
        standard = self.handshake["standards"][0]
        for change in (
            {"configurations": "all"},
            {"capabilities": ["view-first", "view-first"]},
            {"requests": []},
            {"rules": []},
            {"ref": "urn:opentlv:corpus:standard:fixed:01"},
            {"limits": []},
        ):
            with self.subTest(change):
                handshake = dict(self.handshake, standards=[dict(standard, **change)])
                self.assertFalse(self.validator.is_valid(handshake))
        self.assertFalse(self.validator.is_valid(dict(self.handshake, standards=[])))
        self.assertFalse(self.validator.is_valid(dict(self.handshake, version=2)))


if __name__ == "__main__":
    unittest.main()

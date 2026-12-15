# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Reading and writing the records of the adapter protocol, without a process."""

from __future__ import annotations

import copy
import dataclasses
import json
import unittest
from typing import Any

from helpers import SNAPSHOT

from opentlv_probe import Collection, ProtocolViolation, Request, ResponseStatus, load_snapshot, select
from opentlv_probe.adapter import (
    encode,
    hello_record,
    parse_handshake,
    parse_response,
    read_record,
    request_record,
    subject,
)

FIXED = "urn:opentlv:corpus:standard:fixed:1"
SEQUENCE = {"operation": "decode", "strictness": "strict", "view": "sequence"}
HANDSHAKE: dict[str, Any] = {
    "type": "handshake",
    "version": 1,
    "adapter": {"name": "a", "version": "1", "revision": "abc"},
    "implementation": {"name": "b", "version": "2"},
    "standards": [
        {
            "ref": FIXED,
            "rules": ["flat"],
            "requests": [SEQUENCE],
            "configurations": {"properties": {"tag": {"properties": {"width": {"enum": [1, 2]}}}}},
            "capabilities": ["view-first"],
        }
    ],
    "limits": {"complete": False, "known": [{"id": "value-length", "description": "Values up to 255 octets"}]},
}


def handshake(**members: Any) -> dict[str, Any]:
    return dict(copy.deepcopy(HANDSHAKE), **members)


def standard(**members: Any) -> dict[str, Any]:
    return dict(copy.deepcopy(HANDSHAKE["standards"][0]), **members)


class ReadRecordTest(unittest.TestCase):
    def test_record(self) -> None:
        self.assertEqual(read_record(b'{"type": "response"}'), {"type": "response"})

    def test_carriage_return_before_line_feed_is_ignored(self) -> None:
        self.assertEqual(read_record(b'{"type": "response"}\r'), {"type": "response"})

    def test_violations(self) -> None:
        cases = {
            b"": "empty line",
            b"\r": "empty line",
            b'{"a": 1,\r"b": 2}': "carriage return",
            b"\xef\xbb\xbf{}": "json.encoding",
            b"\xff{}": "json.encoding",
            b"[1]": "not a JSON object",
            b"null": "not a JSON object",
            b'{"a": 1, "a": 2}': "json.duplicate-member",
            b'{"a": 1.0}': "json.number",
            b'{"a": 9007199254740992}': "json.number",
            b'{"a": "\\ud800"}': "json.string",
            b"Loading library": "json.syntax",
            b'{"a": 1} {"b": 2}': "json.syntax",
        }
        for line, message in cases.items():
            with self.subTest(line), self.assertRaises(ProtocolViolation) as caught:
                read_record(line)
            self.assertIn(message, caught.exception.message)

    def test_long_line_is_excerpted(self) -> None:
        with self.assertRaises(ProtocolViolation) as caught:
            read_record(b"x" * 10000)
        self.assertLess(len(caught.exception.message), 400)


class WriteRecordTest(unittest.TestCase):
    def test_hello(self) -> None:
        self.assertEqual(hello_record(), {"type": "hello", "versions": [1]})

    def test_encode(self) -> None:
        data = encode({"type": "hello", "text": "é€"})
        self.assertEqual(data, '{"type":"hello","text":"é€"}\n'.encode())
        self.assertEqual(data.count(b"\n"), 1)


class HandshakeTest(unittest.TestCase):
    def test_valid(self) -> None:
        result = parse_handshake(handshake())
        self.assertEqual(result.version, 1)
        self.assertEqual((result.adapter.name, result.adapter.version, result.adapter.revision), ("a", "1", "abc"))
        self.assertIsNone(result.implementation.revision)
        self.assertFalse(result.limits.complete)
        self.assertEqual(result.limits.ids, {"value-length"})
        support = result.declaration.standard(FIXED)
        assert support is not None
        self.assertEqual(support.rules, {"flat"})
        self.assertEqual(support.requests, {Request("decode", "strict", "sequence")})
        self.assertEqual(support.capabilities, {"view-first"})
        self.assertTrue(support.supports_configuration({"tag": {"width": 2}}))
        self.assertFalse(support.supports_configuration({"tag": {"width": 4}}))
        self.assertEqual(result.record, handshake())

    def test_boolean_configurations(self) -> None:
        for value in (True, False):
            with self.subTest(value):
                support = parse_handshake(handshake(standards=[standard(configurations=value)])).declaration.standards[0]
                self.assertIs(support.supports_configuration({"tag": {"width": 4}}), value)

    def test_member_named_like_a_reference_is_not_a_reference(self) -> None:
        schema = {"properties": {"$ref": {"type": "string"}}}
        parse_handshake(handshake(standards=[standard(configurations=schema)]))

    def test_violations(self) -> None:
        second = standard(ref="urn:opentlv:corpus:standard:other:1")
        cases: dict[str, tuple[dict[str, Any], str]] = {
            "type": (handshake(type="response"), "expected a handshake, got 'response' record"),
            "untyped": ({"version": 1}, "got an untyped record"),
            "version not offered": (handshake(version=2), "version 2, which hello did not offer"),
            "boolean version": (handshake(version=True), "version True, which hello did not offer"),
            "missing limits": ({k: v for k, v in handshake().items() if k != "limits"}, "invalid handshake"),
            "unknown member": (handshake(verdict="pass"), "invalid handshake"),
            "repeated standard": (handshake(standards=[standard(), second, standard()]), f"repeats the standard {FIXED}"),
            "repeated limit": (
                handshake(limits={"complete": True, "known": [{"id": "x", "description": "y"}] * 2}),
                "repeats the limit x",
            ),
            "external reference": (
                handshake(standards=[standard(configurations={"$ref": "other.json"})]),
                "refers outside itself: other.json",
            ),
            "external dynamic reference": (
                handshake(standards=[standard(configurations={"$dynamicRef": "https://example.com/x"})]),
                "refers outside itself",
            ),
            "invalid schema": (
                handshake(standards=[standard(configurations={"minProperties": -1})]),
                f"the configuration schema of {FIXED} is invalid",
            ),
        }
        for name, (record, message) in cases.items():
            with self.subTest(name), self.assertRaises(ProtocolViolation) as caught:
                parse_handshake(record)
            self.assertIn(message, caught.exception.message)

    def test_offered_versions(self) -> None:
        with self.assertRaises(ProtocolViolation):
            parse_handshake(handshake(), offered=(2,))


class ResponseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.handshake = parse_handshake(handshake())

    def parse(self, **members: Any) -> Any:
        return parse_response({"type": "response", "id": "7", **members}, "7", self.handshake)

    def test_completed(self) -> None:
        observation = {"outcome": "reject", "reason": "truncated.value"}
        response = self.parse(status="completed", observation=observation, native_code="E1", detail="short")
        self.assertEqual(response.status, ResponseStatus.COMPLETED)
        self.assertEqual(response.observation, observation)
        self.assertEqual((response.native_code, response.detail), ("E1", "short"))
        self.assertIsNone(response.cause)
        self.assertFalse(response.undeclared_limit or response.conflict)

    def test_unsupported(self) -> None:
        declared = self.parse(status="unsupported", cause="limit", limit="value-length")
        self.assertEqual((declared.cause, declared.limit), ("limit", "value-length"))
        self.assertFalse(declared.undeclared_limit or declared.conflict)
        undeclared = self.parse(status="unsupported", cause="limit")
        self.assertTrue(undeclared.undeclared_limit)
        self.assertFalse(undeclared.conflict)
        for cause in ("standard", "configuration", "request"):
            with self.subTest(cause):
                conflict = self.parse(status="unsupported", cause=cause)
                self.assertTrue(conflict.conflict)
                self.assertFalse(conflict.undeclared_limit)

    def test_bad_request(self) -> None:
        response = self.parse(status="bad-request")
        self.assertEqual(response.status, ResponseStatus.BAD_REQUEST)
        self.assertIsNone(response.observation)

    def test_violations(self) -> None:
        cases: dict[str, tuple[dict[str, Any], str]] = {
            "type": ({"type": "handshake", "id": "7"}, "expected a response, got 'handshake' record"),
            "verdict": (
                {"type": "response", "id": "7", "status": "completed", "observation": {"outcome": "accept"}, "verdict": "pass"},
                "invalid response",
            ),
            "status": ({"type": "response", "id": "7", "status": "timeout"}, "invalid response"),
            "other request": ({"type": "response", "id": "8", "status": "bad-request"}, "answers request '8', not the outstanding '7'"),
            "undeclared limit": (
                {"type": "response", "id": "7", "status": "unsupported", "cause": "limit", "limit": "depth"},
                "names the undeclared limit 'depth'",
            ),
        }
        for name, (record, message) in cases.items():
            with self.subTest(name), self.assertRaises(ProtocolViolation) as caught:
                parse_response(record, "7", self.handshake)
            self.assertIn(message, caught.exception.message)


class RequestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshot = load_snapshot(SNAPSHOT, Collection.EXAMPLE)
        cls.check = select(cls.snapshot).checks[0]
        cls.case = cls.snapshot.cases[cls.check.case_id]

    def test_request_has_only_the_subject_and_an_id(self) -> None:
        record = request_record("r-1", self.case, self.check)
        normative = self.case.document["normative"]
        assert isinstance(normative, dict)
        self.assertEqual(
            record,
            {
                "type": "request",
                "id": "r-1",
                "standard": normative["standard"],
                "configuration": normative["configuration"],
                "input": normative["input"],
                "request": SEQUENCE,
            },
        )
        self.assertEqual(subject(self.case, self.check), {k: v for k, v in record.items() if k not in ("type", "id")})
        self.assertNotIn("expect", json.dumps(record))

    def test_invalid_request_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            request_record("not an id", self.case, self.check)

    def test_unknown_assertion_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            subject(self.case, dataclasses.replace(self.check, key="x"))


if __name__ == "__main__":
    unittest.main()

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Strict JSON reading, step 1 of the definition digest."""

from __future__ import annotations

import unittest

from opentlv_probe.strictjson import StrictJsonError, parse


class StrictJsonTest(unittest.TestCase):
    def assert_rejected(self, data: bytes, code: str) -> None:
        with self.assertRaises(StrictJsonError) as context:
            parse(data)
        self.assertEqual(context.exception.code, code, context.exception.message)

    def test_accepts_the_permitted_subset(self) -> None:
        value = parse(b'{"a": [1, -2, "x", true, false, null, {}], "b": "\\u00e9\xc3\xa9"}')
        self.assertEqual(value, {"a": [1, -2, "x", True, False, None, {}], "b": "\u00e9\u00e9"})

    def test_accepts_the_integer_limits(self) -> None:
        self.assertEqual(parse(b"[9007199254740991, -9007199254740991, 0]"), [2**53 - 1, -(2**53 - 1), 0])

    def test_accepts_an_escaped_surrogate_pair(self) -> None:
        self.assertEqual(parse(b'"\\ud834\\udd1e"'), "\U0001d11e")

    def test_rejects_a_byte_order_mark(self) -> None:
        self.assert_rejected(b"\xef\xbb\xbf{}", "json.encoding")

    def test_rejects_invalid_utf8(self) -> None:
        self.assert_rejected(b'"\xff"', "json.encoding")
        self.assert_rejected(b'"\xed\xa0\x80"', "json.encoding")

    def test_rejects_duplicate_member_names(self) -> None:
        self.assert_rejected(b'{"a": 1, "a": 1}', "json.duplicate-member")
        self.assert_rejected(b'{"a": [{"b": 1, "b": 2}]}', "json.duplicate-member")

    def test_rejects_fractions_and_exponents(self) -> None:
        for text in (b"1.0", b"2.5", b"1e2", b"1E2", b"-0.0", b"0e0"):
            with self.subTest(text=text):
                self.assert_rejected(text, "json.number")

    def test_rejects_non_finite_numbers(self) -> None:
        for text in (b"NaN", b"Infinity", b"-Infinity", b"[NaN]"):
            with self.subTest(text=text):
                self.assert_rejected(text, "json.number")

    def test_rejects_integers_outside_the_range(self) -> None:
        for text in (b"9007199254740992", b"-9007199254740992", b"1" * 5000):
            with self.subTest(text=text[:20]):
                self.assert_rejected(text, "json.number")

    def test_rejects_negative_zero(self) -> None:
        self.assert_rejected(b"-0", "json.number")

    def test_rejects_lone_surrogates(self) -> None:
        self.assert_rejected(b'"\\ud800"', "json.string")
        self.assert_rejected(b'["a", "\\udd1e"]', "json.string")
        self.assert_rejected(b'{"\\ud800": 1}', "json.string")

    def test_rejects_invalid_syntax(self) -> None:
        for text in (b"", b"{", b'{"a": 1,}', b"[1] [2]", b"'a'", b'"\x01"', b"01"):
            with self.subTest(text=text):
                self.assert_rejected(text, "json.syntax")

    def test_rejects_excessive_nesting(self) -> None:
        self.assert_rejected(b"[" * 100000 + b"]" * 100000, "json.syntax")


if __name__ == "__main__":
    unittest.main()

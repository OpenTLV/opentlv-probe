# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Strict reading of Corpus JSON documents.

The universal test case contract permits only a lossless subset of JSON:
UTF-8 text without a byte order mark, unique member names, integers within
-(2^53 - 1) through 2^53 - 1 written without a fraction, an exponent, or a
minus sign on zero, and strings of Unicode scalar values. This module reads
a document and rejects everything outside that subset, so that every value
it returns has exactly one canonical form.
"""

from __future__ import annotations

import json
from typing import NoReturn, TypeAlias

JsonValue: TypeAlias = "dict[str, JsonValue] | list[JsonValue] | str | int | bool | None"

MAX_SAFE_INTEGER = 2**53 - 1
"""The largest integer magnitude that the contract permits."""

_UTF8_BOM = b"\xef\xbb\xbf"


class StrictJsonError(ValueError):
    """A document is outside the JSON subset that the contract permits.

    `code` is a stable identifier of the violated rule: `json.encoding`,
    `json.syntax`, `json.duplicate-member`, `json.number`, or `json.string`.
    `position` is the line and column of a syntax error, counted from 1, and
    `member` the name of a duplicate member, where they are known. `message`
    contains both.
    """

    def __init__(
        self, code: str, message: str, *, position: tuple[int, int] | None = None, member: str | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.position = position
        self.member = member


def _reject_float(text: str) -> NoReturn:
    raise StrictJsonError("json.number", f"number {text} has a fraction or an exponent")


def _reject_constant(text: str) -> NoReturn:
    raise StrictJsonError("json.number", f"{text} is not a JSON number")


def _parse_int(text: str) -> int:
    if text == "-0":
        raise StrictJsonError("json.number", "zero is written with a minus sign")
    try:
        value = int(text)
    except ValueError:
        # CPython refuses to convert integers with thousands of digits.
        raise StrictJsonError("json.number", "integer is outside the permitted range") from None
    if not -MAX_SAFE_INTEGER <= value <= MAX_SAFE_INTEGER:
        raise StrictJsonError("json.number", f"integer {text} is outside the permitted range")
    return value


def _object(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {}
    for name, value in pairs:
        if name in result:
            raise StrictJsonError("json.duplicate-member", f"duplicate member name {name!r}", member=name)
        result[name] = value
    return result


def _is_scalar_string(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _check_strings(value: JsonValue) -> None:
    pending: list[JsonValue] = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            if not _is_scalar_string(item):
                raise StrictJsonError("json.string", "string contains a lone surrogate")
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, dict):
            for name, member in item.items():
                if not _is_scalar_string(name):
                    raise StrictJsonError("json.string", "member name contains a lone surrogate")
                pending.append(member)


def parse(data: bytes) -> JsonValue:
    """Parse one document under the contract's strict JSON rules.

    Raises `StrictJsonError` when the document is not UTF-8 without a byte
    order mark, is not JSON, or uses a value that the contract forbids.
    """
    if data.startswith(_UTF8_BOM):
        raise StrictJsonError("json.encoding", "document starts with a byte order mark")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise StrictJsonError("json.encoding", f"document is not UTF-8: {error.reason}") from None
    try:
        value: JsonValue = json.loads(
            text,
            object_pairs_hook=_object,
            parse_float=_reject_float,
            parse_int=_parse_int,
            parse_constant=_reject_constant,
        )
    except StrictJsonError:
        raise
    except json.JSONDecodeError as error:
        raise StrictJsonError(
            "json.syntax",
            f"{error.msg} at line {error.lineno} column {error.colno}",
            position=(error.lineno, error.colno),
        ) from None
    except RecursionError:
        raise StrictJsonError("json.syntax", "document is nested too deeply") from None
    _check_strings(value)
    return value

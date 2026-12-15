# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Canonical JSON and the definition digest.

The canonical form follows the JSON Canonicalization Scheme of RFC 8785 for
the values that a strictly read Corpus document can contain: objects,
arrays, strings, integers within the safe range, booleans, and null. Object
members are sorted by the UTF-16 code units of their names, strings are
escaped minimally, and no insignificant whitespace is written. The contract
permits no fractions or exponents, so the RFC 8785 serialization of
non-integral numbers is not needed and such numbers are refused.

The definition digest is the SHA-256 hash of the UTF-8 canonical form of
the object with exactly the members `schema`, `id`, and `normative`, as the
universal test case contract defines it.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping

from .strictjson import MAX_SAFE_INTEGER, JsonValue, parse

DIGEST_PREFIX = "sha256:"
DEFINITION_MEMBERS = ("schema", "id", "normative")

_SHORT_ESCAPES = {
    0x08: "\\b",
    0x09: "\\t",
    0x0A: "\\n",
    0x0C: "\\f",
    0x0D: "\\r",
    0x22: '\\"',
    0x5C: "\\\\",
}


def _string(text: str) -> str:
    parts = ['"']
    for character in text:
        code = ord(character)
        escape = _SHORT_ESCAPES.get(code)
        if escape is not None:
            parts.append(escape)
        elif code < 0x20:
            parts.append(f"\\u{code:04x}")
        else:
            parts.append(character)
    parts.append('"')
    return "".join(parts)


def _utf16_key(name: str) -> bytes:
    # Big-endian UTF-16 bytes compare in the same order as their code units.
    return name.encode("utf-16-be")


def _write(value: object, parts: list[str]) -> None:
    if value is None:
        parts.append("null")
    elif value is True:
        parts.append("true")
    elif value is False:
        parts.append("false")
    elif isinstance(value, int):
        if not -MAX_SAFE_INTEGER <= value <= MAX_SAFE_INTEGER:
            raise ValueError(f"integer {value} is outside the permitted range")
        parts.append(str(value))
    elif isinstance(value, str):
        parts.append(_string(value))
    elif isinstance(value, list | tuple):
        parts.append("[")
        for index, item in enumerate(value):
            if index:
                parts.append(",")
            _write(item, parts)
        parts.append("]")
    elif isinstance(value, Mapping):
        parts.append("{")
        for index, name in enumerate(sorted(value, key=_utf16_key)):
            if not isinstance(name, str):
                raise TypeError(f"member name {name!r} is not a string")
            if index:
                parts.append(",")
            parts.append(_string(name))
            parts.append(":")
            _write(value[name], parts)
        parts.append("}")
    else:
        raise TypeError(f"{type(value).__name__} has no canonical JSON form")


def canonicalize(value: JsonValue) -> str:
    """Return the canonical JSON text of a strictly read value."""
    parts: list[str] = []
    _write(value, parts)
    return "".join(parts)


def definition_digest(document: Mapping[str, JsonValue]) -> str:
    """Return the definition digest of a parsed case document.

    Raises `ValueError` when a member that the digest covers is missing.
    """
    missing = [name for name in DEFINITION_MEMBERS if name not in document]
    if missing:
        raise ValueError(f"case has no member {', '.join(missing)}")
    definition = {name: document[name] for name in DEFINITION_MEMBERS}
    octets = canonicalize(definition).encode("utf-8")
    return DIGEST_PREFIX + hashlib.sha256(octets).hexdigest()


def file_digest(data: bytes) -> str:
    """Parse a case file strictly and return its definition digest.

    Raises `StrictJsonError` for a document that step 1 of the digest
    rejects, and `ValueError` when the document is not an object with the
    members that the digest covers.
    """
    document = parse(data)
    if not isinstance(document, dict):
        raise ValueError("case document is not a JSON object")
    return definition_digest(document)

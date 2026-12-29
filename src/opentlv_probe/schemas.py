# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline resolution and application of the snapshot's JSON Schemas.

A schema identity `urn:opentlv:corpus:schema:<name>` resolves to
the file `schemas/<name>.schema.json` of the same snapshot, whose
`$id` must be the identity. Schemas use JSON Schema Draft 2020-12 and must
be self-contained: a reference that leaves the schema is refused, so
validation never reads another file or the network. Schema files are read
only inside the snapshot boundary that `paths` defines.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError as JsonSchemaError
from jsonschema.exceptions import best_match
from referencing import Registry
from referencing.exceptions import Unresolvable

from .paths import OutsideSnapshot, snapshot_path
from .strictjson import JsonValue, StrictJsonError, parse

DIALECT = "https://json-schema.org/draft/2020-12/schema"

_IDENTITY = re.compile(r"urn:opentlv:corpus:schema:([a-z]+)", re.ASCII)
_REFERENCE_KEYWORDS = ("$ref", "$dynamicRef")
_MESSAGE_LIMIT = 240


class SchemaUnavailable(Exception):
    """A schema identity cannot be resolved to a usable schema."""

    def __init__(self, path: str, code: str, message: str) -> None:
        super().__init__(message)
        self.path = path
        self.code = code
        self.message = message


def schema_path(identity: str) -> str | None:
    """Return the snapshot-relative file of a schema identity, if well formed."""
    match = _IDENTITY.fullmatch(identity)
    if match is None:
        return None
    return f"schemas/{match.group(1)}.schema.json"


def external_reference(schema: JsonValue) -> str | None:
    pending = [schema]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            for name, value in item.items():
                if name in _REFERENCE_KEYWORDS and isinstance(value, str) and not value.startswith("#"):
                    return value
                pending.append(value)
        elif isinstance(item, list):
            pending.extend(item)
    return None


def shorten(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= _MESSAGE_LIMIT:
        return text
    return text[: _MESSAGE_LIMIT - 3] + "..."


class SchemaStore:
    """Resolves schema identities to validators from one snapshot."""

    def __init__(self, root: Path, read: Callable[[str], bytes] | None = None) -> None:
        self._read = read or (lambda path: snapshot_path(root, path).read_bytes())
        self._validators: dict[str, Draft202012Validator] = {}

    def validator(self, identity: str) -> Draft202012Validator:
        """Return the validator of a schema identity.

        Raises `SchemaUnavailable` when the identity is malformed, the file
        is missing or invalid, or the schema is not a self-contained Draft
        2020-12 schema with that `$id`.
        """
        cached = self._validators.get(identity)
        if cached is not None:
            return cached
        relative = schema_path(identity)
        if relative is None:
            raise SchemaUnavailable("schemas", "schema.identity", f"malformed schema identity {identity!r}")
        try:
            data = self._read(relative)
        except FileNotFoundError:
            raise SchemaUnavailable(relative, "schema.missing", f"no schema file for {identity}") from None
        except OutsideSnapshot as error:
            raise SchemaUnavailable(relative, error.code, error.message) from None
        except OSError as error:
            raise SchemaUnavailable(relative, "schema.missing", f"cannot read schema: {error.strerror}") from None
        try:
            schema = parse(data)
        except StrictJsonError as error:
            raise SchemaUnavailable(relative, error.code, error.message) from None
        if not isinstance(schema, dict):
            raise SchemaUnavailable(relative, "schema.invalid", "schema is not a JSON object")
        if schema.get("$id") != identity:
            raise SchemaUnavailable(relative, "schema.identity", f"expected {identity}, found {schema.get('$id')!r}. Use a complete release-scoped snapshot.")
        if schema.get("$schema") != DIALECT:
            raise SchemaUnavailable(relative, "schema.dialect", "schema does not use JSON Schema Draft 2020-12")
        external = external_reference(schema)
        if external is not None:
            raise SchemaUnavailable(relative, "schema.reference", f"schema refers outside itself: {external}")
        try:
            Draft202012Validator.check_schema(schema)
        except JsonSchemaError as error:
            raise SchemaUnavailable(relative, "schema.invalid", shorten(error.message)) from None
        validator = Draft202012Validator(
            schema,
            registry=Registry(),
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
        self._validators[identity] = validator
        return validator

    def first_error(self, identity: str, document: JsonValue) -> str | None:
        """Validate a document and describe its most relevant error, if any.

        Raises `SchemaUnavailable` as `validator` does, and when a reference
        cannot be resolved during validation.
        """
        validator = self.validator(identity)
        try:
            error = best_match(validator.iter_errors(document))
        except Unresolvable as error:
            relative = schema_path(identity) or "schemas"
            raise SchemaUnavailable(relative, "schema.reference", f"unresolvable reference: {error}") from None
        if error is None:
            return None
        pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
        return f"{pointer}: {shorten(error.message)}"

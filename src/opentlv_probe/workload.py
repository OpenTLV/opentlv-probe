# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline reading of a measured workload, and what all companion artifacts share.

`read_workload` takes the bytes of a workload document and decides whether
it is valid. `docs/workload.md` specifies the rules, their order, and their
codes. Reading needs no adapter, profiler, sensor, or network connection,
and never changes or repairs a document.

Every companion artifact has a whole workload, so `read_document` and
`workload_contradiction` also serve the artifacts that contain one, and
`read_document` also serves the execution plan. The documents are not trusted: their size is limited, and diagnostics escape
their text as the report reader does.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from importlib.resources.abc import Traversable
from typing import Any, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from jsonschema.validators import extend
from referencing import Registry

from .canonical import DIGEST_PREFIX, canonicalize
from .reader import Diagnostic, escape, json_diagnostic, json_text, pointer
from .schemas import shorten
from .strictjson import StrictJsonError, parse

WORKLOAD_SCHEMA = "urn:opentlv:probe:schema:workload:1"
"""The schema identity of the workload that Probe reads."""

DOCUMENT_LIMIT = 16 * 1024 * 1024
"""The largest companion artifact or execution plan in bytes that Probe reads."""

_SCHEMAS = files("opentlv_probe") / "companion" / "schemas"


@dataclass(frozen=True, slots=True)
class SavedDocument:
    """What the reader found in the bytes of a companion artifact.

    `size` and `sha256` describe the bytes, so they identify the evidence.
    Exactly one of `document` and `diagnostic` is present: the document when
    it is valid, which must be treated as read-only, or else the first rule
    that it breaks.
    """

    size: int
    sha256: str
    document: dict[str, Any] | None = None
    diagnostic: Diagnostic | None = None


def _pattern(validator: Any, pattern: str, instance: Any, schema: Any) -> Iterator[ValidationError]:
    # In Python, `$` also matches before a line feed at the end, which the contract does not permit.
    if isinstance(instance, str) and re.search(re.sub(r"\$$", r"\\Z", pattern), instance) is None:
        yield ValidationError(f"{instance!r} does not match {pattern!r}")


def _items(validator: Any, items: Any, instance: Any, schema: Any) -> Iterator[ValidationError]:
    # An array that is too long is refused as a whole. Its items could otherwise take minutes.
    if isinstance(instance, list) and len(instance) <= schema.get("maxItems", len(instance)):
        yield from Draft202012Validator.VALIDATORS["items"](validator, items, instance, schema)


_Validator = extend(Draft202012Validator, {"pattern": _pattern, "items": _items})


def _place(error: ValidationError) -> tuple[int, tuple[str | int, ...], str]:
    """Return the key that orders violations: the deepest value first, and then by its path.

    The location is part of the contract, so it does not depend on how a
    version of the validator ranks violations.
    """
    path = tuple(error.absolute_path)
    return -len(path), path, str(error.validator)


@lru_cache(maxsize=None)
def _validator(identity: str, schemas: Traversable) -> Any:
    name, version = identity.split(":")[-2:]
    schema = parse((schemas / f"{name}-{version}.schema.json").read_bytes())
    return _Validator(schema, registry=Registry())


def read_document(
    data: bytes,
    identity: str,
    prefix: str,
    contradiction: Callable[[dict[str, Any]], Diagnostic | None],
    schemas: Traversable = _SCHEMAS,
) -> SavedDocument:
    """Validate the bytes of an artifact with the schema `identity` in the directory `schemas`.

    The codes of the artifact begin with `prefix`. `contradiction` returns
    the first broken rule of a document that is valid against its schema.
    """
    try:
        found = _read(data, identity, prefix, contradiction, schemas)
    except RecursionError:
        # A document can pass the parser close to its limit and exceed it here.
        found = Diagnostic("json.syntax", "document is nested too deeply")
    sha256 = hashlib.sha256(data).hexdigest()
    if isinstance(found, Diagnostic):
        return SavedDocument(len(data), sha256, diagnostic=found)
    return SavedDocument(len(data), sha256, found)


def _read(
    data: bytes,
    identity: str,
    prefix: str,
    contradiction: Callable[[dict[str, Any]], Diagnostic | None],
    schemas: Traversable,
) -> dict[str, Any] | Diagnostic:
    if len(data) > DOCUMENT_LIMIT:
        message = f"the document has {len(data)} bytes, and Probe reads at most {DOCUMENT_LIMIT}"
        return Diagnostic(f"{prefix}.size", message, pointer(()))
    try:
        value = parse(data)
    except StrictJsonError as error:
        return json_diagnostic(error, f"a {prefix}")
    if not isinstance(value, dict) or "schema" not in value:
        message = "the document is not an object with a schema identity in its member schema"
        return Diagnostic(f"{prefix}.unsupported", message, pointer(()))
    if value["schema"] != identity:
        message = f"unsupported schema identity {shorten(json_text(value['schema']))}"
        return Diagnostic(f"{prefix}.unsupported", message, "/schema")
    error = min(_validator(identity, schemas).iter_errors(value), key=_place, default=None)
    if error is not None:
        return Diagnostic(f"{prefix}.invalid", escape(shorten(error.message)), pointer(tuple(error.absolute_path)))
    document = cast(dict[str, Any], value)
    return contradiction(document) or document


# Workload --------------------------------------------------------------------


def workload_digest(workload: dict[str, Any]) -> str:
    """Return the identity of a workload, which covers its schema and definition."""
    covered = canonicalize({name: workload[name] for name in ("schema", "definition")})
    return DIGEST_PREFIX + hashlib.sha256(covered.encode("utf-8")).hexdigest()


def workload_contradiction(workload: dict[str, Any], at: str = "") -> Diagnostic | None:
    """Return the first contradiction in a workload that is valid against its schema.

    `at` is the JSON Pointer of the workload in its document.
    """
    definition = workload["definition"]
    inputs, repetitions = definition["inputs"], definition["repetitions"]
    required = {
        "operations": len(inputs) * repetitions,
        "bytes": sum(item["bytes"] for item in inputs) * repetitions,
    }
    for name, number in required.items():
        if definition[name] != number:
            message = f"{definition[name]} is not {number}, which the inputs and repetitions give"
            return Diagnostic("workload.count", message, f"{at}/definition/{name}")
    digest = workload_digest(workload)
    if workload["digest"] != digest:
        return Diagnostic("workload.digest", f"the definition has the digest {digest}", f"{at}/digest")
    return None


def read_workload(data: bytes) -> SavedDocument:
    """Validate the bytes of a workload document, in the order of `docs/workload.md`."""
    return read_document(data, WORKLOAD_SCHEMA, "workload", workload_contradiction)

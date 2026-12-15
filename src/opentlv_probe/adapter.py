# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The records of the adapter protocol, as Probe writes and reads them.

This module turns protocol records into typed values and back, without
running a process: it builds the hello and request records, and it reads
and validates the handshake and response records that an adapter writes.
`docs/adapter-protocol.md` specifies the protocol, and the JSON Schemas in
`protocol/schemas/` are part of the package.

A request carries only the four members that the Corpus consumer contract
permits, copied from the case and the assertion, and an opaque ID. Every
record that an adapter writes must be a strict JSON object, valid against
the schema of its type, and expected at its point of the session; any
other line raises `ProtocolViolation`.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import lru_cache
from importlib.resources import files

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, best_match
from referencing import Registry

from .model import Case, Check, Request
from .schemas import external_reference, shorten
from .strictjson import JsonValue, StrictJsonError, parse
from .support import StandardSupport, SupportDeclaration

PROTOCOL_VERSIONS: tuple[int, ...] = (1,)
"""The protocol versions that Probe supports and offers in hello."""

_SCHEMAS = files("opentlv_probe") / "protocol" / "schemas"
_EXCERPT = 60


class ProtocolViolation(Exception):
    """A line or record that the adapter wrote violates the protocol."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@lru_cache(maxsize=None)
def _validator(name: str) -> Draft202012Validator:
    schema = parse((_SCHEMAS / f"{name}.schema.json").read_bytes())
    return Draft202012Validator(schema, registry=Registry(), format_checker=Draft202012Validator.FORMAT_CHECKER)


def _first_error(name: str, record: JsonValue) -> str | None:
    error = best_match(_validator(name).iter_errors(record))
    if error is None:
        return None
    pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
    return f"{pointer}: {shorten(error.message)}"


def _excerpt(line: bytes) -> str:
    if len(line) <= _EXCERPT:
        return repr(line)
    return repr(line[:_EXCERPT]) + "..."


def encode(record: dict[str, JsonValue]) -> bytes:
    """Return a record as one line of UTF-8 JSON that ends with a line feed."""
    text = json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return text.encode("utf-8") + b"\n"


def hello_record() -> dict[str, JsonValue]:
    """Return the hello record, which offers every supported version."""
    return {"type": "hello", "versions": list(PROTOCOL_VERSIONS)}


def read_record(line: bytes) -> dict[str, JsonValue]:
    """Read one line of standard output, given without its line feed.

    One carriage return before the line feed is ignored. Raises
    `ProtocolViolation` when the line is not one strict JSON object.
    """
    if line.endswith(b"\r"):
        line = line[:-1]
    if not line:
        raise ProtocolViolation("standard output has an empty line")
    if b"\r" in line:
        raise ProtocolViolation(f"a line on standard output contains a carriage return: {_excerpt(line)}")
    try:
        value = parse(line)
    except StrictJsonError as error:
        raise ProtocolViolation(f"not a strict JSON record ({error.code}: {error.message}): {_excerpt(line)}") from None
    if not isinstance(value, dict):
        raise ProtocolViolation(f"the record is not a JSON object: {_excerpt(line)}")
    return value


def _type(record: dict[str, JsonValue]) -> str:
    kind = record.get("type")
    return repr(kind) if isinstance(kind, str) else "an untyped"


@dataclass(frozen=True, slots=True)
class Identity:
    """The name, version, and optional exact revision of a program."""

    name: str
    version: str
    revision: str | None = None


@dataclass(frozen=True, slots=True)
class Limit:
    """A known implementation limit."""

    id: str
    description: str


@dataclass(frozen=True, slots=True)
class Limits:
    """The known implementation limits and whether the list is complete."""

    complete: bool
    known: tuple[Limit, ...] = ()

    @property
    def ids(self) -> frozenset[str]:
        """The IDs of the known limits."""
        return frozenset(limit.id for limit in self.known)


@dataclass(frozen=True, slots=True)
class Handshake:
    """A valid handshake: the selected version and the adapter's declaration.

    `record` is the handshake record as the adapter wrote it. Treat it as
    read-only.
    """

    version: int
    adapter: Identity
    implementation: Identity
    declaration: SupportDeclaration
    limits: Limits
    record: dict[str, JsonValue] = field(compare=False, repr=False)


def _identity(value: JsonValue) -> Identity:
    assert isinstance(value, dict)
    revision = value.get("revision")
    return Identity(str(value["name"]), str(value["version"]), None if revision is None else str(revision))


def _duplicates(values: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    repeated: set[str] = set()
    for value in values:
        if value in seen:
            repeated.add(value)
        seen.add(value)
    return sorted(repeated)


def _configurations(ref: str, schema: JsonValue) -> None:
    if isinstance(schema, bool):
        return
    reference = external_reference(schema)
    if reference is not None:
        raise ProtocolViolation(f"the configuration schema of {ref} refers outside itself: {reference}")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as error:
        raise ProtocolViolation(f"the configuration schema of {ref} is invalid: {shorten(error.message)}") from None


def parse_handshake(record: dict[str, JsonValue], offered: Sequence[int] = PROTOCOL_VERSIONS) -> Handshake:
    """Validate the first record of a session as a handshake.

    `offered` lists the versions that the hello record offered. Raises
    `ProtocolViolation` when the record is not a valid handshake of an
    offered version, repeats a standard ref or limit ID, or declares an
    invalid or external configuration schema.
    """
    if record.get("type") != "handshake":
        raise ProtocolViolation(f"expected a handshake, got {_type(record)} record")
    version = record.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version not in offered:
        raise ProtocolViolation(f"the handshake selects version {version!r}, which hello did not offer")
    error = _first_error(f"adapter-handshake-{version}", record)
    if error is not None:
        raise ProtocolViolation(f"invalid handshake: {error}")

    standards = record["standards"]
    limits = record["limits"]
    assert isinstance(standards, list) and isinstance(limits, dict)
    known = limits["known"]
    assert isinstance(known, list)
    refs = [str(standard["ref"]) for standard in standards if isinstance(standard, dict)]
    repeated = _duplicates(refs)
    if repeated:
        raise ProtocolViolation(f"the handshake repeats the standard {', '.join(repeated)}")
    ids = [str(limit["id"]) for limit in known if isinstance(limit, dict)]
    repeated = _duplicates(ids)
    if repeated:
        raise ProtocolViolation(f"the handshake repeats the limit {', '.join(repeated)}")

    supports = []
    for standard in standards:
        assert isinstance(standard, dict)
        ref = str(standard["ref"])
        _configurations(ref, standard["configurations"])
        rules, requests, capabilities = standard["rules"], standard["requests"], standard["capabilities"]
        assert isinstance(rules, list) and isinstance(requests, list) and isinstance(capabilities, list)
        supports.append(
            StandardSupport(
                ref=ref,
                rules=frozenset(str(rule) for rule in rules),
                requests=frozenset(
                    Request(str(item["operation"]), str(item["strictness"]), str(item["view"]))
                    for item in requests
                    if isinstance(item, dict)
                ),
                capabilities=frozenset(str(capability) for capability in capabilities),
                configurations=standard["configurations"],
            )
        )
    return Handshake(
        version=version,
        adapter=_identity(record["adapter"]),
        implementation=_identity(record["implementation"]),
        declaration=SupportDeclaration(tuple(supports)),
        limits=Limits(
            bool(limits["complete"]),
            tuple(Limit(str(limit["id"]), str(limit["description"])) for limit in known if isinstance(limit, dict)),
        ),
        record=record,
    )


def subject(case: Case, check: Check) -> dict[str, JsonValue]:
    """Return the members of a request that come from a case and a check.

    They are `standard`, `configuration`, and `input` of the case's
    normative part and the `request` of the check's assertion, unchanged.
    Nothing else of the case reaches the adapter.
    """
    normative = case.document["normative"]
    assert isinstance(normative, dict)
    assertions = normative["assertions"]
    assert isinstance(assertions, list)
    for assertion in assertions:
        if isinstance(assertion, dict) and assertion.get("key") == check.key:
            return {
                "standard": normative["standard"],
                "configuration": normative["configuration"],
                "input": normative["input"],
                "request": assertion["request"],
            }
    raise ValueError(f"case {case.case_id} has no assertion {check.key}")


def request_record(request_id: str, case: Case, check: Check) -> dict[str, JsonValue]:
    """Return the request record of a check with an opaque request ID.

    Raises `ValueError` when the record would not be valid against the
    request schema, so that an invalid request is never sent.
    """
    record: dict[str, JsonValue] = {"type": "request", "id": request_id, **subject(case, check)}
    error = _first_error("adapter-request-1", record)
    if error is not None:
        raise ValueError(f"the request for {check.check_id} is invalid: {error}")
    return record


class ResponseStatus(StrEnum):
    """The form of a response."""

    COMPLETED = "completed"
    UNSUPPORTED = "unsupported"
    BAD_REQUEST = "bad-request"


@dataclass(frozen=True, slots=True)
class Response:
    """A valid response to the outstanding request.

    `observation` is present when the implementation completed the
    request, and `cause` and `limit` when it is unsupported. `detail` and
    `native_code` are diagnostics, never used for a decision. `record` is
    the response as the adapter wrote it; treat both as read-only.
    """

    status: ResponseStatus
    observation: dict[str, JsonValue] | None = None
    cause: str | None = None
    limit: str | None = None
    detail: str | None = None
    native_code: str | None = None
    record: dict[str, JsonValue] = field(default_factory=dict, compare=False, repr=False)

    @property
    def undeclared_limit(self) -> bool:
        """Whether the input exceeds a limit that the handshake does not declare."""
        return self.status is ResponseStatus.UNSUPPORTED and self.cause == "limit" and self.limit is None

    @property
    def conflict(self) -> bool:
        """Whether the response contradicts the declaration.

        Probe sends only requests that the declaration supports, so an
        unsupported standard, configuration, or request is a conflict.
        """
        return self.status is ResponseStatus.UNSUPPORTED and self.cause != "limit"


def _optional(record: dict[str, JsonValue], name: str) -> str | None:
    value = record.get(name)
    return None if value is None else str(value)


def parse_response(record: dict[str, JsonValue], request_id: str, handshake: Handshake) -> Response:
    """Validate a record as the response to the outstanding request.

    Raises `ProtocolViolation` when the record is not a valid response,
    answers another request, or names a limit that the handshake does not
    declare.
    """
    if record.get("type") != "response":
        raise ProtocolViolation(f"expected a response, got {_type(record)} record")
    error = _first_error(f"adapter-response-{handshake.version}", record)
    if error is not None:
        raise ProtocolViolation(f"invalid response: {error}")
    if record["id"] != request_id:
        raise ProtocolViolation(f"the response answers request {record['id']!r}, not the outstanding {request_id!r}")
    limit = _optional(record, "limit")
    if limit is not None and limit not in handshake.limits.ids:
        raise ProtocolViolation(f"the response names the undeclared limit {limit!r}")
    observation = record.get("observation")
    return Response(
        status=ResponseStatus(str(record["status"])),
        observation=observation if isinstance(observation, dict) else None,
        cause=_optional(record, "cause"),
        limit=limit,
        detail=_optional(record, "detail"),
        native_code=_optional(record, "native_code"),
        record=record,
    )

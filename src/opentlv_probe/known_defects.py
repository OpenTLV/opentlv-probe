# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Known-defect declarations, as Probe reads and validates them.

A known-defect document lists reviewed declarations of implementation
defects. Each declaration names one exact implementation, one check at one
definition digest, and the exact observation of the defect, with an opaque
finding reference. `docs/known-defects.md` specifies the document and its
matching rules, and the JSON Schema in `declarations/schemas/` is part of
the package.

This module reads a document strictly and validates it as a whole: against
its schema, and against the rule that the schema cannot express, that no two
declarations share an implementation and a check ID. A document that breaks
any rule raises `InvalidKnownDefects`, and none of its declarations is used.
Matching declarations against the results of a test execution is not done
here.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from importlib.resources import files

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from referencing import Registry

from .adapter import Identity
from .canonical import canonicalize
from .schemas import shorten
from .strictjson import JsonValue, StrictJsonError, parse

KNOWN_DEFECTS_SCHEMAS = frozenset({"urn:opentlv:probe:schema:known-defects:1"})
"""The identities of the known-defect documents that Probe reads."""

_SCHEMAS = files("opentlv_probe") / "declarations" / "schemas"


class InvalidKnownDefects(Exception):
    """A known-defect document breaks the contract and is refused as a whole.

    `code` is a stable identifier of the violated rule: a `json.*` code of
    strict JSON reading, `known-defects.unsupported` for a document whose
    `schema` identity Probe does not read, `known-defects.invalid` for a
    document that is invalid against its schema, `known-defects.duplicate`
    for a declaration repeated with the same members, and
    `known-defects.conflict` for two different declarations of the same
    implementation and check ID. `index` is the position of the offending
    declaration, when the rule concerns one.
    """

    def __init__(self, code: str, message: str, index: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.index = index


class ReviewStatus(StrEnum):
    """Whether a declaration was reviewed. Only a reviewed one tolerates a failure."""

    REVIEWED = "reviewed"
    PROPOSED = "proposed"


@dataclass(frozen=True, slots=True)
class Review:
    """The recorded review of a declaration.

    Probe checks only that a reviewed declaration records its reviewers and
    date; the producer of the document owns the review itself.
    """

    status: ReviewStatus
    reviewers: tuple[str, ...] = ()
    date: str | None = None


@dataclass(frozen=True, slots=True)
class KnownDefect:
    """One valid declaration of a known defect.

    The declaration is immutable. `canonical_observation`, the canonical
    JSON text of the declared observation, is the only stored form of the
    observation and the one that matching compares.
    """

    finding: str
    implementation: Identity
    check_id: str
    digest: str
    canonical_observation: str
    review: Review
    required: bool

    @property
    def observation(self) -> dict[str, JsonValue]:
        """A new copy of the declared observation, parsed from its canonical text.

        Changing the copy never changes the declaration.
        """
        value = parse(self.canonical_observation.encode("utf-8"))
        assert isinstance(value, dict)
        return value

    @property
    def reviewed(self) -> bool:
        """Whether the declaration was reviewed, so that it can tolerate a failure."""
        return self.review.status is ReviewStatus.REVIEWED

    @property
    def key(self) -> tuple[Identity, str]:
        """The implementation and check ID, which no other declaration shares."""
        return (self.implementation, self.check_id)


@lru_cache(maxsize=None)
def _validator(identity: str) -> Draft202012Validator:
    version = identity.rsplit(":", 1)[1]
    schema = parse((_SCHEMAS / f"known-defects-{version}.schema.json").read_bytes())
    return Draft202012Validator(schema, registry=Registry(), format_checker=Draft202012Validator.FORMAT_CHECKER)


def _identity(value: JsonValue) -> Identity:
    assert isinstance(value, dict)
    revision = value.get("revision")
    return Identity(str(value["name"]), str(value["version"]), None if revision is None else str(revision))


def _review(value: JsonValue) -> Review:
    assert isinstance(value, dict)
    reviewers = value.get("reviewers", [])
    date = value.get("date")
    assert isinstance(reviewers, list)
    return Review(
        ReviewStatus(str(value["status"])),
        tuple(str(reviewer) for reviewer in reviewers),
        None if date is None else str(date),
    )


def _declaration(value: JsonValue) -> KnownDefect:
    assert isinstance(value, dict)
    observation = value["observation"]
    assert isinstance(observation, dict)
    return KnownDefect(
        finding=str(value["finding"]),
        implementation=_identity(value["implementation"]),
        check_id=str(value["check_id"]),
        digest=str(value["digest"]),
        canonical_observation=canonicalize(observation),
        review=_review(value["review"]),
        required=value["required"] is True,
    )


def _describe(implementation: Identity) -> str:
    text = f"{implementation.name} {implementation.version}"
    return text if implementation.revision is None else f"{text} ({implementation.revision})"


def read_known_defects(data: bytes) -> tuple[KnownDefect, ...]:
    """Read and validate a known-defect document.

    Returns the declarations in document order. Raises `InvalidKnownDefects`
    when the document is not strict JSON, has an unsupported `schema`
    identity, is invalid against its schema, or repeats an implementation
    and check ID.
    """
    try:
        document = parse(data)
    except StrictJsonError as error:
        raise InvalidKnownDefects(error.code, error.message) from None
    if not isinstance(document, dict):
        raise InvalidKnownDefects("known-defects.invalid", "the document is not a JSON object")
    identity = document.get("schema")
    if not isinstance(identity, str) or identity not in KNOWN_DEFECTS_SCHEMAS:
        raise InvalidKnownDefects("known-defects.unsupported", f"unsupported schema identity {identity!r}")
    error = best_match(_validator(identity).iter_errors(document))
    if error is not None:
        pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
        path = list(error.absolute_path)
        index = path[1] if len(path) > 1 and path[0] == "declarations" and isinstance(path[1], int) else None
        raise InvalidKnownDefects("known-defects.invalid", f"{pointer}: {shorten(error.message)}", index)

    items = document["declarations"]
    assert isinstance(items, list)
    declarations: list[KnownDefect] = []
    first: dict[tuple[Identity, str], tuple[int, str]] = {}
    for index, item in enumerate(items):
        declaration = _declaration(item)
        text = canonicalize(item)
        seen = first.get(declaration.key)
        if seen is not None:
            other, other_text = seen
            subject = f"{declaration.check_id} of {_describe(declaration.implementation)}"
            if text == other_text:
                raise InvalidKnownDefects(
                    "known-defects.duplicate", f"declaration {index} repeats declaration {other} for {subject}", index
                )
            raise InvalidKnownDefects(
                "known-defects.conflict", f"declaration {index} conflicts with declaration {other} for {subject}", index
            )
        first[declaration.key] = (index, text)
        declarations.append(declaration)
    return tuple(declarations)

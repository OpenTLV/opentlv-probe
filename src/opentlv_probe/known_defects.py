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
any rule raises `InvalidKnownDefects`, and none of its declarations is
used. `load_known_defects` also keeps the schema identity and the SHA-256
of the raw bytes, which report version 2 records.

`match_known_defects` decides the outcome of each declaration in one adapter
session: `out-of-scope`, `stale` with its cause, `missing-evidence`, or
`matched`. Matching is exact and never changes a verdict, an observation, or
a difference; the CI policy in `policy` decides what the outcomes mean.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from importlib.resources import files

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from referencing import Registry

from .adapter import Identity
from .canonical import canonicalize
from .evaluation import Evaluation, Verdict, evaluate
from .execution import CheckExecution, SessionResult
from .isolation import ExecutionResult
from .plan_execution import PlanExecution
from .schemas import shorten
from .snapshot import Snapshot
from .strictjson import JsonValue, StrictJsonError, parse

KNOWN_DEFECTS_SCHEMAS = frozenset({"urn:opentlv:probe:schema:known-defects:2"})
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
    snapshot_sha256: str
    descriptor: tuple[str, ...]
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
        snapshot_sha256=str(value["snapshot_sha256"]),
        descriptor=tuple(str(part) for part in value["descriptor"]),
        canonical_observation=canonicalize(observation),
        review=_review(value["review"]),
        required=value["required"] is True,
    )


def _describe(implementation: Identity) -> str:
    text = f"{implementation.name} {implementation.version}"
    return text if implementation.revision is None else f"{text} ({implementation.revision})"


@dataclass(frozen=True, slots=True)
class KnownDefects:
    """A valid known-defect document, as a report records it.

    `schema` is the schema identity of the document, `sha256` the SHA-256
    of its raw bytes in lowercase hexadecimal, and `declarations` its
    declarations in document order.
    """

    schema: str
    sha256: str
    declarations: tuple[KnownDefect, ...]


def load_known_defects(data: bytes) -> KnownDefects:
    """Read and validate a known-defect document, keeping its identity and hash.

    Raises `InvalidKnownDefects` as `read_known_defects` does.
    """
    identity, declarations = _read(data)
    return KnownDefects(identity, hashlib.sha256(data).hexdigest(), declarations)


def read_known_defects(data: bytes) -> tuple[KnownDefect, ...]:
    """Read and validate a known-defect document.

    Returns the declarations in document order. Raises `InvalidKnownDefects`
    when the document is not strict JSON, has an unsupported `schema`
    identity, is invalid against its schema, or repeats an implementation
    and check ID.
    """
    return _read(data)[1]


def _read(data: bytes) -> tuple[str, tuple[KnownDefect, ...]]:
    """Read and validate a document once; return its schema identity and declarations."""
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
    return identity, tuple(declarations)


class DeclarationOutcome(StrEnum):
    """The outcome of one declaration in one adapter session."""

    MATCHED = "matched"
    STALE = "stale"
    MISSING_EVIDENCE = "missing-evidence"
    OUT_OF_SCOPE = "out-of-scope"


class StaleCause(StrEnum):
    """Why a declaration in scope no longer describes the implementation."""

    DIGEST_CHANGED = "digest-changed"
    BINDING_CHANGED = "binding-changed"
    PASSED = "passed"
    OBSERVATION_CHANGED = "observation-changed"


@dataclass(frozen=True, slots=True)
class DeclarationMatch:
    """The outcome of one declaration in one adapter session.

    `cause` is present only for a `stale` declaration.
    """

    declaration: KnownDefect
    outcome: DeclarationOutcome
    cause: StaleCause | None = None

    @property
    def known(self) -> bool:
        """Whether the declaration tolerates the finding of its check.

        Only a reviewed declaration that matched does.
        """
        return self.outcome is DeclarationOutcome.MATCHED and self.declaration.reviewed


def _match(
    declaration: KnownDefect,
    implementation: Identity | None,
    checks: dict[str, tuple[CheckExecution, Evaluation]],
    snapshot_sha256: str | None,
) -> DeclarationMatch:
    found = checks.get(declaration.check_id)
    if implementation is None or declaration.implementation != implementation or found is None:
        return DeclarationMatch(declaration, DeclarationOutcome.OUT_OF_SCOPE)
    execution, evaluation = found
    if declaration.digest != execution.check.digest:
        return DeclarationMatch(declaration, DeclarationOutcome.STALE, StaleCause.DIGEST_CHANGED)
    if declaration.snapshot_sha256 != snapshot_sha256 or declaration.descriptor != execution.check.descriptor:
        return DeclarationMatch(declaration, DeclarationOutcome.STALE, StaleCause.BINDING_CHANGED)
    if not evaluation.verdict.judged:
        return DeclarationMatch(declaration, DeclarationOutcome.MISSING_EVIDENCE)
    if evaluation.verdict is Verdict.PASS:
        return DeclarationMatch(declaration, DeclarationOutcome.STALE, StaleCause.PASSED)
    response = execution.response
    assert response is not None and response.observation is not None
    if canonicalize(response.observation) == declaration.canonical_observation:
        return DeclarationMatch(declaration, DeclarationOutcome.MATCHED)
    return DeclarationMatch(declaration, DeclarationOutcome.STALE, StaleCause.OBSERVATION_CHANGED)


def require_unique(declarations: Sequence[KnownDefect]) -> None:
    """Raise `ValueError` when two declarations share an implementation and a check ID.

    A document that `read_known_defects` returns never does; declarations
    built in code may.
    """
    keys: set[tuple[Identity, str]] = set()
    for declaration in declarations:
        if declaration.key in keys:
            subject = f"{declaration.check_id} of {_describe(declaration.implementation)}"
            raise ValueError(f"two declarations for {subject}")
        keys.add(declaration.key)


def match_evaluated(
    declarations: Sequence[KnownDefect],
    session: SessionResult | ExecutionResult | PlanExecution,
    results: Sequence[tuple[CheckExecution, Evaluation]],
    snapshot_sha256: str | None,
) -> tuple[DeclarationMatch, ...]:
    """Match declarations against checks that the caller has already evaluated.

    `session` is one session, a test execution in several ones, or a plan, whose
    declarations are matched once, with its reference handshake. Each item
    of `results` pairs an execution of `session` with the
    evaluation that `evaluate` returns for it; this function trusts that
    pairing. It is internal to Probe, for a caller that evaluates the checks
    itself; `match_known_defects` evaluates them and needs no such
    precondition. Raises `ValueError` when two declarations share an
    implementation and a check ID, or when `results` does not follow the
    executions of the session.
    """
    if tuple(execution for execution, _ in results) != session.executions:
        raise ValueError("the results do not follow the executions of the session")
    require_unique(declarations)
    implementation = session.handshake.implementation if session.handshake is not None else None
    checks = {execution.check.check_id: (execution, evaluation) for execution, evaluation in results}
    return tuple(_match(declaration, implementation, checks, snapshot_sha256) for declaration in declarations)


def match_known_defects(
    declarations: Sequence[KnownDefect], snapshot: Snapshot, session: SessionResult
) -> tuple[DeclarationMatch, ...]:
    """Match declarations against the checks of one adapter session.

    Evaluates each execution of the session against its case in `snapshot`
    and returns one outcome for each declaration, in the given order. A
    declaration is in scope when its implementation equals the
    implementation of the session's valid handshake and its check is one of
    the session's checks; every other declaration is `out-of-scope`. A
    declaration in scope is decided from its check, in this order: `stale`
    with `digest-changed` when its digest differs from the current
    definition digest, `missing-evidence` when the check is not judged,
    `stale` with `passed` when the check passes, `matched` when the
    canonical observation equals the declared one, and `stale` with
    `observation-changed` otherwise.

    Raises `ValueError` when two declarations share an implementation and a
    check ID, which a valid document never does, or when a check of the
    session is not a check of a case in `snapshot`.
    """
    results = []
    for execution in session.executions:
        case = snapshot.cases.get(execution.check.case_id)
        if case is None:
            raise ValueError(f"check {execution.check.check_id} is not a check of the snapshot")
        results.append((execution, evaluate(case, execution)))
    return match_evaluated(declarations, session, results, snapshot.inputs.content if snapshot.inputs else None)

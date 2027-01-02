# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Typed values shared by the loader, the selection, and the CLI."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from .strictjson import JsonValue


class Collection(StrEnum):
    """A Corpus collection, with its own case files and lifecycle log."""

    CONFORMANCE = "conformance"
    EXAMPLE = "example"


class State(StrEnum):
    """The lifecycle state of a case, projected from its collection's log."""

    ACTIVE = "active"
    DEPRECATED = "deprecated"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class Defect:
    """A Corpus defect: data that a strict consumer must not execute.

    `path` is the snapshot-relative POSIX path of the document, `code` a
    stable identifier of the violated rule, and `case_id` the case that the
    defect makes unusable, if it concerns one case.
    """

    path: str
    code: str
    message: str
    case_id: str | None = None


@dataclass(frozen=True, slots=True)
class Request:
    """What an implementation is asked to do."""

    operation: str
    strictness: str
    view: str


@dataclass(frozen=True, slots=True)
class Revision:
    """An earlier definition digest of a case and the reason it was revised."""

    digest: str
    reason: str


@dataclass(frozen=True, slots=True)
class Projection:
    """The projected lifecycle of one case.

    `digest` is the current definition digest, and `history` lists the
    earlier digests in the order they were revised.
    """

    state: State
    digest: str
    replacement: str | None = None
    history: tuple[Revision, ...] = ()


@dataclass(frozen=True, slots=True)
class Check:
    """One assertion of a loaded case, as a consumer executes it."""

    check_id: str
    case_id: str
    key: str
    digest: str
    state: State
    collection: Collection
    standard_ref: str
    rules: str
    request: Request
    requires: frozenset[str] = field(default_factory=frozenset)

    @property
    def descriptor(self) -> tuple[str, str, str, str, str]:
        return self.standard_ref, self.rules, self.request.operation, self.request.strictness, self.request.view

    @property
    def conformance_evidence(self) -> bool:
        """Whether a result of this check can be conformance evidence.

        Examples are never conformance evidence, and neither are invalid
        cases.
        """
        return self.collection is Collection.CONFORMANCE and self.state is not State.INVALID


@dataclass(frozen=True, slots=True)
class Case:
    """A case that passed every check of the loader.

    `document` is the strictly read case document. Treat it as read-only.
    """

    case_id: str
    path: str
    collection: Collection
    document: dict[str, JsonValue]
    projection: Projection

    @property
    def digest(self) -> str:
        """The verified current definition digest."""
        return self.projection.digest

    @property
    def state(self) -> State:
        """The projected lifecycle state."""
        return self.projection.state

    @property
    def standard(self) -> tuple[str, str]:
        """The format and the rule set of the case."""
        normative = self.document["normative"]
        assert isinstance(normative, dict)
        standard = normative["standard"]
        assert isinstance(standard, dict)
        return str(standard["ref"]), str(standard["rules"])

    @property
    def tags(self) -> frozenset[str]:
        """The informative tags of the case, which its digest does not cover."""
        informative = self.document["informative"]
        assert isinstance(informative, dict)
        tags = informative["tags"]
        assert isinstance(tags, list)
        return frozenset(str(tag) for tag in tags)

    def checks(self) -> tuple[Check, ...]:
        """Return the checks of the case, one per assertion, in file order."""
        normative = self.document["normative"]
        assert isinstance(normative, dict)
        standard = normative["standard"]
        assert isinstance(standard, dict)
        assertions = normative["assertions"]
        assert isinstance(assertions, list)
        checks = []
        for assertion in assertions:
            assert isinstance(assertion, dict)
            key = assertion["key"]
            request = assertion["request"]
            requires = assertion.get("requires", [])
            assert isinstance(key, str) and isinstance(request, dict) and isinstance(requires, list)
            checks.append(
                Check(
                    check_id=f"{self.case_id}/{key}",
                    case_id=self.case_id,
                    key=key,
                    digest=self.digest,
                    state=self.state,
                    collection=self.collection,
                    standard_ref=str(standard["ref"]),
                    rules=str(standard["rules"]),
                    request=Request(
                        str(request["operation"]), str(request["strictness"]), str(request["view"])
                    ),
                    requires=frozenset(str(capability) for capability in requires),
                )
            )
        return tuple(checks)


class Unusable(StrEnum):
    """Why a case file cannot be executed."""

    DEFECT = "corpus-defect"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class UnusableCase:
    """A case file that the loader refused.

    A Corpus defect is invalid data. An unsupported case uses a case schema
    identity that Probe does not support; it is not a defect.
    """

    case_id: str
    path: str
    reason: Unusable
    detail: str

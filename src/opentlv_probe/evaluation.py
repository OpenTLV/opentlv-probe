# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Generic evaluation of one executed check against its Corpus expectation.

Evaluation follows the Corpus consumer contract and uses no domain
knowledge:

- A check that was not executed, or whose execution failed, has no
  observation of the format behavior, so it gets a verdict that is not a
  judgment: `unsupported`, `not-applicable`, or `error`.
- An observed acceptance passes when the expected result, or one of the
  alternatives of `one_of`, is an acceptance that is structurally equal to
  it. Structural equality is equality of the canonical JSON text, so the
  order of members carries no meaning, the order of array items does, and
  `true` never equals `1`.
- An observed rejection passes when the expected result, or one of the
  alternatives, is a rejection, whatever the reasons.
- The reason match of an observed rejection is separate from the verdict
  and is decided only when a rejection is expected: `exact` when the
  observed reason equals an expected reason, `ancestor` when it is a
  registered ancestor of one, `mismatch` for any other reason, and
  `unavailable` when the implementation reports none. The loader accepts a
  registry only when the parent of every reason is the reason without its
  last segment, so an ancestor is a dotted prefix of an expected reason.
- `native_code`, `detail`, standard error, and every diagnostic never
  affect a verdict or a reason match.

A failed check is a finding. `evaluate` gives every finding the disposition
`unresolved`; the CI policy in `policy` makes a finding `known` when a
reviewed known-defect declaration matches it, and never changes its verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from .canonical import canonicalize
from .execution import CheckExecution
from .model import Case
from .session import ExecutionStatus
from .strictjson import JsonValue

DIFFERENCE_LIMIT = 100
"""The most changes that a report records for one expected result."""


class Verdict(StrEnum):
    """The conformance result of one check, as the Corpus defines it.

    Only `pass` and `fail` are judgments. The other verdicts mean that no
    observation of the format behavior exists.
    """

    PASS = "pass"
    FAIL = "fail"
    NOT_APPLICABLE = "not-applicable"
    UNSUPPORTED = "unsupported"
    ERROR = "error"

    @property
    def judged(self) -> bool:
        """Whether the verdict judges the implementation."""
        return self in (Verdict.PASS, Verdict.FAIL)


class ReasonMatch(StrEnum):
    """How an observed rejection reason relates to the expected reasons."""

    EXACT = "exact"
    ANCESTOR = "ancestor"
    MISMATCH = "mismatch"
    UNAVAILABLE = "unavailable"


class Disposition(StrEnum):
    """What is known about a finding.

    A finding is `known` when a reviewed known-defect declaration matches
    it, and `unresolved` otherwise.
    """

    KNOWN = "known"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True, slots=True)
class Change:
    """One structural difference between an expected result and an observation.

    `pointer` is the RFC 6901 JSON Pointer of the location. `expected` or
    `observed` is absent, `MISSING`, when the location exists on one side
    only.
    """

    pointer: str
    expected: JsonValue | object
    observed: JsonValue | object


MISSING = object()
"""Marks the side of a `Change` on which the location does not exist."""


@dataclass(frozen=True, slots=True)
class Difference:
    """The changes from one expected result, by its index, to the observation.

    `truncated` tells whether changes beyond `DIFFERENCE_LIMIT` were left out.
    """

    expected: int
    changes: tuple[Change, ...]
    truncated: bool = False


@dataclass(frozen=True, slots=True)
class Evaluation:
    """The evaluation of one check.

    `differences` is empty unless the verdict is `fail`. `reason_match` is
    present only for an observed rejection when a rejection is expected,
    and `disposition` only for a finding.
    """

    verdict: Verdict
    reason_match: ReasonMatch | None = None
    differences: tuple[Difference, ...] = field(default_factory=tuple)
    disposition: Disposition | None = None


def expectation(case: Case, key: str) -> dict[str, JsonValue]:
    """Return the `expect` member of the assertion `key` of a case."""
    normative = case.document["normative"]
    assert isinstance(normative, dict)
    assertions = normative["assertions"]
    assert isinstance(assertions, list)
    for assertion in assertions:
        if isinstance(assertion, dict) and assertion.get("key") == key:
            expect = assertion["expect"]
            assert isinstance(expect, dict)
            return expect
    raise ValueError(f"case {case.case_id} has no assertion {key}")


def expected_results(expect: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    """Return the expected result, or the alternatives of `one_of`, in order."""
    if "result" in expect:
        result = expect["result"]
        assert isinstance(result, dict)
        return [result]
    alternatives = expect["one_of"]
    assert isinstance(alternatives, list)
    return [result for result in alternatives if isinstance(result, dict)]


def reason_match(observed: str | None, expected: list[str]) -> ReasonMatch:
    """Compare an observed rejection reason with the expected reasons."""
    if observed is None:
        return ReasonMatch.UNAVAILABLE
    if observed in expected:
        return ReasonMatch.EXACT
    if any(reason.startswith(observed + ".") for reason in expected):
        return ReasonMatch.ANCESTOR
    return ReasonMatch.MISMATCH


def _escape(name: str) -> str:
    return name.replace("~", "~0").replace("/", "~1")


def _changes(expected: JsonValue, observed: JsonValue, pointer: str, found: list[Change], limit: int) -> None:
    """Append the changes at and below `pointer`, stopping after `limit` + 1."""
    if isinstance(expected, dict) and isinstance(observed, dict):
        for name in sorted(expected.keys() | observed.keys()):
            if len(found) > limit:
                return
            location = f"{pointer}/{_escape(name)}"
            if name not in observed:
                found.append(Change(location, expected[name], MISSING))
            elif name not in expected:
                found.append(Change(location, MISSING, observed[name]))
            else:
                _changes(expected[name], observed[name], location, found, limit)
        return
    if isinstance(expected, list) and isinstance(observed, list):
        for index in range(max(len(expected), len(observed))):
            if len(found) > limit:
                return
            location = f"{pointer}/{index}"
            if index >= len(observed):
                found.append(Change(location, expected[index], MISSING))
            elif index >= len(expected):
                found.append(Change(location, MISSING, observed[index]))
            else:
                _changes(expected[index], observed[index], location, found, limit)
        return
    if canonicalize(expected) != canonicalize(observed):
        found.append(Change(pointer, expected, observed))


def difference(index: int, expected: JsonValue, observed: JsonValue, limit: int = DIFFERENCE_LIMIT) -> Difference:
    """Return the structural changes from an expected result to an observation."""
    found: list[Change] = []
    _changes(expected, observed, "", found, limit)
    return Difference(index, tuple(found[:limit]), len(found) > limit)


_NOT_JUDGED = {
    ExecutionStatus.UNSUPPORTED: Verdict.UNSUPPORTED,
    ExecutionStatus.NOT_APPLICABLE: Verdict.NOT_APPLICABLE,
}


def evaluate(case: Case, execution: CheckExecution) -> Evaluation:
    """Evaluate the execution of a check of `case` against its expectation.

    Only a completed execution is compared. Every other execution status
    other than `unsupported` and `not-applicable` is an execution error.
    """
    if execution.check.case_id != case.case_id:
        raise ValueError(f"check {execution.check.check_id} is not a check of case {case.case_id}")
    status = execution.status
    if status is not ExecutionStatus.COMPLETED:
        return Evaluation(_NOT_JUDGED.get(status, Verdict.ERROR))
    response = execution.response
    assert response is not None and response.observation is not None
    return judge(expectation(case, execution.check.key), response.observation)


def judge(expect: dict[str, JsonValue], observation: dict[str, JsonValue]) -> Evaluation:
    """Compare an observation with the `expect` member of an assertion.

    The verdict is always `pass` or `fail`. The offline report reader uses
    this comparison to check a recorded evaluation.
    """
    results = expected_results(expect)
    match: ReasonMatch | None = None
    if observation.get("outcome") == "accept":
        observed = canonicalize(observation)
        passed = any(
            result.get("outcome") == "accept" and canonicalize(result) == observed for result in results
        )
    else:
        reasons = [str(result["reason"]) for result in results if result.get("outcome") == "reject"]
        passed = bool(reasons)
        if reasons:
            reason = observation.get("reason")
            match = reason_match(reason if isinstance(reason, str) else None, reasons)
    if passed:
        return Evaluation(Verdict.PASS, match)
    differences = tuple(difference(index, result, observation) for index, result in enumerate(results))
    return Evaluation(Verdict.FAIL, match, differences, Disposition.UNRESOLVED)

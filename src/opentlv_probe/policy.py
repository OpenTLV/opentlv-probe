# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The CI policy of a test execution.

`assess` evaluates every check of every adapter session, matches the
known-defect declarations in each session, and decides the CI result. It
keeps the evidence unchanged: a finding that a reviewed declaration matches
keeps its verdict `fail`, its observation, and its differences, and only its
disposition becomes `known`. `docs/report.md` and `docs/known-defects.md`
specify the policy.

The CI result is decided in this order:

1. `failure`, exit code 1, when the execution failed, the evidence is
   insufficient, or the declarations are outdated: the collection is
   unusable or has a Corpus defect, a session did not complete, a test
   execution in several sessions stopped early or left a process, a check
   ended in an execution error, an adapter contradicted its own support
   declaration, an implementation has no judged check, a required
   declaration is stale, or a required declaration has no evidence.
2. Otherwise `mismatch`, exit code 3, when a finding is unresolved: a new
   finding, or a changed observation of a declared one.
3. Otherwise `success`, exit code 0.

A failure therefore takes precedence over a mismatch. A declaration that is
not required, a proposed declaration, and an out-of-scope declaration never
cause a failure on their own, and no declaration tolerates an execution
error or zero judged checks.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from .evaluation import Disposition, Evaluation, Verdict, evaluate
from .execution import CheckExecution, SessionResult
from .isolation import ExecutionResult
from .known_defects import DeclarationMatch, DeclarationOutcome, KnownDefect, match_evaluated, require_unique
from .plan_execution import PlanExecution
from .selection import Selection
from .session import SessionStatus
from .snapshot import Snapshot


class CiResult(StrEnum):
    """The result of a test execution for CI, with its exit code."""

    SUCCESS = "success"
    FAILURE = "failure"
    MISMATCH = "mismatch"

    @property
    def exit_code(self) -> int:
        """The exit code of the command-line interface for this result."""
        return _EXIT_CODES[self]


_EXIT_CODES = {CiResult.SUCCESS: 0, CiResult.FAILURE: 1, CiResult.MISMATCH: 3}


class CiReason(StrEnum):
    """A condition that decides the CI result.

    `stale-declaration` and `missing-evidence` concern required known-defect
    declarations. Only a report that records declarations, of version 2 or
    3, can contain them.
    """

    CORPUS_UNUSABLE = "corpus-unusable"
    CORPUS_DEFECT = "corpus-defect"
    SESSION_FAILED = "session-failed"
    EXECUTION_ERROR = "execution-error"
    SUPPORT_CONFLICT = "support-conflict"
    NO_JUDGED_CHECKS = "no-judged-checks"
    STALE_DECLARATION = "stale-declaration"
    MISSING_EVIDENCE = "missing-evidence"
    UNRESOLVED_MISMATCH = "unresolved-mismatch"


_FAILURES = frozenset(CiReason) - {CiReason.UNRESOLVED_MISMATCH}


def ci_result(reasons: Collection[CiReason]) -> CiResult:
    """Return the CI result that the conditions found give."""
    if any(reason in _FAILURES for reason in reasons):
        return CiResult.FAILURE
    return CiResult.MISMATCH if reasons else CiResult.SUCCESS


@dataclass(frozen=True, slots=True)
class CheckResult:
    """One evaluated check of a session.

    `declaration` is the outcome of the declaration in scope for the check,
    if there is one. `evaluation.disposition` is `known` exactly when that
    declaration tolerates the finding.
    """

    execution: CheckExecution
    evaluation: Evaluation
    declaration: DeclarationMatch | None = None

    @property
    def undeclared_limit(self) -> bool:
        """Whether the adapter reported a limit that its handshake does not declare."""
        response = self.execution.response
        return response is not None and response.undeclared_limit

    @property
    def support_conflict(self) -> bool:
        """Whether the adapter contradicted its own support declaration."""
        response = self.execution.response
        return response is not None and response.conflict


@dataclass(frozen=True, slots=True)
class SessionAssessment:
    """The evaluated checks of one session and the outcome of each declaration in it.

    `session` can also be a test execution in several sessions, or the
    execution of a plan, whose checks are assessed together: a later session
    or another group never hides a failed one.

    `checks` follows the order of the executions, and `declarations` the
    order of the given declarations.
    """

    session: SessionResult | ExecutionResult | PlanExecution
    checks: tuple[CheckResult, ...]
    declarations: tuple[DeclarationMatch, ...] = ()


@dataclass(frozen=True, slots=True)
class Assessment:
    """The assessed sessions of a test execution and its CI result.

    `reasons` lists every condition found, in the order of `CiReason`,
    also those that the precedence of `result` hides.
    """

    sessions: tuple[SessionAssessment, ...]
    result: CiResult
    reasons: tuple[CiReason, ...]

    @property
    def exit_code(self) -> int:
        """The exit code of the command-line interface for this result."""
        return self.result.exit_code


def _failed(session: SessionResult | ExecutionResult | PlanExecution) -> bool:
    if isinstance(session, SessionResult):
        return session.status is not SessionStatus.COMPLETED
    return not session.complete


def _session(
    snapshot: Snapshot,
    session: SessionResult | ExecutionResult | PlanExecution,
    known_defects: Sequence[KnownDefect],
) -> SessionAssessment:
    results = [
        (execution, evaluate(snapshot.cases[execution.check.case_id], execution)) for execution in session.executions
    ]
    matches = match_evaluated(known_defects, session, results, snapshot.inputs.content if snapshot.inputs else None)
    in_scope = {
        match.declaration.check_id: match for match in matches if match.outcome is not DeclarationOutcome.OUT_OF_SCOPE
    }
    checks = []
    for execution, evaluation in results:
        match = in_scope.get(execution.check.check_id)
        if match is not None and match.known:
            evaluation = replace(evaluation, disposition=Disposition.KNOWN)
        checks.append(CheckResult(execution, evaluation, match))
    return SessionAssessment(session, tuple(checks), matches)


def _reasons(snapshot: Snapshot, sessions: Sequence[SessionAssessment]) -> tuple[CiReason, ...]:
    found: set[CiReason] = set()
    if not snapshot.usable:
        found.add(CiReason.CORPUS_UNUSABLE)
    if snapshot.defects:
        found.add(CiReason.CORPUS_DEFECT)
    if any(_failed(item.session) for item in sessions):
        found.add(CiReason.SESSION_FAILED)
    if not sessions or any(not any(check.evaluation.verdict.judged for check in item.checks) for item in sessions):
        found.add(CiReason.NO_JUDGED_CHECKS)
    for item in sessions:
        for check in item.checks:
            if check.evaluation.verdict is Verdict.ERROR:
                found.add(CiReason.EXECUTION_ERROR)
            if check.support_conflict:
                found.add(CiReason.SUPPORT_CONFLICT)
            if check.evaluation.disposition is Disposition.UNRESOLVED:
                found.add(CiReason.UNRESOLVED_MISMATCH)
        for match in item.declarations:
            if not match.declaration.required:
                continue
            if match.outcome is DeclarationOutcome.STALE:
                found.add(CiReason.STALE_DECLARATION)
            elif match.outcome is DeclarationOutcome.MISSING_EVIDENCE:
                found.add(CiReason.MISSING_EVIDENCE)
    return tuple(reason for reason in CiReason if reason in found)


def assess(
    snapshot: Snapshot,
    selection: Selection | None,
    sessions: Sequence[SessionResult | ExecutionResult | PlanExecution] = (),
    known_defects: Sequence[KnownDefect] = (),
) -> Assessment:
    """Evaluate the sessions of a test execution and decide its CI result.

    `selection` is the selection of `snapshot` that every session ran, or
    `None` when the collection is unusable. `known_defects` are valid
    declarations, such as those that `read_known_defects` returns; each
    session matches them separately. Without declarations, every finding is
    unresolved.

    Raises `ValueError` when a session did not run the checks of the
    selection, or when two declarations share an implementation and a
    check ID.
    """
    if selection is None and snapshot.usable:
        raise ValueError("a usable collection needs its selection")
    checks = selection.checks if selection is not None else ()
    for session in sessions:
        if tuple(execution.check for execution in session.executions) != checks:
            raise ValueError("a session did not run the checks of the selection")
    require_unique(known_defects)
    assessed = tuple(_session(snapshot, session, known_defects) for session in sessions)
    reasons = _reasons(snapshot, assessed)
    return Assessment(assessed, ci_result(reasons), reasons)

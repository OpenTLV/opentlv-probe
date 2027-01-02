# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Execution of Corpus checks in more than one adapter session.

`execute_sessions` runs the checks of one test execution with a fresh
session for each check, with bounded continuation after a failed session,
with both, or with neither. It returns an `ExecutionResult` with one
execution for every check and the evidence of every session.

Probe sends each check at most once. A check whose request was begun in a
failed session keeps its execution error, and only checks that were never
sent can run in a later session. That session needs a confirmed cleanup of
the previous one and a handshake equal to the first. `next_step` holds
these rules; the offline report reader applies the same function to the
recorded sessions. `docs/adapter-isolation.md` specifies them.

This module is on the conformance side of the execution boundary, like
`execution`. The command `run` uses it when an option asks for isolation,
a restart budget, a resource limit, or report version 4.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum

from .adapter import PROTOCOL_VERSIONS, Handshake, Subject
from .canonical import canonicalize
from .execution import CheckExecution, decide_support, not_requested, require_loaded, subject
from .model import Check
from .resources import ResourceControls, ResourceLimit, ResourceLimits, resolve_limits
from .session import (
    CANCELLED,
    AdapterCommand,
    Cleanup,
    ExecutionControls,
    ExecutionStatus,
    HandshakeRejected,
    SessionOutcome,
    SessionStatus,
    StreamCapture,
    containment,
    never_cancelled,
    run_session,
)
from .snapshot import Snapshot
from .support import Applicability, SupportDecision

_MAX_BUDGET = 2**53 - 1
"""The largest integer that a JSON report can carry exactly."""


class IsolationMode(StrEnum):
    """Whether the session boundaries are planned from the start.

    `none` sends all checks in one session, and `check` sends each
    applicable check in a session of its own.
    """

    NONE = "none"
    CHECK = "check"


@dataclass(frozen=True, slots=True)
class Isolation:
    """The session boundaries of a test execution. The default is one session.

    `restart_budget` is the highest number of sessions that may follow a
    failed one in the whole test execution.
    """

    mode: IsolationMode = IsolationMode.NONE
    restart_budget: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.mode, IsolationMode):
            raise ValueError("mode must be an isolation mode")
        budget = self.restart_budget
        if isinstance(budget, bool) or not isinstance(budget, int) or not 0 <= budget <= _MAX_BUDGET:
            raise ValueError(f"restart_budget must be an integer from 0 to {_MAX_BUDGET}")


class SessionStart(StrEnum):
    """Why a session started.

    `planned` is the next session with isolation after a completed one, and
    `restart` follows a failed session and uses the restart budget.
    """

    INITIAL = "initial"
    PLANNED = "planned"
    RESTART = "restart"


class HandshakeRelation(StrEnum):
    """How the valid handshake of a session relates to the first one, the reference."""

    REFERENCE = "reference"
    EQUAL = "equal"
    CHANGED = "changed"


class StopReason(StrEnum):
    """Why no other session followed.

    `finished` says only that every applicable check was sent. The last
    session can still have failed.
    """

    FINISHED = "finished"
    CONTROL_UNAVAILABLE = "control-unavailable"
    HARNESS_ERROR = "harness-error"
    HANDSHAKE_CHANGED = "handshake-changed"
    SETUP_FAILED = "setup-failed"
    RESTART_FAILED = "restart-failed"
    CLEANUP_FAILED = "cleanup-failed"
    BUDGET_EXHAUSTED = "budget-exhausted"


def next_step(
    isolation: Isolation,
    *,
    first: bool,
    status: SessionStatus,
    handshake: HandshakeRelation | None,
    cleanup: Cleanup | None,
    unsent: int,
    restarts: int,
    control_unavailable: bool = False,
) -> StopReason | SessionStart:
    """Decide what follows a session: the start of another one, or why there is none.

    `first` tells whether it was the first session, `unsent` is the number
    of applicable checks that no session has sent, and `restarts` the number
    of restarts already used. The first condition that applies decides.
    """
    if control_unavailable:
        return StopReason.CONTROL_UNAVAILABLE
    if status is SessionStatus.HARNESS_ERROR:
        return StopReason.HARNESS_ERROR
    if handshake is HandshakeRelation.CHANGED:
        return StopReason.HANDSHAKE_CHANGED
    if status in (SessionStatus.START_FAILED, SessionStatus.HANDSHAKE_FAILED):
        return StopReason.SETUP_FAILED if first else StopReason.RESTART_FAILED
    if not unsent:
        return StopReason.FINISHED
    if cleanup is not Cleanup.CONFIRMED:
        return StopReason.CLEANUP_FAILED
    if status is SessionStatus.COMPLETED:
        return SessionStart.PLANNED
    if restarts >= isolation.restart_budget:
        return StopReason.BUDGET_EXHAUSTED
    return SessionStart.RESTART


@dataclass(frozen=True, slots=True)
class SessionEvidence:
    """What happened in one session of a test execution, apart from its checks.

    `handshake` is `None` without a valid one, and `changed_handshake` is
    the handshake when it is `changed`. `requests` is the number of requests
    that Probe began to send. The other members are those of
    `SessionOutcome`.
    """

    status: SessionStatus
    detail: str
    start: SessionStart
    handshake: HandshakeRelation | None
    changed_handshake: Handshake | None
    requests: int
    exit_status: int | None
    terminated: bool
    stderr: StreamCapture
    cleanup: Cleanup | None
    limit_events: tuple[ResourceLimit, ...] = ()


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """The outcome of a test execution in any number of sessions.

    `executions` follows the order of the given checks, and
    `session_indexes` has the index in `sessions` of the one that sent each
    check, or `None` for a check without a request. `handshake` is the
    reference handshake, the valid one of the first session, if any.
    `sessions` is empty when a required limit is unavailable, so that no
    process was to be started.

    `failed` tells that Probe itself failed outside of a session, so that
    checks without a request can be `harness-error`. `cancelled` tells that
    the caller interrupted the execution. Only `execute_plan` can cause
    either; `stop` is then `harness-error`. In the execution of a plan,
    `handshake` is the reference of the whole plan, also for a group whose own
    session declared another one.
    """

    command: AdapterCommand
    controls: ExecutionControls
    containment: str
    offered_versions: tuple[int, ...]
    isolation: Isolation
    resources: ResourceControls
    restarts_used: int
    stop: StopReason
    detail: str
    handshake: Handshake | None
    executions: tuple[CheckExecution, ...]
    session_indexes: tuple[int | None, ...]
    sessions: tuple[SessionEvidence, ...]
    cancelled: bool = False
    failed: bool = False

    @property
    def complete(self) -> bool:
        """Whether every applicable check was sent, and every session completed and was cleaned up."""
        return self.stop is StopReason.FINISHED and all(
            item.status is SessionStatus.COMPLETED and item.cleanup is Cleanup.CONFIRMED for item in self.sessions
        )


@dataclass
class Execution:
    """Runs the sessions of one test execution, or of one group of a plan, and accounts for its checks.

    With a `reference` from the start, the first session must declare an
    equal handshake too. `verified` is called once, when the first session
    has the reference handshake and its declaration could be applied.
    """

    command: AdapterCommand
    snapshot: Snapshot
    checks: tuple[Check, ...]
    controls: ExecutionControls
    isolation: Isolation
    resources: ResourceControls
    reference: Handshake | None = None
    verified: Callable[[Handshake], None] | None = None
    cancelled: Callable[[], bool] = never_cancelled
    interrupted: bool = False
    decisions: tuple[SupportDecision, ...] | None = None
    unsent: list[int] = field(default_factory=list)
    """The positions of the applicable checks that no session has sent, in order."""
    sent: dict[int, tuple[int, CheckExecution]] = field(default_factory=dict)
    """The session and the execution of each check that was sent, by its position."""
    sessions: list[SessionEvidence] = field(default_factory=list)
    restarts: int = 0

    def run(self) -> ExecutionResult:
        refusal = self.resources.refusal
        if refusal:
            return self._result(StopReason.CONTROL_UNAVAILABLE, refusal)
        step: StopReason | SessionStart = SessionStart.INITIAL
        detail = ""
        while isinstance(step, SessionStart):
            if self.cancelled():
                self.interrupted = True
                return self._result(StopReason.HARNESS_ERROR, CANCELLED)
            step, detail = self._session(step)
        return self._result(step, detail)

    def _session(self, start: SessionStart) -> tuple[StopReason | SessionStart, str]:
        """Run one session, and return what follows it with the detail of a stop."""
        number = len(self.sessions)
        if start is SessionStart.RESTART:
            self.restarts += 1
        planned: list[int] = []

        def plan(handshake: Handshake) -> Sequence[Subject]:
            if self.reference is None:
                self.reference = handshake
            elif self._relation(handshake) is HandshakeRelation.CHANGED:
                raise HandshakeRejected("the handshake differs from the one of the first session")
            if self.decisions is None:
                self._decide(handshake)
                if self.verified is not None:
                    self.verified(handshake)
            planned.extend(self.unsent[:1] if self.isolation.mode is IsolationMode.CHECK else self.unsent)
            checks = [self.checks[position] for position in planned]
            return [subject(self.snapshot.cases[check.case_id], check) for check in checks]

        outcome = run_session(self.command, plan, self.controls, self.resources, self.cancelled)
        self.interrupted = outcome.cancelled
        requests = self._account(number, planned, outcome)
        relation = None if outcome.handshake is None else self._relation(outcome.handshake)
        self.sessions.append(
            SessionEvidence(
                status=outcome.status,
                detail=outcome.detail,
                start=start,
                handshake=relation,
                changed_handshake=outcome.handshake if relation is HandshakeRelation.CHANGED else None,
                requests=requests,
                exit_status=outcome.exit_status,
                terminated=outcome.terminated,
                stderr=outcome.stderr,
                cleanup=outcome.cleanup,
                limit_events=outcome.limit_events,
            )
        )
        if outcome.control_unavailable and number == 0:
            # No process ran under these limits. When this happens to a later
            # session, they stay recorded as the ones of the earlier sessions.
            self.resources = outcome.resources
        step = next_step(
            self.isolation,
            first=number == 0,
            status=outcome.status,
            handshake=relation,
            cleanup=outcome.cleanup,
            unsent=len(self.unsent),
            restarts=self.restarts,
            control_unavailable=outcome.control_unavailable,
        )
        detail = outcome.detail
        if step is StopReason.FINISHED:
            detail = ""
        elif step is StopReason.CLEANUP_FAILED:
            detail = f"Probe could not confirm that no process of session {number} is left"
        elif step is StopReason.BUDGET_EXHAUSTED:
            budget = self.isolation.restart_budget
            detail = f"session {number} failed, and the restart budget is {budget}: {outcome.detail}"
        return step, detail

    def _decide(self, handshake: Handshake) -> None:
        """Decide the support of every check once, from a handshake that equals the reference."""
        self.decisions = tuple(
            decide_support(self.snapshot.cases[check.case_id], check, handshake) for check in self.checks
        )
        self.unsent = [
            position
            for position, decision in enumerate(self.decisions)
            if decision.applicability is Applicability.APPLICABLE
        ]

    def _relation(self, handshake: Handshake) -> HandshakeRelation:
        assert self.reference is not None
        if handshake is self.reference:
            return HandshakeRelation.REFERENCE
        # The whole records, so that no difference depends on what Probe knows of the protocol.
        same = canonicalize(handshake.record) == canonicalize(self.reference.record)
        return HandshakeRelation.EQUAL if same else HandshakeRelation.CHANGED

    def _account(self, number: int, planned: Sequence[int], outcome: SessionOutcome) -> int:
        """Record each check that the session sent, which then never runs again, and return their number."""
        assert self.decisions is not None or not planned
        requests = 0
        # There are no outcomes when the session failed before it had its plan.
        for position, item in zip(planned, outcome.outcomes):
            if item.status is ExecutionStatus.NOT_RUN or self.decisions is None:
                continue
            check, decision = self.checks[position], self.decisions[position]
            execution = CheckExecution(check, item.status, decision, item.request_id, item.response, item.detail)
            self.sent[position] = (number, execution)
            self.unsent.remove(position)
            requests += 1
        return requests

    def failed(self, error: BaseException) -> ExecutionResult:
        """Return the result after `run` itself raised `error`.

        Probe then does not know which of the remaining checks it sent, so
        they are errors and not `not-run`.
        """
        detail = f"Probe failed during the execution: {error!r}"
        result = self._result(StopReason.HARNESS_ERROR, detail)
        executions = tuple(
            CheckExecution(item.check, ExecutionStatus.HARNESS_ERROR, detail=detail)
            if item.status is ExecutionStatus.NOT_RUN
            else item
            for item in result.executions
        )
        return replace(result, executions=executions, cancelled=False, failed=True)

    def _result(self, stop: StopReason, detail: str) -> ExecutionResult:
        executions: list[CheckExecution] = []
        for position, check in enumerate(self.checks):
            decision = None if self.decisions is None else self.decisions[position]
            if position in self.sent:
                executions.append(self.sent[position][1])
            elif decision is not None and decision.applicability is not Applicability.APPLICABLE:
                executions.append(not_requested(check, decision))
            else:
                why = f"the execution stopped with {stop}: {detail}"
                executions.append(CheckExecution(check, ExecutionStatus.NOT_RUN, detail=why))
        indexes = (self.sent.get(position, (None,))[0] for position in range(len(self.checks)))
        return ExecutionResult(
            command=self.command,
            controls=self.controls,
            containment=containment(),
            offered_versions=PROTOCOL_VERSIONS,
            isolation=self.isolation,
            resources=self.resources,
            restarts_used=self.restarts,
            stop=stop,
            detail=detail,
            handshake=self.reference,
            executions=tuple(executions),
            session_indexes=tuple(indexes),
            sessions=tuple(self.sessions),
            cancelled=self.interrupted,
        )


def execute_sessions(
    command: AdapterCommand,
    snapshot: Snapshot,
    checks: Sequence[Check],
    controls: ExecutionControls | None = None,
    isolation: Isolation | None = None,
    limits: ResourceLimits | None = None,
) -> ExecutionResult:
    """Run the checks of a snapshot in the sessions that `isolation` permits.

    `checks` and the refusals of this function are those of `execute`; they
    apply once, before the first session. Without `isolation`, there is one
    session. `limits` apply to each session anew; Probe decides once whether
    the platform can enforce them, and starts no adapter when a required one
    is unavailable.

    By choosing isolation or a restart budget, the caller states that the
    checks do not depend on each other. Probe cannot verify it.
    """
    return Execution(
        command,
        snapshot,
        require_loaded(snapshot, checks),
        controls or ExecutionControls(),
        isolation or Isolation(),
        resolve_limits(limits or ResourceLimits()),
    ).run()

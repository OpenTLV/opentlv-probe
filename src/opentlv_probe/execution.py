# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Execution of Corpus checks in one adapter session.

`execute` is the conformance side of the execution boundary. Before an
adapter starts, it refuses checks that are not exactly checks of a loaded
case and checks of invalid cases. It then runs one generic session, see
`session`, with a plan that decides the support for each check from the
handshake and requests only the applicable checks. It returns a
`SessionResult` with an execution status for every check. It never compares
an observation with an expectation. `isolation` runs the same checks in more
than one session, with the same safeguards and support decisions.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .adapter import Handshake, Response, Subject
from .model import Case, Check, State
from .session import (
    AdapterCommand,
    ExecutionControls,
    ExecutionStatus,
    HandshakeRejected,
    SessionStatus,
    StreamCapture,
    run_session,
)
from .snapshot import Snapshot
from .support import Applicability, InvalidDeclaration, SupportDecision, decide


@dataclass(frozen=True, slots=True)
class CheckExecution:
    """The execution of one check.

    `decision` is the support decision, made after a valid handshake.
    `request_id` is the opaque ID of the request, if one was sent, and
    `response` the valid response to it, if one was received.
    """

    check: Check
    status: ExecutionStatus
    decision: SupportDecision | None = None
    request_id: str | None = None
    response: Response | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class SessionResult:
    """The outcome of one adapter session.

    `controls` and `containment` are the effective execution controls.
    `executions` follows the order of the given checks. `exit_status` is
    the status with which the adapter exited by itself; it is `None` when
    the adapter did not start or Probe had to terminate it, which
    `terminated` records.
    """

    command: AdapterCommand
    controls: ExecutionControls
    containment: str
    offered_versions: tuple[int, ...]
    status: SessionStatus
    detail: str
    handshake: Handshake | None
    executions: tuple[CheckExecution, ...]
    exit_status: int | None
    terminated: bool
    stderr: StreamCapture


def subject(case: Case, check: Check) -> Subject:
    """Return the subject of a check, copied unchanged from its case.

    It has `standard`, `configuration`, and `input` of the case's normative
    part and the `request` of the check's assertion. Nothing else of the
    case reaches generic execution or the adapter.
    """
    normative = case.document["normative"]
    assert isinstance(normative, dict)
    assertions = normative["assertions"]
    assert isinstance(assertions, list)
    for assertion in assertions:
        if isinstance(assertion, dict) and assertion.get("key") == check.key:
            return Subject(
                standard=normative["standard"],
                configuration=normative["configuration"],
                input=normative["input"],
                request=assertion["request"],
            )
    raise ValueError(f"case {case.case_id} has no assertion {check.key}")


_DECISION_STATUS = {
    Applicability.UNSUPPORTED: ExecutionStatus.UNSUPPORTED,
    Applicability.NOT_APPLICABLE: ExecutionStatus.NOT_APPLICABLE,
}


def require_loaded(snapshot: Snapshot, checks: Sequence[Check]) -> tuple[Check, ...]:
    """Return the checks if they may be executed; run it before any adapter starts.

    Raises `ValueError` when a check is not exactly one of the checks of a
    case that the snapshot loaded, or when its case is invalid.
    """
    checks = tuple(checks)
    loaded: dict[str, tuple[Check, ...]] = {}
    for check in checks:
        case = snapshot.cases.get(check.case_id)
        if case is None:
            raise ValueError(f"check {check.check_id} is not a check of a loaded case of the snapshot")
        if case.case_id not in loaded:
            loaded[case.case_id] = case.checks()
        if check not in loaded[case.case_id]:
            raise ValueError(f"check {check.check_id} does not match an assertion of its loaded case")
        if case.state is State.INVALID:
            raise ValueError(f"check {check.check_id} belongs to an invalid case, which is never executed")
    return checks


def decide_support(case: Case, check: Check, handshake: Handshake) -> SupportDecision:
    """Decide the support for a check of `case`, in a plan.

    Raises `HandshakeRejected` when the declaration cannot be applied.
    """
    normative = case.document["normative"]
    assert isinstance(normative, dict)
    try:
        return decide(check, handshake.declaration, normative["configuration"])
    except InvalidDeclaration as error:
        raise HandshakeRejected(str(error)) from None


def not_requested(check: Check, decision: SupportDecision) -> CheckExecution:
    """Return the execution of a check that the support decision excludes from the requests."""
    return CheckExecution(check, _DECISION_STATUS[decision.applicability], decision, detail=decision.detail)


def execute(
    command: AdapterCommand,
    snapshot: Snapshot,
    checks: Sequence[Check],
    controls: ExecutionControls | None = None,
) -> SessionResult:
    """Run the checks of a snapshot in one session of an adapter.

    `checks` are checks of cases that the snapshot loaded, normally the
    checks of a selection. Probe sends requests only for the checks that
    the handshake declares applicable, in the given order, with request
    IDs that reveal nothing about the check. Raises `ValueError`, before
    starting the adapter, when a check is not exactly one of the checks
    of a loaded case, or when its case is invalid: invalid cases are never
    executed, whatever the selection.
    """
    checks = require_loaded(snapshot, checks)
    decisions: list[SupportDecision] = []

    def plan(handshake: Handshake) -> list[Subject]:
        subjects = []
        for check in checks:
            case = snapshot.cases[check.case_id]
            try:
                decision = decide_support(case, check, handshake)
            except HandshakeRejected:
                decisions.clear()
                raise
            if decision.applicability is Applicability.APPLICABLE:
                subjects.append(subject(case, check))
            decisions.append(decision)
        return subjects

    session = run_session(command, plan, controls)
    outcomes = iter(session.outcomes)
    executions = []
    for index, check in enumerate(checks):
        # Without a decision or an outcome, the session failed first.
        decision = decisions[index] if index < len(decisions) else None
        if decision is not None and decision.applicability is not Applicability.APPLICABLE:
            executions.append(not_requested(check, decision))
            continue
        outcome = next(outcomes, None) if decision is not None else None
        if outcome is None or outcome.status is ExecutionStatus.NOT_RUN:
            executions.append(CheckExecution(check, ExecutionStatus.NOT_RUN, detail=session.detail))
        else:
            executions.append(
                CheckExecution(check, outcome.status, decision, outcome.request_id, outcome.response, outcome.detail)
            )
    return SessionResult(
        command=session.command,
        controls=session.controls,
        containment=session.containment,
        offered_versions=session.offered_versions,
        status=session.status,
        detail=session.detail,
        handshake=session.handshake,
        executions=tuple(executions),
        exit_status=session.exit_status,
        terminated=session.terminated,
        stderr=session.stderr,
    )

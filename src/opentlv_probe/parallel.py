# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Execution of a saved plan, with a bounded number of its groups at the same time.

`execute_plan` verifies the bytes of a plan with the supplied snapshot, and
then runs each group as `isolation` runs a whole test execution: in its own
adapter sessions, with the same safeguards, controls, and cleanup. Each group
has a worker thread, and there are never more of them than `workers`.

The first group starts alone. Its verified handshake is the reference for all
others, so the reference does not depend on which adapter answers first.
`docs/execution-plan.md` specifies when no other group starts and how every
check is accounted for.

Like `isolation`, this module is on the conformance side of the execution
boundary. The command `run-plan` uses it, and `reporting.build_plan_report`
records its result.
"""

from __future__ import annotations

import queue
import threading
from collections import deque

from .adapter import PROTOCOL_VERSIONS, Handshake
from .execution import CheckExecution, require_loaded
from .isolation import Execution, ExecutionResult, Isolation, StopReason
from .model import Check
from .plan import read_plan, verify_plan
from .plan_execution import GroupExecution, PlanExecution, PlanStop
from .reader import Diagnostic
from .resources import ResourceControls, ResourceLimits, resolve_limits
from .session import CANCELLED, AdapterCommand, Cleanup, ExecutionControls, ExecutionStatus, containment
from .snapshot import Snapshot

_POLL = 0.05
"""Seconds between checks for a cancellation. Windows cannot interrupt a longer wait with Ctrl+C."""


class PlanRefused(ValueError):
    """A plan is invalid or does not match the snapshot, so no adapter was started."""

    def __init__(self, diagnostics: tuple[Diagnostic, ...]) -> None:
        others = f", and {len(diagnostics) - 1} more" if len(diagnostics) > 1 else ""
        super().__init__(f"the plan is not verified: {diagnostics[0]}{others}")
        self.diagnostics = diagnostics


_OWN_FAILURES = (StopReason.FINISHED, StopReason.BUDGET_EXHAUSTED)
"""The stop reasons of a group that say nothing about the other, independent groups."""


def _concerns_others(result: ExecutionResult) -> bool:
    return result.stop not in _OWN_FAILURES or any(
        session.cleanup is Cleanup.UNCONFIRMED for session in result.sessions
    )


class _PlanRun:
    """Starts the groups of one plan and collects their results.

    Only the calling thread changes this object. A worker gets its own
    `Execution` and reports with messages.
    """

    def __init__(
        self,
        command: AdapterCommand,
        snapshot: Snapshot,
        groups: tuple[tuple[Check, ...], ...],
        controls: ExecutionControls,
        isolation: Isolation,
        resources: ResourceControls,
        workers: int,
        cancel: threading.Event,
    ) -> None:
        self.command = command
        self.snapshot = snapshot
        self.groups = groups
        self.controls = controls
        self.isolation = isolation
        self.resources = resources
        self.workers = workers
        self.cancel = cancel
        self.abandoned = threading.Event()
        """Set when this run ends early by an exception, such as `KeyboardInterrupt`."""
        self.messages: queue.Queue[tuple[int, Handshake | ExecutionResult]] = queue.Queue()
        self.waiting = deque(range(len(groups)))
        self.running: dict[int, threading.Thread] = {}
        self.results: dict[int, ExecutionResult] = {}
        self.reference: Handshake | None = None
        self.stop: PlanStop | None = None
        self.detail = ""

    def run(self) -> None:
        try:
            self._launch()
            while self.running:
                try:
                    message = self.messages.get(timeout=_POLL)
                except queue.Empty:
                    pass
                else:
                    self._receive(*message)
                self._launch()
        finally:
            # After an exception, no adapter may outlive this call.
            self.abandoned.set()
            for thread in self.running.values():
                if thread.ident is not None:
                    thread.join()

    def _cancelled(self) -> bool:
        return self.cancel.is_set() or self.abandoned.is_set()

    def _halt(self, stop: PlanStop, detail: str) -> None:
        """Start no other group. The first reason stands."""
        if self.stop is None:
            self.stop, self.detail = stop, detail

    def _launch(self) -> None:
        while self.waiting and self.stop is None and len(self.running) < self.workers:
            if self._cancelled():
                self._halt(PlanStop.CANCELLED, CANCELLED)
                return
            index = self.waiting[0]
            if index > 0 and self.reference is None:
                return
            execution = Execution(
                self.command,
                self.snapshot,
                self.groups[index],
                self.controls,
                self.isolation,
                self.resources,
                reference=self.reference,
                verified=(lambda handshake: self.messages.put((0, handshake))) if index == 0 else None,
                cancelled=self._cancelled,
            )
            thread = threading.Thread(target=self._work, args=(index, execution), name=f"plan-group-{index}")
            self.running[index] = thread
            try:
                thread.start()
            except RuntimeError as error:
                del self.running[index]
                self._halt(PlanStop.GROUP_FAILED, f"group {index} could not be started: {error}")
                return
            self.waiting.popleft()

    def _work(self, index: int, execution: Execution) -> None:
        try:
            result = execution.run()
        except BaseException as error:  # Without a message, the caller would wait forever.
            result = execution.failed(error)
        self.messages.put((index, result))

    def _receive(self, index: int, message: Handshake | ExecutionResult) -> None:
        if isinstance(message, Handshake):
            self.reference = message
            return
        self.running.pop(index).join()
        self.results[index] = message
        if message.cancelled:
            self._halt(PlanStop.CANCELLED, CANCELLED)
        elif _concerns_others(message):
            why = message.detail or "Probe could not confirm that no process of it is left"
            self._halt(PlanStop.GROUP_FAILED, f"group {index} stopped with {message.stop}: {why}")

    def group(self, index: int) -> GroupExecution:
        result = self.results.get(index)
        if result is not None:
            return GroupExecution(result.executions, result)
        why = f"the group was not started: {self.detail}"
        return GroupExecution(
            tuple(CheckExecution(check, ExecutionStatus.NOT_RUN, detail=why) for check in self.groups[index]), None
        )


def execute_plan(
    command: AdapterCommand,
    snapshot: Snapshot,
    plan: bytes,
    controls: ExecutionControls | None = None,
    isolation: Isolation | None = None,
    limits: ResourceLimits | None = None,
    *,
    workers: int = 1,
    cancel: threading.Event | None = None,
) -> PlanExecution:
    """Verify a saved plan with `snapshot`, and run its groups in separate adapter sessions.

    At most `workers` groups run at the same time; the default is one after
    the other. `controls`, `isolation` with its restart budget, and `limits`
    apply to each group as `execute_sessions` applies them to its checks.

    Set `cancel` from another thread to interrupt the execution. Probe then
    starts no other group or session, ends the running adapters, and returns
    what it has. An exception such as `KeyboardInterrupt` in the calling thread
    also ends the adapters before it leaves this function.

    Raises `PlanRefused`, before starting an adapter, when the plan is invalid
    or does not match the snapshot, and `ValueError` when `workers` is not a
    positive integer.
    """
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ValueError("workers must be a positive integer")
    saved = read_plan(plan)
    verification = verify_plan(saved, snapshot)
    if verification.diagnostics:
        raise PlanRefused(verification.diagnostics)
    assert saved.document is not None
    run = _PlanRun(
        command,
        snapshot,
        tuple(require_loaded(snapshot, group) for group in verification.groups),
        controls or ExecutionControls(),
        isolation or Isolation(),
        resolve_limits(limits or ResourceLimits()),
        workers,
        cancel or threading.Event(),
    )
    run.run()
    first = run.results.get(0)
    return PlanExecution(
        plan=saved.document,
        plan_sha256=saved.sha256,
        command=command,
        controls=run.controls,
        containment=containment(),
        offered_versions=PROTOCOL_VERSIONS,
        isolation=run.isolation,
        resources=run.resources,
        workers=workers,
        stop=run.stop or PlanStop.FINISHED,
        detail=run.detail,
        handshake=None if first is None else first.handshake,
        groups=tuple(run.group(index) for index in range(len(run.groups))),
    )

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Limits of CPU time and memory, their evidence, and the confirmed cleanup of a session.

The sessions run `stub_adapter.py` as a real child process with literal
subjects, as in `test_session.py`. The limits are enforced only on Windows
and Linux, with another scope and mechanism on each, so some tests run on
one of them only.
"""

from __future__ import annotations

import os
import signal
import sys
import textwrap
import time
import unittest
import unittest.mock

from test_execution import CONTROLS, PYTHON, SHORT, alive
from test_session import COMPLETED, NOT_RUN, SUBJECTS, SessionTestCase

from opentlv_probe import AdapterCommand, ExecutionControls, ExecutionStatus, SessionStatus, session
from opentlv_probe.resources import (
    MIB,
    LimitControl,
    LimitState,
    ResourceControls,
    ResourceLimit,
    ResourceLimits,
    resolve_limits,
)
from opentlv_probe.session import Cleanup, SessionOutcome, run_session

WINDOWS, LINUX = sys.platform == "win32", sys.platform == "linux"
CPU, MEMORY = ResourceLimit.CPU_TIME, ResourceLimit.MEMORY
CRASHED, RESOURCE_LIMIT = ExecutionStatus.CRASHED, ExecutionStatus.RESOURCE_LIMIT
SECOND = ResourceLimits(cpu_time=1)
# The interpreter of the stub reserves address space for itself, so the
# memory limit is generous and the allocation exceeds it alone.
GIBIBYTE = ResourceLimits(memory=1024)
ALLOCATION = "2048"
PROCESS = session._WindowsProcess if WINDOWS else session._PosixProcess

enforced = unittest.skipUnless(WINDOWS or LINUX, "Probe has no resource limits for this platform")
windows = unittest.skipUnless(WINDOWS, "job objects exist only on Windows")
linux = unittest.skipUnless(LINUX, "the test needs the resource limits or the /proc file system of Linux")


class RequestedLimitsTest(unittest.TestCase):
    def test_values_out_of_range(self) -> None:
        for change in (
            {"cpu_time": 0},
            {"cpu_time": -1},
            {"cpu_time": 1.5},
            {"cpu_time": True},
            {"cpu_time": 2**53 // 1000 + 1},
            {"memory": 0},
            {"memory": "1"},
            {"memory": 2**33},
            {"required": None},
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                ResourceLimits(**change)  # type: ignore[arg-type]

    def test_extreme_values(self) -> None:
        self.assertEqual(ResourceLimits(), ResourceLimits(None, None, True))
        ResourceLimits(cpu_time=1, memory=1)
        ResourceLimits(cpu_time=(2**53 - 1) // 1000, memory=2**33 - 1)


class ResolutionTest(unittest.TestCase):
    def test_nothing_requested(self) -> None:
        controls = resolve_limits(ResourceLimits())
        self.assertEqual(controls, ResourceControls(None, None))
        self.assertEqual((controls.enforced, controls.refusal), (False, ""))

    @enforced
    def test_enforced_limits(self) -> None:
        for required in (True, False):
            with self.subTest(required=required):
                controls = resolve_limits(ResourceLimits(cpu_time=10, memory=512, required=required))
                scope = "process-tree" if WINDOWS else "process"
                cpu, memory = ("job-accounting", "job-memory") if WINDOWS else ("rlimit-cpu", "rlimit-as")
                self.assertEqual(controls.cpu_time, LimitControl(10_000, required, 10_000, scope, cpu, ""))
                self.assertEqual(controls.memory, LimitControl(512 * MIB, required, 512 * MIB, scope, memory, ""))
                assert controls.cpu_time is not None
                self.assertEqual(controls.cpu_time.state, LimitState.ENFORCED)
                self.assertEqual((controls.enforced, controls.refusal), (True, ""))

    def test_platform_without_limits(self) -> None:
        for required in (True, False):
            with self.subTest(required=required):
                controls = resolve_limits(ResourceLimits(cpu_time=1, memory=512, required=required), "darwin")
                detail = "Probe has no memory limit for this platform"
                self.assertEqual(controls.memory, LimitControl(512 * MIB, required, detail=detail))
                assert controls.memory is not None
                self.assertEqual(controls.memory.state, LimitState.UNAVAILABLE)
                self.assertFalse(controls.enforced)
                refusal = f"Probe has no CPU time limit for this platform; {detail}" if required else ""
                self.assertEqual(controls.refusal, refusal)

    @linux
    def test_inherited_hard_limits(self) -> None:
        import resource

        # A CPU time limit of 10 s needs a hard limit of 11 s.
        for hard, available in ((resource.RLIM_INFINITY, True), (11, True), (10, False)):
            with self.subTest(hard=hard), unittest.mock.patch("resource.getrlimit", return_value=(hard, hard)):
                controls = resolve_limits(ResourceLimits(cpu_time=10))
                self.assertEqual(controls.enforced, available)
                if not available:
                    self.assertIn("needs a hard limit of 11 s, but the inherited one is 10 s", controls.refusal)
        for hard, available in ((MIB, True), (MIB - 1, False)):
            with self.subTest(hard=hard), unittest.mock.patch("resource.getrlimit", return_value=(hard, hard)):
                self.assertEqual(resolve_limits(ResourceLimits(memory=1)).enforced, available)

    @linux
    def test_value_that_the_kernel_cannot_represent(self) -> None:
        controls = resolve_limits(ResourceLimits(cpu_time=2**35))
        self.assertFalse(controls.enforced)
        self.assertIn("exceeds the highest limit of the kernel", controls.refusal)


class LimitedSessionTestCase(SessionTestCase):
    def run_limited(
        self,
        mode: str,
        limits: ResourceLimits = ResourceLimits(),
        controls: ExecutionControls = CONTROLS,
        **parameters: str,
    ) -> SessionOutcome:
        arguments = self.arguments(mode, record=str(self.record), **parameters)
        command = AdapterCommand(PYTHON, arguments)
        return run_session(command, self.planned(SUBJECTS), controls, resolve_limits(limits))

    def assertTerminated(
        self, result: SessionOutcome, status: ExecutionStatus, events: tuple[ResourceLimit, ...]
    ) -> None:
        """The second request failed, the first response stands, and nothing is left."""
        self.assertEqual(result.status, SessionStatus.TERMINATED, result.detail)
        self.assertEqual(self.statuses(result), [COMPLETED, status, NOT_RUN], result.detail)
        self.assertEqual(result.detail, f"request 2 ended in {status}: {result.outcomes[1].detail}")
        self.assertEqual(result.limit_events, events)
        self.assertEqual(result.cleanup, Cleanup.CONFIRMED)


@enforced
class CpuTimeTest(LimitedSessionTestCase):
    def test_limit_ends_the_outstanding_request(self) -> None:
        started = time.monotonic()
        result = self.run_limited("spin", SECOND, after="1")
        self.assertTerminated(result, RESOURCE_LIMIT, (CPU,))
        self.assertIn("the CPU time limit of 1 s was reached: the adapter", result.outcomes[1].detail)
        # Probe ends the adapter on Windows, and the kernel does on Linux.
        if WINDOWS:
            self.assertIn("terminated by Probe", result.detail)
            self.assertEqual((result.exit_status, result.terminated), (None, True))
        else:
            self.assertEqual((result.exit_status, result.terminated), (-signal.SIGXCPU, False))
        self.assertLess(time.monotonic() - started, 20)

    def test_limit_during_the_handshake(self) -> None:
        result = self.run_limited("spin-handshake", SECOND)
        self.assertEqual(result.status, SessionStatus.HANDSHAKE_FAILED, result.detail)
        self.assertIn("the CPU time limit of 1 s was reached", result.detail)
        self.assertEqual((result.limit_events, result.outcomes), ((CPU,), ()))

    def test_limit_after_the_end_of_input(self) -> None:
        result = self.run_limited("spin-exit", SECOND)
        self.assertEqual(result.status, SessionStatus.EXIT_FAILED, result.detail)
        self.assertIn("the CPU time limit of 1 s was reached", result.detail)
        self.assertEqual(self.statuses(result), [COMPLETED] * 3)
        self.assertEqual(result.limit_events, (CPU,))

    def test_waiting_is_not_limited(self) -> None:
        result = self.run_limited("hang", SECOND, ExecutionControls(response_timeout=2.5), after="1")
        self.assertTerminated(result, ExecutionStatus.TIMEOUT, ())
        self.assertIn("no response within 2.5 s", result.detail)

    def test_use_of_a_descendant(self) -> None:
        # The limit is one of the process tree on Windows, and one of each
        # process on Linux, where only the descendant reaches it.
        result = self.run_limited("spin-child", SECOND, after="1")
        if WINDOWS:
            self.assertTerminated(result, RESOURCE_LIMIT, (CPU,))
        else:
            self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
            self.assertEqual(result.limit_events, ())

    @linux
    def test_kill_at_the_hard_limit_is_a_crash(self) -> None:
        result = self.run_limited("spin-ignoring-signal", SECOND, after="1")
        self.assertTerminated(result, CRASHED, ())
        self.assertEqual(result.exit_status, -signal.SIGKILL)

    @linux
    def test_signal_without_a_limit_is_a_crash(self) -> None:
        for limits, status, events in (
            (ResourceLimits(), CRASHED, ()),
            (GIBIBYTE, CRASHED, ()),
            # Another sender of the signal cannot be told from the kernel.
            (ResourceLimits(cpu_time=60), RESOURCE_LIMIT, (CPU,)),
        ):
            with self.subTest(limits):
                result = self.run_limited("raise-signal", limits, after="1", signal=str(int(signal.SIGXCPU)))
                self.assertTerminated(result, status, events)
                self.assertEqual(result.exit_status, -signal.SIGXCPU)

    @linux
    def test_inherited_signal_state_does_not_disable_the_limit(self) -> None:
        self.addCleanup(signal.signal, signal.SIGXCPU, signal.signal(signal.SIGXCPU, signal.SIG_IGN))
        self.addCleanup(signal.pthread_sigmask, signal.SIG_SETMASK, signal.pthread_sigmask(signal.SIG_BLOCK, ()))
        signal.pthread_sigmask(signal.SIG_BLOCK, (signal.SIGXCPU,))
        self.assertTerminated(self.run_limited("spin", SECOND, after="1"), RESOURCE_LIMIT, (CPU,))


@enforced
class MemoryTest(LimitedSessionTestCase):
    def test_uncaught_failed_allocation(self) -> None:
        result = self.run_limited("allocate", GIBIBYTE, after="1", size=ALLOCATION)
        # Only Windows reports that the limit was reached.
        if WINDOWS:
            self.assertTerminated(result, RESOURCE_LIMIT, (MEMORY,))
            self.assertIn("the memory limit of 1024 MiB was reached: the adapter", result.detail)
        else:
            self.assertTerminated(result, CRASHED, ())
        self.assertIn("MemoryError", result.stderr.text)
        self.assertEqual((result.exit_status, result.terminated), (1, False))

    def test_answer_after_a_failed_allocation_stands(self) -> None:
        result = self.run_limited("allocate-and-answer", GIBIBYTE, after="1", size=ALLOCATION)
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        bad_request = ExecutionStatus.BAD_REQUEST
        self.assertEqual(self.statuses(result), [COMPLETED, bad_request, bad_request])
        self.assertEqual(result.limit_events, (MEMORY,) if WINDOWS else ())

    def test_allocation_without_a_limit(self) -> None:
        result = self.run_limited("allocate", size="64")
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)


@enforced
class EvidenceTest(LimitedSessionTestCase):
    def test_limits_that_are_not_reached_change_nothing(self) -> None:
        limits = ResourceLimits(cpu_time=60, memory=4096)
        result = self.run_limited("ok", limits)
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(result.resources, resolve_limits(limits))
        self.assertEqual((result.limit_events, result.cleanup), ((), Cleanup.CONFIRMED))
        self.assertFalse(result.control_unavailable)

    def test_other_failures_keep_their_status(self) -> None:
        limits = ResourceLimits(cpu_time=60, memory=4096)
        cases = (
            ("crash", CONTROLS, CRASHED),
            ("hang", ExecutionControls(response_timeout=SHORT), ExecutionStatus.TIMEOUT),
            ("wrong-id", CONTROLS, ExecutionStatus.PROTOCOL_ERROR),
        )
        for mode, controls, status in cases:
            with self.subTest(mode):
                self.assertTerminated(self.run_limited(mode, limits, controls, after="1"), status, ())

    def test_a_timeout_after_an_event_stays_a_timeout(self) -> None:
        # The event is recorded, but it did not end the adapter.
        with unittest.mock.patch.object(PROCESS, "limit_events", return_value=(MEMORY,)):
            result = self.run_limited("hang", GIBIBYTE, ExecutionControls(response_timeout=SHORT), after="1")
        self.assertTerminated(result, ExecutionStatus.TIMEOUT, (MEMORY,))

    @linux
    def test_limits_do_not_apply_to_probe(self) -> None:
        import resource

        kinds = (resource.RLIMIT_CPU, resource.RLIMIT_AS)
        before = [resource.getrlimit(kind) for kind in kinds]
        result = self.run_limited("ok", ResourceLimits(cpu_time=60, memory=4096))
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual([resource.getrlimit(kind) for kind in kinds], before)


class UnavailableTest(LimitedSessionTestCase):
    """An adapter never runs without a limit that it should have."""

    def assertRefused(self, result: SessionOutcome, detail: str) -> None:
        self.assertEqual(result.status, SessionStatus.START_FAILED, result.detail)
        self.assertTrue(result.control_unavailable)
        self.assertIn(detail, result.detail)
        self.assertEqual((result.outcomes, result.handshake, self.handshakes), ((), None, []))
        self.assertEqual((result.exit_status, result.terminated, result.cleanup), (None, False, None))
        self.assertFalse(self.record.exists(), "the adapter ran")

    def test_required_limit(self) -> None:
        limits = resolve_limits(ResourceLimits(memory=512), "darwin")
        command = AdapterCommand(PYTHON, self.arguments("ok", record=str(self.record)))
        result = run_session(command, self.planned(SUBJECTS), CONTROLS, limits)
        self.assertRefused(result, "Probe has no memory limit for this platform")
        self.assertEqual(result.resources, limits)

    def test_best_effort_limit(self) -> None:
        limits = resolve_limits(ResourceLimits(memory=512, required=False), "darwin")
        command = AdapterCommand(PYTHON, self.arguments("ok", record=str(self.record)))
        result = run_session(command, self.planned(SUBJECTS), CONTROLS, limits)
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertFalse(result.control_unavailable)
        self.assertEqual(result.resources, limits)

    @enforced
    def test_limit_that_fails_at_the_start(self) -> None:
        # Best effort was decided before, so the limit is now required too.
        if WINDOWS:
            targets = ("_SetInformationJobObject", "_AssignProcessToJobObject")
            patches = [unittest.mock.patch.object(session, target, return_value=0) for target in targets]
        else:
            patches = [unittest.mock.patch("resource.setrlimit", side_effect=ValueError("not allowed"))]
        for number, patch in enumerate(patches):
            for required in (True, False):
                with self.subTest(number, required=required), patch:
                    limits = ResourceLimits(cpu_time=60, memory=1024, required=required)
                    result = self.run_limited("ok", limits)
                    self.assertRefused(result, "the resource limits")
                    for control in (result.resources.cpu_time, result.resources.memory):
                        assert control is not None
                        self.assertEqual((control.state, control.effective), (LimitState.UNAVAILABLE, None))
                        self.assertIn("the resource limits", control.detail)

    @enforced
    def test_missing_adapter_is_not_an_unavailable_limit(self) -> None:
        command = AdapterCommand(str(self.directory / "missing-adapter"))
        result = run_session(command, self.planned(SUBJECTS), CONTROLS, resolve_limits(SECOND))
        self.assertEqual(result.status, SessionStatus.START_FAILED, result.detail)
        self.assertFalse(result.control_unavailable)
        self.assertEqual(result.resources, resolve_limits(SECOND))
        self.assertIsNone(result.cleanup)

    @windows
    def test_enforcement_that_fails_during_the_session(self) -> None:
        # The adapter waits forever, so only the failed reading can end it.
        original = session._QueryInformationJobObject
        cases = (
            (unittest.mock.Mock(return_value=0), "cannot read the accounting of the job object"),
            (unittest.mock.Mock(side_effect=RuntimeError("defect")), "RuntimeError('defect')"),
        )
        for failing, detail in cases:
            with self.subTest(detail):
                self.handshakes.clear()

                def query(*arguments: object, failing: unittest.mock.Mock = failing) -> object:
                    # Fail once, after the handshake. The cleanup can read again.
                    return failing() if self.handshakes and not failing.called else original(*arguments)

                started = time.monotonic()
                with unittest.mock.patch.object(session, "_QueryInformationJobObject", side_effect=query):
                    result = self.run_limited("hang", ResourceLimits(cpu_time=60))
                self.assertEqual(result.status, SessionStatus.HARNESS_ERROR, result.detail)
                self.assertIn(detail, result.detail)
                self.assertEqual(self.statuses(result), [ExecutionStatus.HARNESS_ERROR, NOT_RUN, NOT_RUN])
                self.assertEqual((result.exit_status, result.terminated), (None, True))
                self.assertLess(time.monotonic() - started, 20)


class CleanupTest(LimitedSessionTestCase):
    def assertGone(self, pid: int) -> None:
        deadline = time.monotonic() + 10
        while alive(pid):
            if time.monotonic() > deadline:
                self.fail(f"the process {pid} is still running")
            time.sleep(0.05)

    def assertEnded(self, pid: int) -> None:
        """Confirmed means now, but a process leaves its job object shortly before its handle is signaled."""
        if WINDOWS:
            self.assertGone(pid)
        else:
            self.assertFalse(alive(pid))

    def test_no_process_is_left_when_the_session_returns(self) -> None:
        cases = [("ok", CONTROLS), ("crash", CONTROLS), ("hang", ExecutionControls(response_timeout=SHORT))]
        for mode, controls in cases:
            with self.subTest(mode):
                pidfile = self.directory / f"{mode}.pid"
                result = self.run_limited(mode, controls=controls, pidfile=str(pidfile))
                self.assertEqual(result.cleanup, Cleanup.CONFIRMED)
                self.assertEnded(int(pidfile.read_text(encoding="ascii")))

    @enforced
    def test_no_process_is_left_after_a_limit(self) -> None:
        pidfile = self.directory / "grandchild.pid"
        result = self.run_limited("spin", SECOND, after="1", pidfile=str(pidfile))
        self.assertEnded(int(pidfile.read_text(encoding="ascii")))
        self.assertTerminated(result, RESOURCE_LIMIT, (CPU,))

    def test_surviving_process_is_unconfirmed(self) -> None:
        # Without the kill, the grandchild survives a completed session.
        pidfile = self.directory / "grandchild.pid"
        with (
            unittest.mock.patch.object(PROCESS, "kill_tree"),
            unittest.mock.patch.object(session, "_CLEANUP", 0.3),
        ):
            result = self.run_limited("ok", pidfile=str(pidfile))
        pid = int(pidfile.read_text(encoding="ascii"))
        if not WINDOWS:  # Closing the job object already ended it.
            os.kill(pid, signal.SIGKILL)
        self.assertGone(pid)
        self.assertEqual(result.cleanup, Cleanup.UNCONFIRMED)
        # The responses stand, and the caller decides what follows.
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(self.statuses(result), [COMPLETED] * 3)

    @linux
    def test_terminated_process_that_nobody_reaps_is_not_left(self) -> None:
        # The helper leaves the process group and never waits for its child,
        # which stays in the group as a zombie after Probe killed it.
        ready = self.directory / "helper.pid"
        helper = textwrap.dedent(
            """
            import os, sys, time
            if os.fork() == 0:
                time.sleep(3600)
            os.setsid()
            with open(sys.argv[1] + ".new", "w") as file:
                file.write(str(os.getpid()))
            os.rename(sys.argv[1] + ".new", sys.argv[1])
            time.sleep(3600)
            """
        )
        adapter = textwrap.dedent(
            """
            import os, subprocess, sys, time
            null = subprocess.DEVNULL
            subprocess.Popen([sys.executable, "-c", sys.argv[1], sys.argv[2]], stdin=null, stdout=null, stderr=null)
            while not os.path.exists(sys.argv[2]):
                time.sleep(0.01)
            """
        )
        command = AdapterCommand(PYTHON, ("-c", adapter, helper, str(ready)))
        started = time.monotonic()
        result = run_session(command, self.planned(()), CONTROLS)
        elapsed = time.monotonic() - started
        pid = int(ready.read_text(encoding="ascii"))
        self.assertTrue(alive(pid), "the helper left the group, so Probe neither kills nor detects it")
        os.kill(pid, signal.SIGKILL)
        self.assertEqual(result.status, SessionStatus.HANDSHAKE_FAILED, result.detail)
        self.assertEqual(result.cleanup, Cleanup.CONFIRMED)
        self.assertLess(elapsed, session._CLEANUP)


if __name__ == "__main__":
    unittest.main()

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Execution of plans with one or more groups at the same time.

Each test runs `plan_adapter.py` as real child processes on a synthetic
snapshot with six cases. The input octets of a case are its serial, so the
files of the stub name the checks: `01` to `06`, and `06` needs a capability
that the handshake does not declare.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from collections import Counter
from pathlib import Path
from typing import Any
from unittest import mock

from helpers import SEQUENCE, SnapshotCopy, demo_assertion
from test_execution import CONTROLS, PYTHON, alive
from test_isolation import enforced
from test_report_groups import handshake

from opentlv_probe import (
    AdapterCommand,
    Cleanup,
    ExecutionControls,
    ExecutionStatus,
    HandshakeRelation,
    Isolation,
    IsolationMode,
    PlanExecution,
    PlanRefused,
    PlanStop,
    ResourceLimits,
    SessionStatus,
    StopReason,
    build_plan,
    build_plan_report,
    execute_plan,
    execute_sessions,
    isolation,
    load_snapshot,
    parallel,
    plan_text,
    report_error,
    resolve_limits,
    select,
    session,
)
from opentlv_probe.reader import read_report

ADAPTER = Path(__file__).resolve().parent / "plan_adapter.py"
COMPLETED, CRASHED = ExecutionStatus.COMPLETED, ExecutionStatus.CRASHED
HARNESS_ERROR, NOT_RUN = ExecutionStatus.HARNESS_ERROR, ExecutionStatus.NOT_RUN
NOT_APPLICABLE = ExecutionStatus.NOT_APPLICABLE
ALL_DONE = [COMPLETED] * 5 + [NOT_APPLICABLE]
DECLARED = handshake(first=[SEQUENCE])
OTHER_BUILD = {**DECLARED, "adapter": {"name": "stub-adapter", "version": "1"}}
PAIRS = ((1, 2), (3, 4), (5, 6))
SINGLES = tuple((serial,) for serial in range(1, 7))
HANG, CRASH = {"do": "hang"}, {"do": "crash"}


def together(*octets: str) -> dict[str, Any]:
    """Return actions that answer none of these requests before all of them were received."""
    return {item: {"after": [f"received-{other}" for other in octets]} for item in octets}


class PlanExecutionTest(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.copy = SnapshotCopy(cls)
        cls.copy.add_demo_domain()
        for serial in range(1, 7):
            requires = ["view-first"] if serial == 6 else None
            assertion = demo_assertion("decode", requires=requires)
            path = f"demo/cases/{cls.copy.write_demo_case(serial, [assertion])}.json"
            document = cls.copy.read(path)
            document["normative"]["input"]["octets"] = f"{serial:02x}"
            cls.copy.write(path, document)
        cls.snapshot = load_snapshot(cls.copy.root)
        cls.checks = select(cls.snapshot).checks
        assert len(cls.checks) == 6 and not cls.snapshot.defects, cls.snapshot.defects

    def setUp(self) -> None:
        self.prepare()

    def prepare(self) -> None:
        """Take an empty directory for the files of the next execution."""
        directory = tempfile.TemporaryDirectory(prefix="probe-plan-", ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def plan(self, groups: tuple[tuple[int, ...], ...]) -> bytes:
        names = [[f"demo.flat.{serial:06d}" for serial in group] for group in groups]
        return plan_text(build_plan(self.snapshot, groups=names)).encode()

    def command(self, actions: dict[str, Any] | None = None, *handshakes: dict[str, Any]) -> AdapterCommand:
        script = {"handshakes": handshakes or [DECLARED], "actions": actions or {}}
        (self.directory / "script.json").write_text(json.dumps(script), encoding="utf-8")
        return AdapterCommand(PYTHON, ("-I", str(ADAPTER), str(self.directory)))

    def run_plan(
        self,
        groups: tuple[tuple[int, ...], ...],
        actions: dict[str, Any] | None = None,
        *handshakes: dict[str, Any],
        controls: ExecutionControls = CONTROLS,
        **options: Any,
    ) -> PlanExecution:
        result = execute_plan(
            self.command(actions, *handshakes), self.snapshot, self.plan(groups), controls, **options
        )
        self.assertAccounted(result)
        return result

    def assertAccounted(self, result: PlanExecution) -> None:
        """Compare the result with what the adapters received: each check once, and no process left."""
        self.assertEqual([item.check for item in result.executions], list(self.checks))
        received = Counter(octets for requests in self.requests() for octets in requests)
        self.assertEqual(set(received.values()) - {1}, set())
        for execution in result.executions:
            octets = f"{int(execution.check.case_id[-6:]):02x}"
            if octets in received:
                self.assertNotIn(execution.status, (NOT_RUN, NOT_APPLICABLE))
            else:
                self.assertIn(execution.status, (NOT_RUN, NOT_APPLICABLE, HARNESS_ERROR))
        self.assertNoneAlive()
        self.assertReported(result)

    def assertReported(self, result: PlanExecution) -> None:
        """Every outcome of a plan has a valid report with each check once, and only a complete one can succeed."""
        report = build_plan_report(self.snapshot, result)
        self.assertIsNone(report_error(report.document))
        saved = read_report(report.to_json().encode())
        self.assertEqual([str(item) for item in saved.diagnostics], [])
        (recorded,) = json.loads(report.to_json())["implementations"]
        found = [(item["check_id"], item["execution"]["status"]) for item in recorded["checks"]]
        self.assertEqual(found, [(item.check.check_id, item.status) for item in result.executions])
        self.assertEqual("session-failed" in report.reasons, not result.complete)

    def assertNoneAlive(self) -> None:
        for file in self.directory.glob("process-*"):
            text = file.read_text(encoding="ascii")
            if text:
                self.assertFalse(alive(int(text)))

    def statuses(self, result: PlanExecution) -> list[ExecutionStatus]:
        return [execution.status for execution in result.executions]

    def processes(self) -> int:
        return len(list(self.directory.glob("process-*")))

    def requests(self) -> list[list[str]]:
        """Return the octets that each process received."""
        return [file.read_text(encoding="ascii").split() for file in sorted(self.directory.glob("requests-*"))]

    def most_live(self) -> int:
        """Return the highest number of live processes that one of them saw."""
        return max(
            int(line) for file in self.directory.glob("seen-*") for line in file.read_text(encoding="ascii").split()
        )

    def wait_for(self, *names: str) -> None:
        deadline = time.monotonic() + 30
        while not all((self.directory / name).exists() for name in names):
            if time.monotonic() > deadline:
                raise AssertionError(f"no {names}")
            time.sleep(0.01)

    def cancel_after(self, *names: str) -> threading.Event:
        """Return an event that is set when the adapters have written these files."""
        cancel = threading.Event()

        def wait() -> None:
            try:
                self.wait_for(*names)
            finally:
                cancel.set()

        thread = threading.Thread(target=wait)
        thread.start()
        self.addCleanup(thread.join)
        return cancel


class OrderTest(PlanExecutionTest):
    def test_the_default_runs_one_group_after_the_other(self) -> None:
        result = self.run_plan(PAIRS)
        self.assertEqual(self.statuses(result), ALL_DONE)
        self.assertEqual((result.stop, result.detail, result.workers), (PlanStop.FINISHED, "", 1))
        self.assertTrue(result.complete)
        self.assertEqual(self.requests(), [["01", "02"], ["03", "04"], ["05"]])
        self.assertEqual(self.most_live(), 1)

    def test_one_group_gives_the_result_of_a_sequential_execution(self) -> None:
        result = self.run_plan(((1, 2, 3, 4, 5, 6),), workers=4)
        self.prepare()
        expected = execute_sessions(self.command(), self.snapshot, self.checks, CONTROLS)
        self.assertEqual(result.executions, expected.executions)
        (group,) = result.groups
        assert group.result is not None
        self.assertEqual(group.result.session_indexes, expected.session_indexes)
        self.assertEqual(group.result.stop, expected.stop)

    def test_the_bound_is_reached_and_never_exceeded(self) -> None:
        for workers in (2, 3):
            with self.subTest(workers):
                self.prepare()
                actions = together(*("01", "02", "03")[:workers])
                result = self.run_plan(SINGLES, actions, workers=workers)
                self.assertEqual(self.statuses(result), ALL_DONE)
                self.assertEqual(self.most_live(), workers)
                self.assertEqual(self.processes(), 6)

    def test_more_workers_than_groups(self) -> None:
        result = self.run_plan(PAIRS, together("01", "03", "05"), workers=50)
        self.assertEqual(self.statuses(result), ALL_DONE)
        self.assertEqual(self.processes(), 3)

    def test_completion_in_another_order_gives_the_same_result(self) -> None:
        serial = self.run_plan(PAIRS)
        self.prepare()
        actions = {"01": {"after": ["answered-04"]}, "03": {"after": ["answered-05"]}}
        parallel_run = self.run_plan(PAIRS, actions, workers=3)
        self.assertEqual(parallel_run.executions, serial.executions)
        self.assertEqual(parallel_run.plan_digest, serial.plan_digest)
        self.assertEqual([group.executions for group in parallel_run.groups], [g.executions for g in serial.groups])
        self.assertCountEqual(self.requests(), [["01", "02"], ["03", "04"], ["05"]])

    def test_groups_that_interleave_keep_the_order_of_the_plan(self) -> None:
        result = self.run_plan(((1, 4), (2, 6), (3, 5)), workers=3)
        self.assertEqual(self.statuses(result), ALL_DONE)
        self.assertCountEqual(self.requests(), [["01", "04"], ["02"], ["03", "05"]])

    def test_each_group_has_its_own_verified_session(self) -> None:
        result = self.run_plan(PAIRS, workers=2)
        found = [[item.handshake for item in group.result.sessions] for group in result.groups if group.result]
        self.assertEqual(
            found, [[HandshakeRelation.REFERENCE], [HandshakeRelation.EQUAL], [HandshakeRelation.EQUAL]]
        )
        assert result.handshake is not None
        self.assertEqual(result.handshake.record, DECLARED)


class RefusalTest(PlanExecutionTest):
    def assertRefused(self, plan: bytes, code: str, snapshot: Any = None) -> None:
        with self.assertRaises(PlanRefused) as caught:
            execute_plan(self.command(), snapshot or self.snapshot, plan, workers=2)
        self.assertEqual(caught.exception.diagnostics[0].code, code)
        self.assertIn(code, str(caught.exception))
        self.assertEqual(self.processes(), 0)

    def test_an_invalid_plan_starts_no_adapter(self) -> None:
        plan = self.plan(PAIRS)
        self.assertRefused(b"{", "json.syntax")
        self.assertRefused(plan.replace(b"000003/decode", b"000009/decode"), "plan.order")
        document = json.loads(plan)
        document["groups"] = document["groups"][:2]
        self.assertRefused(json.dumps(document).encode(), "plan.grouping")

    def test_a_plan_for_another_snapshot_starts_no_adapter(self) -> None:
        copy = SnapshotCopy(self)
        copy.add_demo_domain()
        copy.write_demo_case(1)
        self.assertRefused(self.plan(PAIRS), "plan.snapshot", load_snapshot(copy.root))

    def test_the_number_of_workers_is_a_positive_integer(self) -> None:
        for workers in (0, -1, True, 1.5, None):
            with self.subTest(workers), self.assertRaisesRegex(ValueError, "workers"):
                execute_plan(self.command(), self.snapshot, self.plan(PAIRS), workers=workers)  # type: ignore[arg-type]
        self.assertEqual(self.processes(), 0)


class FailureTest(PlanExecutionTest):
    def test_a_crash_ends_only_its_own_group(self) -> None:
        for workers in (1, 3):
            with self.subTest(workers):
                self.prepare()
                result = self.run_plan(((1, 2), (3, 4, 5), (6,)), {"03": CRASH}, workers=workers)
                self.assertEqual(
                    self.statuses(result), [COMPLETED, COMPLETED, CRASHED, NOT_RUN, NOT_RUN, NOT_APPLICABLE]
                )
                self.assertIs(result.stop, PlanStop.FINISHED)
                self.assertFalse(result.complete)
                stops = [group.result.stop for group in result.groups if group.result]
                self.assertEqual(stops, [StopReason.FINISHED, StopReason.BUDGET_EXHAUSTED, StopReason.FINISHED])

    def test_each_group_has_the_restart_budget(self) -> None:
        actions = {"01": CRASH, "04": CRASH}
        result = self.run_plan(((1, 2, 3), (4, 5, 6)), actions, isolation=Isolation(restart_budget=1), workers=2)
        self.assertEqual(
            self.statuses(result), [CRASHED, COMPLETED, COMPLETED, CRASHED, COMPLETED, NOT_APPLICABLE]
        )
        self.assertEqual([group.result.restarts_used for group in result.groups if group.result], [1, 1])
        self.assertFalse(result.complete)

    def test_isolated_checks_do_not_exceed_the_bound(self) -> None:
        result = self.run_plan(
            ((1, 2, 3), (4, 5, 6)), together("01", "04"), isolation=Isolation(IsolationMode.CHECK), workers=2
        )
        self.assertEqual(self.statuses(result), ALL_DONE)
        self.assertEqual((self.processes(), self.most_live()), (5, 2))

    def test_a_first_group_without_a_handshake_starts_no_other(self) -> None:
        result = self.run_plan(SINGLES, None, {"type": "handshake"}, workers=3)
        self.assertEqual(self.statuses(result), [NOT_RUN] * 6)
        self.assertEqual(self.processes(), 1)
        self.assertIs(result.stop, PlanStop.GROUP_FAILED)
        self.assertIn("group 0 stopped with setup-failed", result.detail)
        self.assertIn(result.detail, result.executions[5].detail)
        self.assertIsNone(result.handshake)
        self.assertEqual([group.result is None for group in result.groups], [False] + [True] * 5)

    def test_a_changed_handshake_sends_nothing_and_starts_no_other_group(self) -> None:
        result = self.run_plan(PAIRS, None, DECLARED, OTHER_BUILD, DECLARED)
        self.assertEqual(self.statuses(result), [COMPLETED, COMPLETED, NOT_RUN, NOT_RUN, NOT_RUN, NOT_RUN])
        self.assertEqual((self.processes(), self.requests()), (2, [["01", "02"]]))
        self.assertIs(result.stop, PlanStop.GROUP_FAILED)
        self.assertIn("group 1 stopped with handshake-changed", result.detail)
        changed = result.groups[1].result
        assert changed is not None and changed.sessions[0].changed_handshake is not None
        self.assertEqual(changed.sessions[0].changed_handshake.adapter.version, "1")

    def test_a_changed_handshake_keeps_the_groups_that_run(self) -> None:
        result = self.run_plan(PAIRS, {"01": {"after": ["process-1"]}}, DECLARED, OTHER_BUILD, workers=2)
        self.assertEqual(self.statuses(result), [COMPLETED, COMPLETED, NOT_RUN, NOT_RUN, NOT_RUN, NOT_RUN])
        self.assertIs(result.stop, PlanStop.GROUP_FAILED)

    def test_an_unconfirmed_cleanup_starts_no_other_group(self) -> None:
        start = session._start

        def surviving(*arguments: Any) -> Any:
            process = start(*arguments)
            confirm = process.confirm
            process.confirm = lambda timeout: (confirm(timeout), Cleanup.UNCONFIRMED)[1]
            return process

        with mock.patch.object(session, "_start", surviving):
            result = self.run_plan(PAIRS)
        self.assertEqual(self.statuses(result), [COMPLETED, COMPLETED] + [NOT_RUN] * 4)
        self.assertIs(result.stop, PlanStop.GROUP_FAILED)
        self.assertIn("could not confirm", result.detail)

    def test_a_defect_of_a_worker_is_an_error_and_not_an_unsent_check(self) -> None:
        account = isolation.Execution._account

        def broken(execution: Any, number: int, planned: Any, outcome: Any) -> int:
            if execution.checks[0].case_id.endswith("3"):
                raise RuntimeError("no result")
            return account(execution, number, planned, outcome)

        with mock.patch.object(isolation.Execution, "_account", broken):
            result = self.run_plan(PAIRS)
        self.assertEqual(
            self.statuses(result), [COMPLETED, COMPLETED, HARNESS_ERROR, HARNESS_ERROR, NOT_RUN, NOT_RUN]
        )
        self.assertIn("RuntimeError('no result')", result.detail)
        self.assertIs(result.stop, PlanStop.GROUP_FAILED)

    def without_thread(self, name: str) -> Any:
        start = threading.Thread.start

        def refused(thread: threading.Thread) -> None:
            if thread.name == name:
                raise RuntimeError("can't start new thread")
            start(thread)

        return mock.patch.object(threading.Thread, "start", refused)

    def test_a_worker_that_cannot_start_leaves_its_checks_unsent(self) -> None:
        with self.without_thread("plan-group-1"):
            result = self.run_plan(PAIRS, workers=2)
        self.assertEqual(self.statuses(result), [COMPLETED, COMPLETED] + [NOT_RUN] * 4)
        self.assertEqual(self.processes(), 1)
        self.assertIn("group 1 could not be started", result.detail)

    def test_a_session_without_its_threads_ends_its_adapter(self) -> None:
        with self.without_thread("adapter-stderr"):
            result = self.run_plan(PAIRS, workers=2)
        self.assertEqual(self.statuses(result), [NOT_RUN] * 6)
        failed = result.groups[0].result
        assert failed is not None
        self.assertEqual((failed.stop, failed.sessions[0].cleanup), (StopReason.HARNESS_ERROR, Cleanup.CONFIRMED))


class ControlTest(PlanExecutionTest):
    def test_a_timeout_applies_in_each_group(self) -> None:
        controls = ExecutionControls(handshake_timeout=30, response_timeout=3, exit_timeout=30)
        result = self.run_plan(PAIRS, {"01": HANG, "04": HANG}, controls=controls, workers=3)
        timeout = ExecutionStatus.TIMEOUT
        self.assertEqual(self.statuses(result), [timeout, NOT_RUN, COMPLETED, timeout, COMPLETED, NOT_APPLICABLE])

    @enforced
    def test_a_limit_applies_to_each_adapter(self) -> None:
        result = self.run_plan(
            PAIRS, {"01": {"do": "spin"}, "03": {"do": "spin"}}, limits=ResourceLimits(cpu_time=1), workers=3
        )
        limited = ExecutionStatus.RESOURCE_LIMIT
        self.assertEqual(self.statuses(result), [limited, NOT_RUN, limited, NOT_RUN, COMPLETED, NOT_APPLICABLE])

    def test_an_unavailable_limit_starts_no_adapter(self) -> None:
        with mock.patch.object(parallel, "resolve_limits", lambda limits: resolve_limits(limits, "darwin")):
            result = self.run_plan(PAIRS, limits=ResourceLimits(cpu_time=1), workers=3)
        self.assertEqual(self.statuses(result), [NOT_RUN] * 6)
        self.assertEqual(self.processes(), 0)
        self.assertIn("control-unavailable", result.detail)


class CancellationTest(PlanExecutionTest):
    def test_a_cancellation_keeps_the_results_and_ends_the_adapters(self) -> None:
        cancel = self.cancel_after("received-02", "received-03")
        started = time.monotonic()
        result = self.run_plan(PAIRS, {"02": HANG, "03": HANG}, workers=2, cancel=cancel)
        self.assertLess(time.monotonic() - started, 25)
        self.assertEqual(
            self.statuses(result), [COMPLETED, HARNESS_ERROR, HARNESS_ERROR, NOT_RUN, NOT_RUN, NOT_RUN]
        )
        self.assertIsNotNone(result.executions[0].response)
        self.assertEqual(result.executions[1].detail, "the execution was cancelled")
        self.assertEqual((result.stop, result.detail), (PlanStop.CANCELLED, "the execution was cancelled"))
        self.assertFalse(result.complete)
        self.assertIsNone(result.groups[2].result)
        for group in result.groups[:2]:
            assert group.result is not None
            self.assertTrue(group.result.cancelled)
            (only,) = group.result.sessions
            self.assertEqual((only.status, only.cleanup), (SessionStatus.HARNESS_ERROR, Cleanup.CONFIRMED))

    def test_a_cancellation_uses_no_restart(self) -> None:
        cancel = self.cancel_after("received-01")
        result = self.run_plan(PAIRS, {"01": HANG}, isolation=Isolation(restart_budget=5), cancel=cancel)
        self.assertEqual(self.statuses(result), [HARNESS_ERROR] + [NOT_RUN] * 5)
        self.assertEqual(self.processes(), 1)

    def test_a_cancellation_before_the_start(self) -> None:
        cancel = threading.Event()
        cancel.set()
        result = self.run_plan(PAIRS, workers=3, cancel=cancel)
        self.assertEqual(self.statuses(result), [NOT_RUN] * 6)
        self.assertEqual((result.stop, self.processes()), (PlanStop.CANCELLED, 0))

    def test_a_cancellation_after_the_end_changes_nothing(self) -> None:
        cancel = threading.Event()
        result = self.run_plan(PAIRS, cancel=cancel)
        cancel.set()
        self.assertEqual((result.stop, result.complete), (PlanStop.FINISHED, True))

    def test_an_interrupted_caller_leaves_no_adapter(self) -> None:
        def interrupted(run: Any, index: int, message: Any) -> None:
            self.wait_for("received-01")
            raise KeyboardInterrupt

        with mock.patch.object(parallel._PlanRun, "_receive", interrupted), self.assertRaises(KeyboardInterrupt):
            execute_plan(self.command({"01": HANG}), self.snapshot, self.plan(PAIRS), CONTROLS, workers=2)
        self.assertEqual(self.processes(), 1)
        self.assertNoneAlive()
        names = [thread.name for thread in threading.enumerate()]
        self.assertFalse([name for name in names if name.startswith("plan-group")], sys.platform)


if __name__ == "__main__":
    unittest.main()

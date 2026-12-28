# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Bounded execution of adapter sessions with the Probe-owned stub adapter.

Every test starts `stub_adapter.py` as a real child process with the base
interpreter of the running Python, against the checks of the pinned example
collection, including its deprecated case.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import os
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

from helpers import DIGEST_EXAMPLE_2, EXAMPLE_LOG, SNAPSHOT, SnapshotCopy

from opentlv_probe import (
    AdapterCommand,
    Applicability,
    Collection,
    ExecutionControls,
    ExecutionStatus,
    Request,
    SelectionPolicy,
    SessionResult,
    SessionStatus,
    State,
    SupportDecision,
    execute,
    load_snapshot,
    select,
)
from opentlv_probe.execution import subject

STUB = Path(__file__).resolve().parent / "stub_adapter.py"
# The stub needs only the standard library. A virtual environment's python
# on Windows is a launcher that runs the base interpreter as a child and
# holds its standard streams, so the stub runs on the base interpreter.
PYTHON = getattr(sys, "_base_executable", sys.executable)
FIXED = "urn:opentlv:corpus:standard:fixed:1"
CONTROLS = ExecutionControls(handshake_timeout=30, response_timeout=30, exit_timeout=30)
SHORT = 0.5


def stub_handshake(**standard: Any) -> dict[str, Any]:
    return {
        "type": "handshake",
        "version": 1,
        "adapter": {"name": "stub-adapter", "version": "0"},
        "implementation": {"name": "stub-implementation", "version": "0"},
        "standards": [
            {
                "ref": FIXED,
                "rules": ["flat"],
                "requests": [{"operation": "decode", "strictness": "strict", "view": "sequence"}],
                "configurations": True,
                "capabilities": [],
                **standard,
            }
        ],
        "limits": {"complete": True, "known": []},
    }


def alive(pid: int) -> bool:
    """Whether a process exists and has not terminated."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        synchronize, query = 0x00100000, 0x1000
        handle = kernel32.OpenProcess(synchronize | query, False, pid)
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
    except OSError:
        return True
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


class ExecutionTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshot = load_snapshot(SNAPSHOT, Collection.EXAMPLE)
        cls.checks = select(cls.snapshot, SelectionPolicy(include_deprecated=True)).checks
        assert len(cls.checks) == 3

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-execution-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def run_stub(self, mode: str, controls: ExecutionControls = CONTROLS, **parameters: str) -> SessionResult:
        arguments = ("-I", str(STUB), mode, *(f"{name}={value}" for name, value in parameters.items()))
        return execute(AdapterCommand(PYTHON, arguments), self.snapshot, self.checks, controls)

    def handshake_file(self, handshake: dict[str, Any]) -> str:
        path = self.directory / "handshake.json"
        path.write_text(json.dumps(handshake), encoding="utf-8")
        return str(path)

    def statuses(self, result: SessionResult) -> list[ExecutionStatus]:
        return [execution.status for execution in result.executions]

    def assertTerminatedAfterFirst(self, result: SessionResult, status: ExecutionStatus) -> None:
        self.assertEqual(result.status, SessionStatus.TERMINATED, result.detail)
        self.assertEqual(self.statuses(result), [status, ExecutionStatus.NOT_RUN, ExecutionStatus.NOT_RUN])
        self.assertEqual(result.executions[0].request_id, "1")
        self.assertIsNone(result.executions[0].response)
        self.assertIn(f"request 1 ended in {status}", result.detail)


class SessionTest(ExecutionTestCase):
    def test_completed_session(self) -> None:
        result = self.run_stub("ok")
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(self.statuses(result), [ExecutionStatus.COMPLETED] * 3)
        self.assertEqual([execution.check for execution in result.executions], list(self.checks))
        self.assertEqual([execution.request_id for execution in result.executions], ["1", "2", "3"])
        for execution in result.executions:
            assert execution.response is not None and execution.decision is not None
            self.assertEqual(execution.response.observation, {"outcome": "accept", "elements": []})
            self.assertEqual(execution.decision.applicability, Applicability.APPLICABLE)
        assert result.handshake is not None
        self.assertEqual(result.handshake.adapter.name, "stub-adapter")
        self.assertEqual(result.handshake.limits.ids, {"value-length"})
        self.assertFalse(result.handshake.limits.complete)
        self.assertEqual(result.exit_status, 0)
        self.assertFalse(result.terminated)

    def test_effective_controls(self) -> None:
        result = self.run_stub("ok")
        self.assertEqual(result.controls, CONTROLS)
        self.assertEqual(result.containment, "job-object" if sys.platform == "win32" else "process-group")
        self.assertEqual(result.offered_versions, (1,))
        self.assertEqual(ExecutionControls(), ExecutionControls(30.0, 30.0, 10.0, 4 * 1024 * 1024, 64 * 1024))

    def test_controls_must_be_positive(self) -> None:
        for change in (
            {"handshake_timeout": 0},
            {"response_timeout": -1},
            {"exit_timeout": True},
            {"record_limit": 0},
            {"record_limit": 1.5},
            {"stderr_limit": "1"},
        ):
            with self.subTest(change), self.assertRaises(ValueError):
                ExecutionControls(**change)

    def test_requests_carry_only_the_subject(self) -> None:
        record = self.directory / "stdin.jsonl"
        result = self.run_stub("ok", record=str(record))
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        data = record.read_bytes()
        self.assertTrue(data.endswith(b"\n"))
        self.assertNotIn(b"\r", data)
        lines = [json.loads(line) for line in data.splitlines()]
        self.assertEqual(lines[0], {"type": "hello", "versions": [1]})
        self.assertEqual(len(lines), 4)
        for check, request in zip(self.checks, lines[1:]):
            case = self.snapshot.cases[check.case_id]
            self.assertEqual(set(request), {"type", "id", "standard", "configuration", "input", "request"})
            members = {name: request[name] for name in request if name not in ("type", "id")}
            self.assertEqual(members, dataclasses.asdict(subject(case, check)))
        # Nothing of an expectation, an identity, or the informative part leaks.
        for text in ("expect", "elements", "outcome", "clauses", "informative", "example.case", "sha256:", "key"):
            with self.subTest(text):
                self.assertNotIn(text.encode(), data)

    def test_carriage_return_before_line_feed(self) -> None:
        result = self.run_stub("crlf")
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(self.statuses(result), [ExecutionStatus.COMPLETED] * 3)

    def test_unsupported_responses(self) -> None:
        result = self.run_stub("unsupported")
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(self.statuses(result), [ExecutionStatus.UNSUPPORTED] * 3)
        declared, undeclared, conflict = (execution.response for execution in result.executions)
        assert declared is not None and undeclared is not None and conflict is not None
        self.assertEqual((declared.cause, declared.limit, declared.native_code), ("limit", "value-length", "E2BIG"))
        self.assertFalse(declared.undeclared_limit or declared.conflict)
        self.assertTrue(undeclared.undeclared_limit)
        self.assertFalse(undeclared.conflict)
        self.assertEqual(result.executions[1].detail, "too deep")
        self.assertTrue(conflict.conflict)
        self.assertFalse(conflict.undeclared_limit)

    def test_bad_request_continues_the_session(self) -> None:
        result = self.run_stub("bad-request")
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(self.statuses(result), [ExecutionStatus.BAD_REQUEST] * 3)


class SupportDecisionTest(ExecutionTestCase):
    def test_configurations_and_capabilities_decide_before_execution(self) -> None:
        # Case 1 has a 2-octet tag, case 2 an 8-octet tag, and case 3 a 1-octet tag.
        widths = {"properties": {"tag": {"properties": {"width": {"enum": [1, 8]}}}}}
        record = self.directory / "stdin.jsonl"
        result = self.run_stub(
            "ok", handshake=self.handshake_file(stub_handshake(configurations=widths)), record=str(record)
        )
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(
            self.statuses(result), [ExecutionStatus.UNSUPPORTED, ExecutionStatus.COMPLETED, ExecutionStatus.COMPLETED]
        )
        first = result.executions[0]
        self.assertIsNone(first.request_id)
        assert first.decision is not None
        self.assertEqual(first.decision.applicability, Applicability.UNSUPPORTED)
        self.assertEqual([execution.request_id for execution in result.executions[1:]], ["1", "2"])
        self.assertEqual(len(record.read_bytes().splitlines()), 3)

    def test_outcomes_belong_to_the_applicable_checks(self) -> None:
        widths = {"properties": {"tag": {"properties": {"width": {"enum": [1, 8]}}}}}
        result = self.run_stub("crash", handshake=self.handshake_file(stub_handshake(configurations=widths)))
        self.assertEqual(result.status, SessionStatus.TERMINATED, result.detail)
        self.assertEqual(
            self.statuses(result), [ExecutionStatus.UNSUPPORTED, ExecutionStatus.CRASHED, ExecutionStatus.NOT_RUN]
        )
        self.assertEqual([execution.request_id for execution in result.executions], [None, "1", None])
        self.assertIsNone(result.executions[2].decision)

    def test_session_without_applicable_checks(self) -> None:
        handshake = stub_handshake(ref="urn:opentlv:corpus:standard:other:1")
        result = self.run_stub("ok", handshake=self.handshake_file(handshake))
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(self.statuses(result), [ExecutionStatus.UNSUPPORTED] * 3)
        self.assertEqual(result.exit_status, 0)


class HandshakeFailureTest(ExecutionTestCase):
    def assertHandshakeFailed(self, result: SessionResult, detail: str) -> None:
        self.assertEqual(result.status, SessionStatus.HANDSHAKE_FAILED, result.detail)
        self.assertIn(detail, result.detail)
        self.assertEqual(self.statuses(result), [ExecutionStatus.NOT_RUN] * 3)
        for execution in result.executions:
            self.assertIsNone(execution.decision)
            self.assertIsNone(execution.request_id)

    def test_start_failure(self) -> None:
        command = AdapterCommand(str(self.directory / "missing-adapter"))
        result = execute(command, self.snapshot, self.checks, CONTROLS)
        self.assertEqual(result.status, SessionStatus.START_FAILED)
        self.assertIn("cannot start the adapter", result.detail)
        self.assertEqual(self.statuses(result), [ExecutionStatus.NOT_RUN] * 3)
        self.assertIsNone(result.handshake)
        self.assertIsNone(result.exit_status)
        self.assertFalse(result.terminated)

    def test_no_common_version(self) -> None:
        result = self.run_stub("no-version")
        self.assertHandshakeFailed(result, "closed standard output and exited with status 3 before the handshake")
        self.assertIn("no common protocol version", result.stderr.text)
        self.assertEqual(result.exit_status, 3)
        self.assertFalse(result.terminated)

    def test_banner_on_standard_output(self) -> None:
        result = self.run_stub("banner")
        self.assertHandshakeFailed(result, "not a strict JSON record")
        self.assertIn("stub-adapter 0 starting", result.detail)
        self.assertTrue(result.terminated)

    def test_handshake_timeout(self) -> None:
        controls = ExecutionControls(handshake_timeout=SHORT)
        result = self.run_stub("slow-handshake", controls)
        self.assertHandshakeFailed(result, "no handshake within 0.5 s")
        self.assertTrue(result.terminated)
        self.assertIsNone(result.exit_status)

    def test_invalid_declarations(self) -> None:
        standard = stub_handshake()["standards"][0]
        cases = {
            "version 2": (dict(stub_handshake(), version=2), "version 2, which hello did not offer"),
            "schema": (dict(stub_handshake(), standards=[]), "invalid handshake"),
            "repeated standard": (dict(stub_handshake(), standards=[standard, standard]), "repeats the standard"),
            "repeated limit": (
                dict(stub_handshake(), limits={"complete": True, "known": [{"id": "a", "description": "b"}] * 2}),
                "repeats the limit a",
            ),
            "external schema": (
                stub_handshake(configurations={"$ref": "https://example.com/schema"}),
                "refers outside itself",
            ),
            "invalid schema": (stub_handshake(configurations={"type": 3}), "configuration schema of"),
            "unresolvable schema": (
                stub_handshake(configurations={"$ref": "#/$defs/missing"}),
                "cannot be applied",
            ),
        }
        for name, (handshake, detail) in cases.items():
            with self.subTest(name):
                result = self.run_stub("ok", handshake=self.handshake_file(handshake))
                self.assertHandshakeFailed(result, detail)


class RequestFailureTest(ExecutionTestCase):
    def test_protocol_errors(self) -> None:
        cases = {
            "contaminate": "not a strict JSON record",
            "invalid-response": "invalid response",
            "verdict": "invalid response",
            "wrong-id": "answers request 'x1', not the outstanding '1'",
            "undeclared-limit-id": "names the undeclared limit 'tag-width'",
        }
        for mode, detail in cases.items():
            with self.subTest(mode):
                result = self.run_stub(mode)
                self.assertTerminatedAfterFirst(result, ExecutionStatus.PROTOCOL_ERROR)
                self.assertIn(detail, result.executions[0].detail)
                self.assertTrue(result.terminated)

    def test_overlong_record(self) -> None:
        controls = ExecutionControls(record_limit=1024)
        result = self.run_stub("overlong", controls, size="4096")
        self.assertTerminatedAfterFirst(result, ExecutionStatus.PROTOCOL_ERROR)
        self.assertIn("exceeds the record limit of 1024 bytes", result.detail)

    def test_overlong_record_without_line_feed_is_detected_at_the_bound(self) -> None:
        controls = ExecutionControls(response_timeout=30, record_limit=1024)
        started = time.monotonic()
        result = self.run_stub("overlong-unterminated", controls, size=str(4 * 1024 * 1024))
        self.assertTerminatedAfterFirst(result, ExecutionStatus.PROTOCOL_ERROR)
        self.assertLess(time.monotonic() - started, 20)

    def test_crashes(self) -> None:
        cases = {
            "crash": "closed standard output and exited with status 70",
            "crash-partial": "closed standard output inside a record and exited with status 71",
        }
        for mode, detail in cases.items():
            with self.subTest(mode):
                result = self.run_stub(mode)
                self.assertTerminatedAfterFirst(result, ExecutionStatus.CRASHED)
                self.assertIn(detail, result.detail)
                self.assertFalse(result.terminated)
        self.assertIn("internal error", self.run_stub("crash").stderr.text)

    def test_closed_standard_output(self) -> None:
        result = self.run_stub("close-stdout")
        self.assertTerminatedAfterFirst(result, ExecutionStatus.CRASHED)
        self.assertIn("closed standard output", result.detail)
        self.assertTrue(result.terminated)

    def test_standard_input_closed_early(self) -> None:
        # The adapter stays alive but stops reading: Probe reports the
        # failed write at once instead of waiting for the response timeout.
        started = time.monotonic()
        result = self.run_stub("close-stdin")
        self.assertTerminatedAfterFirst(result, ExecutionStatus.PROTOCOL_ERROR)
        self.assertIn("cannot write the request to the adapter's standard input", result.detail)
        self.assertTrue(result.terminated)
        self.assertLess(time.monotonic() - started, 20)

    def test_timeout(self) -> None:
        controls = ExecutionControls(response_timeout=SHORT)
        result = self.run_stub("hang", controls)
        self.assertTerminatedAfterFirst(result, ExecutionStatus.TIMEOUT)
        self.assertIn("no response within 0.5 s", result.detail)
        self.assertTrue(result.terminated)
        self.assertIsNone(result.exit_status)


class ExitFailureTest(ExecutionTestCase):
    def assertExitFailed(self, result: SessionResult, detail: str) -> None:
        self.assertEqual(result.status, SessionStatus.EXIT_FAILED, result.detail)
        self.assertIn(detail, result.detail)
        # The responses received before the end of input are kept.
        self.assertEqual(self.statuses(result), [ExecutionStatus.COMPLETED] * 3)

    def test_no_exit_after_end_of_input(self) -> None:
        result = self.run_stub("ignore-eof", ExecutionControls(exit_timeout=SHORT))
        self.assertExitFailed(result, "did not exit within 0.5 s after the end of input")
        self.assertTrue(result.terminated)

    def test_nonzero_exit(self) -> None:
        result = self.run_stub("exit-nonzero")
        self.assertExitFailed(result, "exited with status 5 after the end of input")
        self.assertEqual(result.exit_status, 5)

    def test_output_after_end_of_input(self) -> None:
        self.assertExitFailed(self.run_stub("trailing-output"), "wrote to standard output after the end of input")


class StreamBoundTest(ExecutionTestCase):
    def test_simultaneous_pressure_on_both_pipes(self) -> None:
        size = 1024 * 1024
        controls = ExecutionControls(record_limit=size + 1024, stderr_limit=4096)
        result = self.run_stub("both-streams", controls, size=str(size))
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(self.statuses(result), [ExecutionStatus.COMPLETED] * 3)
        self.assertEqual(result.stderr.size, 3 * size)
        self.assertTrue(result.stderr.truncated)
        self.assertEqual(result.stderr.data, b"e" * controls.stderr_limit)

    def test_full_standard_error_does_not_block_standard_output(self) -> None:
        # Each request writes 1 MiB to standard error before its response,
        # far more than a pipe buffer holds.
        size = 1024 * 1024
        controls = ExecutionControls(response_timeout=30, stderr_limit=4096)
        result = self.run_stub("stderr-flood", controls, size=str(size))
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(self.statuses(result), [ExecutionStatus.COMPLETED] * 3)
        self.assertEqual(result.stderr.size, 3 * size)
        self.assertTrue(result.stderr.truncated)
        self.assertEqual(len(result.stderr.data), 4096)
        self.assertTrue(result.stderr.data.endswith(b"e\n"))

    def test_small_standard_error_is_kept_whole(self) -> None:
        result = self.run_stub("no-version")
        self.assertFalse(result.stderr.truncated)
        self.assertEqual(result.stderr.size, len(result.stderr.data))


class CleanupTest(ExecutionTestCase):
    def grandchild(self, pidfile: Path) -> int:
        return int(pidfile.read_text(encoding="ascii"))

    def assertGone(self, pid: int) -> None:
        deadline = time.monotonic() + 10
        while alive(pid):
            if time.monotonic() > deadline:
                self.fail(f"the grandchild {pid} outlived the session")
            time.sleep(0.05)

    def test_descendants_of_a_completed_session_are_killed(self) -> None:
        pidfile = self.directory / "grandchild.pid"
        result = self.run_stub("ok", pidfile=str(pidfile))
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(result.exit_status, 0)
        self.assertGone(self.grandchild(pidfile))

    def test_descendants_of_a_terminated_session_are_killed(self) -> None:
        pidfile = self.directory / "grandchild.pid"
        result = self.run_stub("hang", ExecutionControls(response_timeout=SHORT), pidfile=str(pidfile))
        self.assertTerminatedAfterFirst(result, ExecutionStatus.TIMEOUT)
        self.assertGone(self.grandchild(pidfile))

    def test_crash_with_standard_output_held_by_a_descendant(self) -> None:
        # The grandchild keeps standard output open after the adapter exits.
        pidfile = self.directory / "grandchild.pid"
        result = self.run_stub("crash", pidfile=str(pidfile))
        self.assertTerminatedAfterFirst(result, ExecutionStatus.CRASHED)
        self.assertIn("the adapter exited with status 70", result.detail)
        self.assertEqual(result.exit_status, 70)
        self.assertGone(self.grandchild(pidfile))


class HarnessErrorTest(ExecutionTestCase):
    def test_request_that_probe_cannot_build(self) -> None:
        # A request that would be invalid is never sent: the failure is
        # Probe's, not the adapter's.
        case = self.snapshot.cases[self.checks[0].case_id]
        document = copy.deepcopy(case.document)
        document["normative"]["standard"]["extra"] = "x"
        cases = dict(self.snapshot.cases, **{case.case_id: dataclasses.replace(case, document=document)})
        snapshot = dataclasses.replace(self.snapshot, cases=cases)
        record = self.directory / "stdin.jsonl"
        arguments = ("-I", str(STUB), "ok", f"record={record}")
        result = execute(AdapterCommand(PYTHON, arguments), snapshot, self.checks, CONTROLS)
        self.assertEqual(result.status, SessionStatus.HARNESS_ERROR, result.detail)
        self.assertEqual(
            self.statuses(result), [ExecutionStatus.HARNESS_ERROR, ExecutionStatus.NOT_RUN, ExecutionStatus.NOT_RUN]
        )
        self.assertIn("is invalid", result.executions[0].detail)
        self.assertTrue(result.terminated)
        self.assertEqual(len(record.read_bytes().splitlines()), 1)

    def test_defect_in_the_support_decision(self) -> None:
        # The decision already made is kept, and no request is sent.
        unsupported = SupportDecision(Applicability.UNSUPPORTED, "no")
        with unittest.mock.patch("opentlv_probe.execution.decide", side_effect=[unsupported, RuntimeError("defect")]):
            result = self.run_stub("ok")
        self.assertEqual(result.status, SessionStatus.HARNESS_ERROR, result.detail)
        self.assertEqual(
            self.statuses(result), [ExecutionStatus.UNSUPPORTED, ExecutionStatus.NOT_RUN, ExecutionStatus.NOT_RUN]
        )
        self.assertEqual([execution.decision for execution in result.executions], [unsupported, None, None])


class ArgumentTest(ExecutionTestCase):
    """Checks that execute() refuses before it starts the adapter."""

    def assertRefused(self, snapshot: Any, checks: Any, message: str) -> None:
        with self.assertRaises(ValueError) as caught:
            execute(AdapterCommand(str(self.directory / "never-started")), snapshot, checks, CONTROLS)
        self.assertIn(message, str(caught.exception))

    def test_checks_must_belong_to_the_snapshot(self) -> None:
        self.assertRefused(load_snapshot(SNAPSHOT), self.checks, "is not a check of a loaded case")

    def test_checks_must_match_an_assertion_of_their_case(self) -> None:
        check = self.checks[0]
        for change in (
            {"key": "other"},
            {"digest": "sha256:" + "0" * 64},
            {"request": Request("decode", "strict", "first")},
            {"requires": frozenset({"view-first"})},
            {"standard_ref": "urn:opentlv:corpus:standard:other:1"},
            {"state": State.DEPRECATED},
            {"collection": Collection.CONFORMANCE},
        ):
            with self.subTest(change):
                self.assertRefused(self.snapshot, [dataclasses.replace(check, **change)], "does not match an assertion")

    def test_invalid_cases_are_never_executed(self) -> None:
        copy = SnapshotCopy(self)
        copy.append_event(
            EXAMPLE_LOG, event="invalidate", case="example.case.000002", digest=DIGEST_EXAMPLE_2, reason="incorrect"
        )
        snapshot = load_snapshot(copy.root, Collection.EXAMPLE)
        invalid = snapshot.cases["example.case.000002"].checks()
        self.assertEqual(invalid[0].state, State.INVALID)
        self.assertRefused(snapshot, invalid, "belongs to an invalid case")


if __name__ == "__main__":
    unittest.main()

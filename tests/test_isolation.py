# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Isolation of checks, continuation after a failure, and the evidence of the sessions.

Each execution runs `stub_adapter.py` as real child processes on a
synthetic snapshot with three checks, a, b, and c, and writes report version
4, which the schema and the offline reader must accept. The expected sessions,
statuses, stop reasons, and exit codes are those of the table of examples in
`docs/adapter-isolation.md`.
"""

from __future__ import annotations

import copy
import io
import json
import re
import sys
import tempfile
import unittest
import unittest.mock
from collections.abc import Callable
from pathlib import Path
from typing import Any

from helpers import SEQUENCE, SnapshotCopy, demo_assertion
from stub_adapter import HANDSHAKE as STUB_HANDSHAKE
from test_execution import CONTROLS, PYTHON, SHORT, STUB
from test_reader import encode, setter
from test_report_groups import OTHER, handshake
from test_run import KNOWN_DEFECTS_1, REVIEW, STUB_IMPLEMENTATION

from opentlv_probe import (
    AdapterCommand,
    CiReason,
    ExecutionControls,
    ExecutionStatus,
    KnownDefects,
    Report,
    SelectionPolicy,
    build_report,
    execute,
    isolation,
    load_known_defects,
    load_snapshot,
    report_error,
    select,
    session,
)
from opentlv_probe.cli import main
from opentlv_probe.isolation import (
    ExecutionResult,
    HandshakeRelation,
    Isolation,
    IsolationMode,
    SessionStart,
    StopReason,
    execute_sessions,
)
from opentlv_probe.provenance import preflight
from opentlv_probe.reader import ReadStatus, pointer, read_report, reason_paths
from opentlv_probe.resources import ControlUnavailable, ResourceLimit, ResourceLimits, resolve_limits
from opentlv_probe.session import Cleanup
from opentlv_probe.views import check_view, run_view

EMPTY = {"outcome": "accept", "elements": []}
CHECK, NONE = IsolationMode.CHECK, IsolationMode.NONE
COMPLETED, CRASHED, NOT_RUN = ExecutionStatus.COMPLETED, ExecutionStatus.CRASHED, ExecutionStatus.NOT_RUN
SHORT_RESPONSE = ExecutionControls(handshake_timeout=30, response_timeout=SHORT, exit_timeout=30)
CONTRACT = Path(__file__).resolve().parents[1] / "docs" / "adapter-isolation.md"
enforced = unittest.skipUnless(sys.platform in ("win32", "linux"), "Probe has no resource limits for this platform")


class IsolationTestCase(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.copy = SnapshotCopy(cls)
        cls.copy.add_demo_domain()
        for serial in (1, 2, 3):
            cls.copy.write_demo_case(serial, [demo_assertion("decode", result=EMPTY)])
        cls.snapshot = load_snapshot(cls.copy.root)
        cls.selection = select(cls.snapshot)
        assert len(cls.selection.checks) == 3 and not cls.snapshot.defects

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-isolation-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.record = self.directory / "stdin.jsonl"
        self.scripts = self.directory / "sessions.json"

    def write(self, name: str, value: Any) -> str:
        path = self.directory / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def run_sessions(
        self,
        *scripts: list[str],
        mode: IsolationMode = NONE,
        budget: int = 0,
        controls: ExecutionControls = CONTROLS,
        limits: ResourceLimits | None = None,
        declared: dict[str, Any] | None = None,
    ) -> ExecutionResult:
        """Run the three checks. Each of `scripts` has the mode and the parameters of one adapter process."""
        for path in (self.record, self.scripts.with_name("sessions.json.started")):
            path.unlink(missing_ok=True)
        path = self.write("handshake.json", declared or handshake(first=[SEQUENCE]))
        script = self.write("sessions.json", list(scripts) or [["ok"]])
        arguments = ("-I", str(STUB), "ok", f"handshake={path}", f"record={self.record}", f"sessions={script}")
        command = AdapterCommand(PYTHON, arguments)
        return execute_sessions(
            command, self.snapshot, self.selection.checks, controls, Isolation(mode, budget), limits
        )

    def started(self) -> int:
        """Return the number of adapter processes."""
        path = self.scripts.with_name("sessions.json.started")
        return path.stat().st_size if path.exists() else 0

    def requests(self) -> int:
        lines = self.record.read_bytes().splitlines() if self.record.exists() else []
        return sum(json.loads(line)["type"] == "request" for line in lines)

    def report(self, result: ExecutionResult, known_defects: KnownDefects | None = None) -> Report:
        """Build report version 4, and check that the schema, the reader, and the views accept it."""
        report = build_report(
            self.snapshot, SelectionPolicy(), self.selection, [result], known_defects=known_defects, report_version=6
        )
        self.assertIsNone(report_error(report.document), report.to_json())
        saved = read_report(report.to_json().encode("utf-8"))
        self.assertEqual([str(item) for item in saved.diagnostics], [])
        self.assertIs(saved.status, ReadStatus.VALID)
        for markdown in (False, True):
            self.assertIn(result.stop, run_view(saved, markdown))
            for check in self.selection.checks:
                self.assertIn(check.check_id, check_view(saved, check.check_id, markdown))
        self.assertReconciled(report)
        return report

    def assertReconciled(self, report: Report) -> None:
        """Compare the counts with the requests and with each other, as the contract requires."""
        (document,) = report.document["implementations"]  # type: ignore[misc, union-attr]
        checks, sessions = document["checks"], document["sessions"]
        self.assertEqual([check["check_id"] for check in checks], [item.check_id for item in self.selection.checks])
        self.assertEqual(sum(item["requests"] for item in sessions), document["counts"]["attempted"])
        for counts in (document["counts"], *(group["counts"] for group in document["groups"])):
            verdicts = ("pass", "fail", "unsupported", "not_applicable", "error")
            self.assertEqual(counts["selected"], sum(counts[name] for name in verdicts))
        unrequested = sum(
            check["request_id"] is None and check["verdict"] in ("unsupported", "not-applicable") for check in checks
        )
        counts = document["counts"]
        self.assertEqual(counts["selected"], counts["attempted"] + counts["not_run"] + unrequested)

    def statuses(self, result: ExecutionResult) -> list[ExecutionStatus]:
        return [execution.status for execution in result.executions]


Run = Callable[["ExampleTest"], ExecutionResult]


def scripted(*scripts: list[str], controls: ExecutionControls = CONTROLS, **options: Any) -> Run:
    return lambda test: test.run_sessions(*scripts, controls=controls, **options)


def patched(change: Callable[[int, Any], Any], *scripts: list[str], budget: int = 1) -> Run:
    """Run with a change of the process of each session, which gets the number of the session."""

    def run(test: ExampleTest) -> ExecutionResult:
        start, number = session._start, iter(range(9))

        def changed(*arguments: Any) -> Any:
            return change(next(number), lambda: start(*arguments))

        with unittest.mock.patch.object(session, "_start", changed):
            return test.run_sessions(*scripts, budget=budget)

    return run


def missing_program(from_session: int) -> Callable[[int, Any], Any]:
    def change(number: int, start: Any) -> Any:
        if number >= from_session:
            raise FileNotFoundError("no such adapter")
        return start()

    return change


def surviving(number: int, start: Any) -> Any:
    process = start()
    process.confirm = lambda timeout: Cleanup.UNCONFIRMED
    return process


def unavailable(test: ExampleTest) -> ExecutionResult:
    with unittest.mock.patch.object(isolation, "resolve_limits", lambda limits: resolve_limits(limits, "darwin")):
        return test.run_sessions(budget=1, limits=ResourceLimits(cpu_time=10))


CRASH_B = ["crash", "after=1"]
OK = ["ok"]
OTHER_BUILD = {**handshake(first=[SEQUENCE]), "adapter": {"name": "stub-adapter", "version": "1"}}
# The execution of each row of the table, by its first two cells.
EXAMPLES: dict[tuple[str, str], Run] = {
    ("`none`, 0", "None"): scripted(),
    ("`none`, 0", "b crashes"): scripted(CRASH_B),
    ("`none`, 1", "b crashes"): scripted(CRASH_B, OK, budget=1),
    ("`none`, 1", "b times out"): scripted(["hang", "after=1"], OK, budget=1, controls=SHORT_RESPONSE),
    ("`none`, 1", "b reaches the CPU time limit"): scripted(
        ["spin", "after=1"], OK, budget=1, limits=ResourceLimits(cpu_time=1)
    ),
    ("`none`, 1", "a and b crash"): scripted(["crash"], budget=1),
    ("`none`, 1", "c crashes"): scripted(["crash", "after=2"], budget=1),
    ("`none`, 1", "b crashes, the restart does not start"): patched(missing_program(1), CRASH_B),
    ("`none`, 1", "b crashes, the restart has another handshake"): lambda test: test.run_sessions(
        CRASH_B, ["ok", f"handshake={test.write('other.json', OTHER_BUILD)}"], budget=1
    ),
    ("`none`, 1", "b crashes, a process survives the cleanup"): patched(surviving, CRASH_B),
    ("`none`, 1", "A process survives the cleanup of the only session"): patched(surviving, OK),
    ("`none`, 1", "The first process does not start"): patched(missing_program(0), OK),
    ("`none`, 1", "A required limit is unavailable"): unavailable,
    ("`check`, 0", "None"): scripted(mode=CHECK),
    ("`check`, 0", "b crashes"): scripted(OK, ["crash"], OK, mode=CHECK),
    ("`check`, 1", "b crashes"): scripted(OK, ["crash"], OK, mode=CHECK, budget=1),
    ("`check`, 1", "a exits with an error after its response"): scripted(
        ["exit-nonzero"], OK, mode=CHECK, budget=1
    ),
}


def contract_examples() -> dict[tuple[str, str], list[str]]:
    """Return the other cells of each row of the table in the contract."""
    text = CONTRACT.read_text(encoding="utf-8").split("### Executions\n")[1].split("\n### ")[0]
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in text.splitlines() if line[:1] == "|"]
    return {(row[0], row[1]): row[2:] for row in rows[2:]}


class ExampleTest(IsolationTestCase):
    def test_every_example_of_the_contract(self) -> None:
        contract = contract_examples()
        self.assertEqual(list(EXAMPLES), list(contract))
        for example, run in EXAMPLES.items():
            if "CPU" in example[1] and sys.platform not in ("win32", "linux"):
                continue
            with self.subTest(example):
                sessions, statuses, restarts, stop, exit_code = contract[example]
                result = run(self)
                report = self.report(result)
                self.assertEqual(", ".join(self.statuses(result)), statuses)
                sent = [
                    "".join("abc"[position] for position, sent in enumerate(result.session_indexes) if sent == index)
                    for index in range(len(result.sessions))
                ]
                self.assertEqual(", ".join(item or "-" for item in sent) or "None", sessions)
                self.assertEqual(result.restarts_used, int(restarts))
                self.assertEqual(f"`{result.stop}`", stop)
                self.assertEqual(report.exit_code, int(exit_code))
                # A check reaches the adapter at most once.
                self.assertEqual(self.requests(), sum(item.requests for item in result.sessions))
                starts = [SessionStart.INITIAL]
                starts += [SessionStart.PLANNED] * (len(sent) - 1 - result.restarts_used)
                self.assertCountEqual([item.start for item in result.sessions], starts[: len(sent)] + [
                    SessionStart.RESTART
                ] * result.restarts_used)

    def test_the_contract_shows_the_evidence_of_a_restart(self) -> None:
        # The members of the example are those that Probe writes, and its counts are those of this execution.
        text = CONTRACT.read_text(encoding="utf-8").split("### Evidence of a restart\n")[1]
        match = re.search(r"```json\n(.*?)```", text, re.S)
        assert match is not None
        example = json.loads(match[1])
        (document,) = self.report(self.run_sessions(CRASH_B, OK, budget=1)).document["implementations"]  # type: ignore[misc, union-attr]
        for name in ("isolation", "counts"):
            self.assertEqual(document[name], example[name])
        for recorded, shown in zip(document["sessions"], example["sessions"], strict=True):
            self.assertEqual(list(recorded), list(shown))
            for name in ("status", "start", "handshake", "requests", "cleanup", "limit_events"):
                self.assertEqual(recorded[name], shown[name])
        for recorded, shown in zip(document["checks"], example["checks"], strict=True):
            for name in ("session", "request_id", "verdict"):
                self.assertEqual(recorded[name], shown[name])


class ContinuationTest(IsolationTestCase):
    def test_the_crash_is_recorded_once_and_the_first_result_stays(self) -> None:
        result = self.run_sessions(CRASH_B, OK, budget=5)
        self.assertEqual(self.statuses(result), [COMPLETED, CRASHED, COMPLETED])
        self.assertEqual(result.session_indexes, (0, 0, 1))
        self.assertEqual([item.request_id for item in result.executions], ["1", "2", "1"])
        self.assertEqual([item.handshake for item in result.sessions], [
            HandshakeRelation.REFERENCE, HandshakeRelation.EQUAL
        ])
        self.assertIn("status 70", result.sessions[0].detail)
        self.assertIn("internal error", result.sessions[0].stderr.text)
        self.assertEqual((self.started(), self.requests()), (2, 3))
        report = self.report(result)
        self.assertEqual(report.exit_code, 1)
        self.assertEqual(report.reasons, (CiReason.SESSION_FAILED, CiReason.EXECUTION_ERROR))

    def test_a_check_that_fails_again_is_not_repeated(self) -> None:
        result = self.run_sessions(["crash"], budget=9)
        self.assertEqual(self.statuses(result), [CRASHED] * 3)
        self.assertEqual((result.stop, result.restarts_used), (StopReason.FINISHED, 2))
        self.assertEqual(self.requests(), 3)
        self.assertIn(CiReason.NO_JUDGED_CHECKS, self.report(result).reasons)

    def test_bad_request_uses_no_restart(self) -> None:
        for mode, sessions in ((NONE, 1), (CHECK, 3)):
            with self.subTest(mode):
                result = self.run_sessions(["bad-request"], mode=mode)
                self.assertEqual(self.statuses(result), [ExecutionStatus.BAD_REQUEST] * 3)
                self.assertEqual((result.stop, result.restarts_used), (StopReason.FINISHED, 0))
                self.assertEqual(len(result.sessions), sessions)
                self.assertTrue(result.complete)
                self.assertEqual(self.report(result).reasons, (CiReason.EXECUTION_ERROR, CiReason.NO_JUDGED_CHECKS))

    def test_unsent_checks_name_the_stop_reason(self) -> None:
        result = self.run_sessions(CRASH_B)
        self.assertEqual(result.executions[2].status, NOT_RUN)
        self.assertIsNone(result.executions[2].decision)
        self.assertIn("the execution stopped with budget-exhausted: session 0 failed", result.executions[2].detail)

    def test_a_failed_first_session_is_not_repeated(self) -> None:
        for script, status in ((["banner"], "not strict JSON"), (["no-version"], "exited with status 3")):
            with self.subTest(script):
                result = self.run_sessions(script, budget=5)
                self.assertEqual((result.stop, len(result.sessions)), (StopReason.SETUP_FAILED, 1))
                self.assertEqual(self.statuses(result), [NOT_RUN] * 3)
                self.assertEqual(self.started(), 1)
                self.assertIsNone(result.handshake)
                self.report(result)

    def test_a_restart_without_a_handshake(self) -> None:
        for mode, scripts, start in (
            (NONE, (CRASH_B, ["no-version"]), SessionStart.RESTART),
            (CHECK, (OK, ["no-version"]), SessionStart.PLANNED),
        ):
            with self.subTest(mode):
                result = self.run_sessions(*scripts, mode=mode, budget=5)
                self.assertEqual(result.stop, StopReason.RESTART_FAILED)
                self.assertEqual((result.sessions[1].start, result.sessions[1].handshake), (start, None))
                self.assertEqual(result.restarts_used, int(start is SessionStart.RESTART))
                self.assertEqual(result.executions[2].status, NOT_RUN)
                self.report(result)

    def test_no_applicable_check(self) -> None:
        for mode in (NONE, CHECK):
            with self.subTest(mode):
                result = self.run_sessions(mode=mode, budget=1, declared=STUB_HANDSHAKE)
                self.assertEqual(self.statuses(result), [ExecutionStatus.UNSUPPORTED] * 3)
                self.assertEqual((result.stop, len(result.sessions)), (StopReason.FINISHED, 1))
                self.assertEqual(self.report(result).reasons, (CiReason.NO_JUDGED_CHECKS,))

    def test_declaration_that_cannot_be_applied(self) -> None:
        declared = handshake(first=[SEQUENCE])
        declared["standards"][0]["configurations"] = {"$ref": "#/missing"}
        result = self.run_sessions(budget=5, declared=declared)
        self.assertEqual((result.stop, self.statuses(result)), (StopReason.SETUP_FAILED, [NOT_RUN] * 3))
        self.assertEqual(result.sessions[0].handshake, HandshakeRelation.REFERENCE)
        self.report(result)

    def test_a_defect_of_probe_stops_the_execution(self) -> None:
        with unittest.mock.patch.object(isolation, "subject", side_effect=RuntimeError("defect")):
            result = self.run_sessions(budget=5)
        self.assertEqual((result.stop, self.statuses(result)), (StopReason.HARNESS_ERROR, [NOT_RUN] * 3))
        self.report(result)

    def test_refused_checks_start_no_adapter(self) -> None:
        checks = [copy.copy(self.selection.checks[0]), *self.selection.checks]
        object.__setattr__(checks[0], "digest", "sha256:" + "0" * 64)
        with self.assertRaisesRegex(ValueError, "does not match an assertion"):
            execute_sessions(AdapterCommand("missing"), self.snapshot, checks)


class HandshakeTest(IsolationTestCase):
    def test_every_difference_is_a_change(self) -> None:
        reference = handshake(first=[SEQUENCE], second=[SEQUENCE])
        reference["adapter"]["revision"] = "r1"

        def changed(change: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
            document = copy.deepcopy(reference)
            change(document)
            return document

        cases = {
            "adapter": changed(lambda d: d["adapter"].update(version="1")),
            "implementation": changed(lambda d: d["implementation"].update(version="1")),
            "revision": changed(lambda d: d["adapter"].pop("revision")),
            "capabilities": changed(lambda d: d["standards"][0]["capabilities"].append("view-first")),
            "limits": changed(lambda d: d["limits"].update(complete=True)),
            "order of the standards": changed(lambda d: d["standards"].reverse()),
        }
        for name, document in cases.items():
            with self.subTest(name):
                other = ["ok", f"handshake={self.write('other.json', document)}"]
                result = self.run_sessions(CRASH_B, other, budget=5, declared=reference)
                self.assertEqual((result.stop, result.restarts_used), (StopReason.HANDSHAKE_CHANGED, 1))
                evidence = result.sessions[1]
                self.assertEqual((evidence.status, evidence.requests), ("handshake-failed", 0))
                assert evidence.changed_handshake is not None and result.handshake is not None
                self.assertEqual(evidence.changed_handshake.record, document)
                self.assertEqual(result.handshake.record, reference)
                self.assertEqual(self.requests(), 2)
                self.report(result)

    def test_member_order_is_no_change(self) -> None:
        reference = handshake(first=[SEQUENCE])
        reordered = dict(reversed(list(reference.items())))
        path = self.write("other.json", reordered)
        result = self.run_sessions(CRASH_B, ["ok", f"handshake={path}"], budget=1)
        self.assertEqual((result.stop, self.statuses(result)), (StopReason.FINISHED, [COMPLETED, CRASHED, COMPLETED]))


class LimitTest(IsolationTestCase):
    @enforced
    def test_a_limit_applies_to_each_session_anew(self) -> None:
        result = self.run_sessions(["spin"], budget=9, limits=ResourceLimits(cpu_time=1))
        self.assertEqual(self.statuses(result), [ExecutionStatus.RESOURCE_LIMIT] * 3)
        self.assertEqual([item.limit_events for item in result.sessions], [(ResourceLimit.CPU_TIME,)] * 3)
        document: Any = self.report(result).document
        control = document["implementations"][0]["controls"]["cpu_time"]
        self.assertEqual((control["requested_ms"], control["effective_ms"]), (1000, 1000))
        self.assertEqual((control["state"], control["required"]), ("enforced", True))

    def test_an_unavailable_best_effort_limit_is_recorded(self) -> None:
        with unittest.mock.patch.object(isolation, "resolve_limits", lambda limits: resolve_limits(limits, "darwin")):
            result = self.run_sessions(limits=ResourceLimits(memory=512, required=False))
        self.assertTrue(result.complete)
        report = self.report(result)
        self.assertEqual(report.exit_code, 0)
        document: Any = report.document
        text = CONTRACT.read_text(encoding="utf-8").split("### Evidence of an unavailable limit\n")[1]
        example = json.loads(text.split("```json\n")[1].split("```")[0])
        self.assertEqual(document["implementations"][0]["controls"]["memory"], example)

    @enforced
    def test_a_limit_that_cannot_be_applied(self) -> None:
        # In the first session no limit was ever in effect. Later, the earlier sessions had it.
        for failing, effective, statuses in (
            (0, None, [NOT_RUN] * 3),
            (1, 10_000, [COMPLETED, CRASHED, NOT_RUN]),
        ):
            for required in (True, False):
                with self.subTest(failing=failing, required=required):
                    start, number = session._start, iter(range(9))

                    def refuse(*arguments: Any) -> Any:
                        if next(number) == failing:
                            raise ControlUnavailable("refused")
                        return start(*arguments)

                    with unittest.mock.patch.object(session, "_start", refuse):
                        result = self.run_sessions(
                            CRASH_B, budget=5, limits=ResourceLimits(cpu_time=10, required=required)
                        )
                    self.assertEqual((result.stop, len(result.sessions)), (StopReason.CONTROL_UNAVAILABLE, failing + 1))
                    self.assertEqual(self.statuses(result), statuses)
                    self.assertEqual(result.resources.effective(ResourceLimit.CPU_TIME), effective)
                    self.assertEqual(self.report(result).exit_code, 1)


class KnownDefectTest(IsolationTestCase):
    def document(self, *serials: int) -> KnownDefects:
        declarations = [
            {
                "finding": f"EX-{serial}",
                "implementation": STUB_IMPLEMENTATION,
                "check_id": check.check_id,
                "descriptor": list(check.descriptor), "snapshot_sha256": self.snapshot.inputs.content,
                "digest": check.digest,
                "observation": OTHER,
                "review": REVIEW,
                "required": True,
            }
            for serial, check in enumerate(self.selection.checks, start=1)
            if serial in serials
        ]
        return load_known_defects(json.dumps({"schema": KNOWN_DEFECTS_1, "declarations": declarations}).encode())

    def wrong(self) -> str:
        """Make the stub answer every request with another observation. The three cases share their subject."""
        normative = self.copy.read("demo/cases/demo.flat.000001.json")["normative"]
        subject = {name: normative[name] for name in ("standard", "configuration", "input")} | {"request": SEQUENCE}
        response = {"status": "completed", "observation": OTHER}
        return f"responses={self.write('responses.json', [{'subject': subject, 'response': response}])}"

    def test_declarations_match_over_all_sessions(self) -> None:
        wrong = self.wrong()
        result = self.run_sessions([*CRASH_B, wrong], ["ok", wrong], budget=1)
        report = self.report(result, self.document(1, 3))
        document: Any = report.document["implementations"]
        (implementation,) = document
        self.assertEqual([item["outcome"] for item in implementation["declarations"]], ["matched", "matched"])
        self.assertEqual([item["disposition"] for item in implementation["checks"]], ["known", None, "known"])
        self.assertEqual((implementation["counts"]["known"], implementation["counts"]["error"]), (2, 1))
        # Known findings before and after the crash do not hide it.
        self.assertEqual(report.reasons, (CiReason.SESSION_FAILED, CiReason.EXECUTION_ERROR))
        self.assertEqual(report.exit_code, 1)

    def test_a_declaration_never_tolerates_an_interrupted_check(self) -> None:
        wrong = self.wrong()
        for budget, serials in ((1, (1, 2, 3)), (0, (1, 3))):
            with self.subTest(budget=budget):
                result = self.run_sessions([*CRASH_B, wrong], ["ok", wrong], budget=budget)
                report = self.report(result, self.document(*serials))
                document: Any = report.document["implementations"]
                outcomes = [item["outcome"] for item in document[0]["declarations"]]
                self.assertEqual(outcomes.count("missing-evidence"), 1)
                self.assertIn(CiReason.MISSING_EVIDENCE, report.reasons)
                self.assertEqual(report.exit_code, 1)

    def test_an_unresolved_mismatch_stays_visible(self) -> None:
        result = self.run_sessions(CRASH_B, ["ok", self.wrong()], budget=1)
        report = self.report(result)
        self.assertEqual(report.exit_code, 1)
        self.assertEqual(
            report.reasons, (CiReason.SESSION_FAILED, CiReason.EXECUTION_ERROR, CiReason.UNRESOLVED_MISMATCH)
        )


class DefaultTest(IsolationTestCase):
    """Without isolation and budget, the evidence of the checks is the one of `execute`."""

    def test_one_session_gives_the_evidence_of_execute(self) -> None:
        for script in (OK, CRASH_B, ["bad-request"], ["banner"], ["exit-nonzero"]):
            with self.subTest(script):
                result = self.run_sessions(script)
                command = AdapterCommand(result.command.program, (*result.command.arguments[:-1],))
                mode, *parameters = script
                arguments = list(command.arguments)
                arguments[2] = mode
                single = execute(
                    AdapterCommand(command.program, (*arguments, *parameters)),
                    self.snapshot, self.selection.checks, CONTROLS,
                )
                self.assertEqual(result.sessions[0].status, single.status)
                self.assertEqual(result.sessions[0].detail, single.detail)
                self.assertEqual(result.handshake, single.handshake)
                for item, other in zip(result.executions, single.executions, strict=True):
                    if other.status is NOT_RUN:
                        self.assertEqual((item.status, item.decision), (NOT_RUN, None))
                    else:
                        self.assertEqual(item, other)

    def test_versions_do_not_mix(self) -> None:
        result = self.run_sessions()
        single = execute(result.command, self.snapshot, self.selection.checks, CONTROLS)
        for sessions, version in (([result], None), ([result], 5), ([single], 6), ([result, single], 6)):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "report version 6 requires"):
                build_report(self.snapshot, SelectionPolicy(), self.selection, sessions, report_version=version)

    def test_settings_out_of_range(self) -> None:
        self.assertEqual(Isolation(), Isolation(NONE, 0))
        Isolation(CHECK, 2**53 - 1)
        for mode, budget in (("none", 0), (NONE, -1), (NONE, 2**53), (NONE, True), (NONE, 1.0)):
            with self.subTest(mode=mode, budget=budget), self.assertRaises(ValueError):
                Isolation(mode, budget)  # type: ignore[arg-type]


S = "/implementations/0"
A, B = f"{S}/sessions/0", f"{S}/sessions/1"
UNAVAILABLE = {
    "requested_ms": 10_000, "effective_ms": None, "required": True, "state": "unavailable",
    "scope": None, "mechanism": None, "detail": "no such limit",
}  # fmt: skip
# The changes of `report-4.json`, whose first session crashed with the second check and whose second one
# completed as a restart, and the locations of `report.session` that contradict them, in the order of the report.
RULES: tuple[tuple[dict[str, Any], list[str]], ...] = (
    # Copies of the handshake
    ({f"{S}/protocol/selected": 1}, [f"{S}/protocol/selected"]),
    # Budget, starts, and stop
    ({f"{S}/isolation/restarts_used": 0}, [f"{S}/isolation/restarts_used"]),
    ({f"{S}/isolation/restart_budget": 0}, [f"{S}/isolation/restarts_used", f"{B}/start"]),
    ({f"{S}/isolation/stop/reason": "budget-exhausted"}, [f"{S}/isolation/stop/reason"]),
    ({f"{S}/isolation/stop/reason": "control-unavailable"}, [f"{S}/isolation/stop/reason"]),
    ({f"{S}/isolation/mode": "check"}, [f"{A}/requests"]),
    ({f"{A}/start": "planned"}, [f"{A}/start"]),
    ({f"{B}/start": "planned"}, [f"{S}/isolation/restarts_used", f"{B}/start"]),
    ({f"{A}/cleanup": "unconfirmed"}, [f"{B}/start"]),
    ({f"{B}/status": "harness-error"}, [f"{S}/isolation/stop/reason"]),
    # Handshakes
    ({f"{A}/handshake": "equal"}, [f"{A}/handshake"]),
    ({f"{B}/handshake": "reference"}, [f"{B}/handshake"]),
    ({f"{B}/handshake": None}, [f"{B}/handshake"]),
    (
        {f"{B}/handshake": "changed"},
        [f"{S}/isolation/stop/reason", f"{B}/handshake", f"{B}/changed_handshake"],
    ),
    # One session
    ({f"{A}/requests": 3}, [f"{A}/requests"]),
    ({f"{B}/cleanup": None}, [f"{B}/cleanup"]),
    ({f"{A}/terminated": True}, [f"{A}/terminated"]),
    ({f"{B}/exit_status": 1}, [f"{B}/exit_status"]),
    ({f"{B}/status": "terminated"}, [f"{B}/status"]),
    ({f"{B}/stderr/truncated": True}, [f"{B}/stderr/truncated"]),
    # Limits and their events
    ({f"{S}/controls/cpu_time/effective_ms": 9000}, [f"{S}/controls/cpu_time/effective_ms"]),
    ({f"{S}/controls/cpu_time": UNAVAILABLE}, [f"{S}/controls/cpu_time/state"]),
    ({f"{A}/limit_events": ["cpu-time"]}, [f"{A}/limit_events", f"{S}/checks/1/execution/status"]),
    ({f"{A}/limit_events": ["memory"]}, [f"{A}/limit_events", f"{S}/checks/1/execution/status"]),
    ({f"{A}/exit_status": -24}, [f"{A}/limit_events"]),
    ({f"{S}/checks/1/execution/status": "resource-limit"}, [f"{S}/checks/1/execution/status"]),
    # Checks
    (
        {f"{S}/checks/2/session": 5},
        [f"{B}/status", f"{B}/start", f"{B}/requests", f"{S}/checks/2/session"],
    ),
    (
        {f"{S}/checks/0/session": 1, f"{S}/checks/0/request_id": "9", f"{S}/checks/0/response/id": "9"},
        [f"{A}/requests", f"{B}/requests", f"{S}/checks/1/session"],
    ),
)


class SessionRuleTest(unittest.TestCase):
    """Changed copies of the saved report of version 4, read by the offline reader. No adapter runs."""

    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        path = Path(__file__).resolve().parent / "data" / "reports" / "report-4.json"
        cls.document = json.loads(path.read_bytes())

    def found(self, changes: dict[str, Any]) -> list[tuple[str, str | None]]:
        document = copy.deepcopy(self.document)
        for path, value in changes.items():
            setter(path, value)(document)
        return [(item.code, item.location) for item in read_report(encode(document)).diagnostics]

    def test_changed_records(self) -> None:
        self.assertEqual(self.found({}), [])
        for changes, locations in RULES:
            with self.subTest(changes):
                self.assertCountEqual(self.found(changes), [("report.session", location) for location in locations])

    def test_consistent_changes_are_valid(self) -> None:
        job = {f"{S}/controls/cpu_time/scope": "process-tree", f"{S}/controls/cpu_time/mechanism": "job-accounting"}
        for changes in (
            {f"{S}/checks/1/execution/status": "timeout"},
            {f"{B}/status": "exit-failed", f"{B}/exit_status": 5},
            {f"{B}/cleanup": "unconfirmed"},
            {f"{S}/controls/cpu_time": UNAVAILABLE | {"required": False}},
            {**job, f"{A}/limit_events": ["cpu-time"], f"{S}/checks/1/execution/status": "resource-limit"},
            {**job, f"{B}/limit_events": ["cpu-time"]},
        ):
            with self.subTest(changes):
                self.assertEqual(self.found(changes), [])

    def test_a_count_of_unsent_checks(self) -> None:
        for path in (f"{S}/counts/not_run", f"{S}/groups/0/counts/not_run"):
            self.assertEqual(self.found({path: 1}), [("report.count", path)])

    def test_request_ids_are_unique_in_a_session_only(self) -> None:
        # The first and the last check have the ID 1 in different sessions.
        checks = self.document["implementations"][0]["checks"]
        self.assertEqual([check["request_id"] for check in checks], ["1", "2", "1"])
        found = self.found({f"{S}/checks/1/request_id": "1"})
        self.assertEqual(found, [("report.identity", f"{S}/checks/1/request_id")])

    def test_each_failure_is_a_reason(self) -> None:
        def reasons(changes: dict[str, Any]) -> list[str]:
            document = copy.deepcopy(self.document)
            for path, value in changes.items():
                setter(path, value)(document)
            return [pointer(path) for path in reason_paths(document).get(CiReason.SESSION_FAILED, [])]

        passed = {f"{A}/status": "completed"}
        self.assertEqual(reasons({}), [f"{A}/status"])
        self.assertEqual(reasons(passed), [])
        self.assertEqual(reasons({**passed, f"{B}/cleanup": "unconfirmed"}), [f"{B}/cleanup"])
        stop = f"{S}/isolation/stop/reason"
        self.assertEqual(reasons({**passed, stop: "cleanup-failed"}), [stop])

    def test_a_changed_handshake(self) -> None:
        record = self.document["implementations"][0]["handshake"]
        changed = {f"{B}/handshake": "changed", f"{B}/changed_handshake": record}
        self.assertIn(("report.session", f"{B}/changed_handshake"), self.found(changed))
        invalid = {f"{B}/handshake": "changed", f"{B}/changed_handshake": {"type": "other"}}
        self.assertIn(("report.record", f"{B}/changed_handshake"), self.found(invalid))
        unknown = {f"{B}/changed_handshake": record | {"version": 1}}
        self.assertEqual(self.found(unknown), [("report.unsupported", f"{B}/changed_handshake")])

    def test_schema(self) -> None:
        for path, value in (
            (f"{S}/controls/cpu_time/state", "unavailable"),
            (f"{S}/controls/cpu_time/mechanism", "job-accounting"),
            (f"{S}/controls/cpu_time/requested_ms", 0),
            (f"{A}/limit_events", ["memory", "cpu-time"]),
            (f"{S}/isolation/restart_budget", -1),
            (f"{S}/session", {}),
        ):
            with self.subTest(path):
                self.assertEqual([code for code, _ in self.found({path: value})], ["report.schema"])

    def test_replay_and_preflight_refuse_the_version(self) -> None:
        path = str(Path(__file__).resolve().parent / "data" / "reports" / "report-4.json")
        with tempfile.TemporaryDirectory(prefix="probe-isolation-") as directory:
            fresh, record = Path(directory) / "report.json", Path(directory) / "record.json"
            for arguments in (
                ["preflight", path, "--corpus", directory],
                ["replay", path, "--corpus", directory, "--report", str(fresh), "--record", str(record), "--", "x"],
            ):
                with self.subTest(arguments[0]):
                    out, err = io.StringIO(), io.StringIO()
                    self.assertEqual((main(arguments, out, err), out.getvalue()), (1, ""))
                    self.assertIn(f"cannot replay {path}: the version of the report is not supported", err.getvalue())
            self.assertEqual(list(Path(directory).iterdir()), [])
        with self.assertRaisesRegex(ValueError, "version of the report cannot be replayed"):
            preflight(read_report(Path(path).read_bytes()), Path(directory))


if __name__ == "__main__":
    unittest.main()

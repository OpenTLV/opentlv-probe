# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The report of an execution plan, and the command `run-plan`.

Like `test_parallel.py`, the tests run `plan_adapter.py` as real child
processes on the synthetic snapshot with six cases. That module also builds and
reads the report of every failure that it causes.
"""

from __future__ import annotations

import copy
import io
import json
import re
import shlex
import signal
import subprocess
import tempfile
import threading
import unittest
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest import mock

from helpers import INSTALLED_CLI, SnapshotCopy
from test_execution import CONTROLS, PYTHON
from test_parallel import CRASH, DECLARED, HANG, PAIRS, SINGLES, PlanExecutionTest
from test_readme import EXAMPLE, ROOT, lines, local

from opentlv_probe import (
    PLAN_REPORT_SCHEMA,
    CiReason,
    CiResult,
    Isolation,
    KnownDefects,
    PlanExecution,
    Report,
    SelectionPolicy,
    build_plan_report,
    build_report,
    execute_sessions,
    load_known_defects,
    load_snapshot,
    parallel,
    plan_text,
    resolve_limits,
    select,
)
from opentlv_probe.cli import main
from opentlv_probe.reader import read_report

OTHER = {"outcome": "reject"}
WRONG = {"response": {"status": "completed", "observation": OTHER}}
CONFLICT = {"response": {"status": "unsupported", "cause": "request"}}


class PlanReportTest(PlanExecutionTest):
    def known_defects(self, *serials: int, required: bool = True) -> bytes:
        """Return declarations of the observation `OTHER` for the checks of these cases."""
        assert self.snapshot.inputs is not None
        declarations = [
            {
                "finding": f"finding-{serial}",
                "implementation": DECLARED["implementation"],
                "check_id": (check := self.checks[serial - 1]).check_id,
                "digest": check.digest,
                "snapshot_sha256": self.snapshot.inputs.content,
                "descriptor": list(check.descriptor),
                "observation": OTHER,
                "review": {"status": "reviewed", "reviewers": ["reviewer"], "date": "2026-12-15"},
                "required": required,
            }
            for serial in serials
        ]
        document = {"schema": "urn:opentlv:probe:schema:known-defects:2", "declarations": declarations}
        return json.dumps(document).encode()

    def changed(self) -> Path:
        """Return another snapshot."""
        other = SnapshotCopy(self)
        other.add_demo_domain()
        other.write_demo_case(1)
        return other.root

    def report(self, result: PlanExecution, known_defects: KnownDefects | None = None) -> Report:
        return build_plan_report(self.snapshot, result, known_defects=known_defects)


def without_workers(report: Report) -> dict[str, Any]:
    """Return the document without the number of workers, and without the directory of the stub."""
    document = json.loads(report.to_json())
    del document["implementations"][0]["workers"]
    del document["implementations"][0]["command"]["arguments"][-1]
    return document


class EquivalenceTest(PlanReportTest):
    def test_serial_and_parallel_reports_are_equal(self) -> None:
        """Each plan has a check with a required declaration, which is stale when the check passes."""
        known = load_known_defects(self.known_defects(2))
        outcomes: tuple[tuple[dict[str, Any], int, list[str]], ...] = (
            ({}, 1, ["stale-declaration"]),
            ({"02": WRONG}, 0, []),
            ({"02": WRONG, "04": WRONG}, 3, ["unresolved-mismatch"]),
            (
                {"02": WRONG, "03": CRASH, "05": WRONG},
                1,
                ["session-failed", "execution-error", "unresolved-mismatch"],
            ),
            ({"02": WRONG, "04": CONFLICT}, 1, ["support-conflict"]),
        )
        groups = ((1, 4), (2, 6), (3,), (5,))
        for actions, code, reasons in outcomes:
            with self.subTest(actions):
                self.prepare()
                serial = self.report(self.run_plan(groups, actions), known)
                self.prepare()
                # The first group answers its last request after all others, so the groups end in another order.
                last = {"01": {**actions.get("01", {}), "after": ["received-05", "received-03", "answered-02"]}}
                fast = self.report(self.run_plan(groups, {**actions, **last}, workers=4), known)
                self.assertEqual(without_workers(fast), without_workers(serial))
                self.assertEqual((serial.exit_code, serial.document["ci"]["reasons"]), (code, reasons))
                self.assertEqual(fast.reasons, serial.reasons)

    def test_a_plan_has_the_results_of_a_run_without_one(self) -> None:
        actions = {"02": WRONG, "04": CONFLICT}
        known = load_known_defects(self.known_defects(2))
        plan = self.report(self.run_plan(SINGLES, actions, workers=3), known).document["implementations"][0]
        self.prepare()
        policy = SelectionPolicy()
        session = execute_sessions(self.command(actions), self.snapshot, self.checks, CONTROLS)
        run = build_report(
            self.snapshot, policy, select(self.snapshot, policy), [session], known_defects=known, report_version=6
        ).document["implementations"][0]
        for member in ("adapter", "implementation", "handshake", "counts", "groups", "not_judged", "declarations"):
            self.assertEqual(plan[member], run[member], member)
        placed = ("plan_group", "session", "request_id", "response")
        for planned, plain in zip(plan["checks"], run["checks"], strict=True):
            for member in plain.keys() - set(placed):
                self.assertEqual(planned[member], plain[member], member)
            self.assertEqual(
                (planned["response"] or {}).get("observation"), (plain["response"] or {}).get("observation")
            )


class AggregationTest(PlanReportTest):
    def test_every_kind_of_check_is_counted_once(self) -> None:
        actions = {"02": WRONG, "03": CONFLICT, "04": CRASH}
        report = self.report(self.run_plan(((1, 2), (3,), (4, 5), (6,)), actions, workers=4))
        counts = report.document["implementations"][0]["counts"]
        expected = {
            "selected": 6, "attempted": 4, "not_run": 1, "judged": 2, "pass": 1, "fail": 1, "unsupported": 1,
            "not_applicable": 1, "error": 2, "undeclared_limit": 0, "support_conflict": 1, "known": 0, "unresolved": 1,
        }  # fmt: skip
        self.assertEqual(counts, expected)
        verdicts = ("pass", "fail", "unsupported", "not_applicable", "error")
        self.assertEqual(sum(counts[name] for name in verdicts), counts["selected"])

    def test_zero_judged_checks_never_succeed(self) -> None:
        result = self.run_plan(((1, 2), (3, 4, 5), (6,)), {f"0{n}": CONFLICT for n in range(1, 6)})
        self.assertIn(CiReason.NO_JUDGED_CHECKS, self.report(result).reasons)
        limit = {"response": {"status": "unsupported", "cause": "limit"}}
        report = self.report_of_next(SINGLES, {f"0{n}": limit for n in range(1, 6)})
        self.assertEqual((report.reasons, report.exit_code), ((CiReason.NO_JUDGED_CHECKS,), 1))

    def report_of_next(self, groups: Any, actions: dict[str, Any], **options: Any) -> Report:
        self.prepare()
        return self.report(self.run_plan(groups, actions, **options))

    def test_a_group_without_a_judged_check_is_no_failure(self) -> None:
        report = self.report(self.run_plan(SINGLES, workers=2))
        self.assertEqual((report.result, report.reasons), (CiResult.SUCCESS, ()))

    def test_an_error_takes_precedence_over_a_mismatch(self) -> None:
        report = self.report(self.run_plan(PAIRS, {"01": WRONG, "03": CRASH}, workers=3))
        self.assertIs(report.result, CiResult.FAILURE)
        self.assertIn(CiReason.UNRESOLVED_MISMATCH, report.reasons)

    def test_a_restart_hides_no_failure(self) -> None:
        report = self.report(self.run_plan(PAIRS, {"01": CRASH}, isolation=Isolation(restart_budget=1)))
        groups = report.document["implementations"][0]["plan_groups"]
        self.assertEqual([group["restarts_used"] for group in groups], [1, 0, 0])
        self.assertEqual([len(group["sessions"]) for group in groups], [2, 1, 1])
        self.assertEqual(report.exit_code, 1)

    def test_provenance_is_complete(self) -> None:
        plan = self.plan(((1, 4), (2, 6), (3, 5)))
        result = self.run_plan(((1, 4), (2, 6), (3, 5)), workers=2)
        document = json.loads(self.report(result).to_json())
        self.assertEqual(document["schema"], PLAN_REPORT_SCHEMA)
        self.assertEqual(plan_text(document["plan"]["document"]).encode(), plan)
        recorded = document["implementations"][0]
        self.assertEqual([check["plan_group"] for check in recorded["checks"]], [0, 1, 2, 0, 2, 1])
        self.assertEqual([check["session"] for check in recorded["checks"]], [0, 0, 0, 0, 0, None])
        self.assertEqual(
            [group["sessions"][0]["handshake"] for group in recorded["plan_groups"]], ["reference", "equal", "equal"]
        )

    def test_another_snapshot_is_refused(self) -> None:
        result = self.run_plan(PAIRS)
        with self.assertRaisesRegex(ValueError, "not executed with this snapshot"):
            build_plan_report(load_snapshot(self.changed()), result)


class ReaderTest(PlanReportTest):
    """Each change of a valid report is found at the record that contradicts the others."""

    def source(self, *arguments: Any, **options: Any) -> dict[str, Any]:
        self.prepare()
        return json.loads(self.report(self.run_plan(*arguments, **options)).to_json())

    def assertFound(self, source: dict[str, Any], change: Callable[[Any], object], *expected: str) -> None:
        document = copy.deepcopy(source)
        change(document)
        found = [f"{item.code} {item.location}" for item in read_report(json.dumps(document).encode()).diagnostics]
        for item in expected:
            self.assertIn(item, found)

    def test_contradictions(self) -> None:
        source = self.source(((1, 4), (2, 6), (3, 5)))
        at = "/implementations/0"

        def run(document: Any) -> Any:
            return document["implementations"][0]

        cases: dict[str, tuple[Callable[[Any], object], tuple[str, ...]]] = {
            "plan digest": (
                lambda d: d["plan"]["document"].update(digest="sha256:" + "0" * 64),
                ("report.plan /plan/document/digest",),
            ),
            "snapshot": (
                lambda d: d["corpus"]["files"].pop(),
                ("report.snapshot /corpus/snapshot",),
            ),
            "selection": (
                lambda d: d["selection"].update(include_deprecated=True),
                ("report.plan /selection/include_deprecated",),
            ),
            "definition": (
                lambda d: run(d)["checks"][1].update(digest="sha256:" + "0" * 64),
                (f"report.plan {at}/checks",),
            ),
            "missing check": (lambda d: run(d)["checks"].pop(), (f"report.plan {at}/checks",)),
            "group of a check": (
                lambda d: run(d)["checks"][1].update(plan_group=0),
                (f"report.plan {at}/checks/1/plan_group",),
            ),
            "missing group": (lambda d: run(d)["plan_groups"].pop(), (f"report.plan {at}/plan_groups",)),
            "requests of a session": (
                lambda d: run(d)["plan_groups"][2]["sessions"][0].update(requests=1),
                (f"report.session {at}/plan_groups/2/sessions/0/requests",),
            ),
            "second reference": (
                lambda d: run(d)["plan_groups"][1]["sessions"][0].update(handshake="reference"),
                (f"report.session {at}/plan_groups/1/sessions/0/handshake",),
            ),
            "stop of a group": (
                lambda d: run(d)["plan_groups"][1]["stop"].update(reason="budget-exhausted"),
                (f"report.session {at}/plan_groups/1/stop/reason", "report.ci /ci/reasons"),
            ),
            "stop of the plan": (
                lambda d: run(d)["stop"].update(reason="cancelled"),
                (f"report.session {at}/stop/reason", "report.ci /ci/reasons"),
            ),
            "restarts": (
                lambda d: run(d)["plan_groups"][0].update(restarts_used=1),
                (f"report.session {at}/plan_groups/0/restarts_used",),
            ),
            "unsent check": (
                lambda d: run(d)["checks"][4]["execution"].update(status="not-run"),
                ("report.schema " + f"{at}/checks/4/verdict",),
            ),
        }
        for name, (change, expected) in cases.items():
            with self.subTest(name):
                self.assertFound(source, change, *expected)

    def test_a_group_that_did_not_start(self) -> None:
        source = self.source(PAIRS, None, DECLARED, {**DECLARED, "adapter": {"name": "stub", "version": "2"}})
        recorded = source["implementations"][0]
        self.assertIsNone(recorded["plan_groups"][2]["stop"])
        at = "/implementations/0"

        def support(document: Any) -> None:
            support = {"applicability": "applicable", "detail": ""}
            document["implementations"][0]["checks"][4]["support"] = support

        def finished(document: Any) -> None:
            document["implementations"][0]["stop"]["reason"] = "finished"

        def skipped(document: Any) -> None:
            groups = document["implementations"][0]["plan_groups"]
            groups[1], groups[2] = groups[2], groups[1]

        self.assertFound(source, support, f"report.session {at}/checks/4/support")
        self.assertFound(source, finished, f"report.session {at}/stop/reason")
        self.assertFound(source, skipped, f"report.session {at}/plan_groups/1/stop")

    def test_an_unknown_request_needs_a_failure_of_probe(self) -> None:
        cancel = threading.Event()
        cancel.set()
        source = self.source(PAIRS, cancel=cancel)

        def unknown(document: Any) -> None:
            document["implementations"][0]["checks"][0]["execution"]["status"] = "harness-error"

        self.assertFound(source, unknown, "report.session /implementations/0/checks/0/execution/status")


class CommandTest(PlanReportTest):
    def setUp(self) -> None:
        super().setUp()
        self.files()

    def files(self) -> None:
        self.saved, self.path = self.directory / "report.json", self.directory / "plan.json"

    def arguments(self, groups: Any, actions: dict[str, Any] | None, *options: str) -> list[str]:
        self.path.write_bytes(self.plan(groups))
        command = self.command(actions)
        return [
            "run-plan", str(self.path), "--corpus", str(self.copy.root), "--report", str(self.saved), *options,
            "--", command.program, *command.arguments,
        ]  # fmt: skip

    def call(self, arguments: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        return main(arguments, out, err), out.getvalue(), err.getvalue()

    def read(self) -> dict[str, Any]:
        data = self.saved.read_bytes()
        self.assertEqual([str(item) for item in read_report(data).diagnostics], [])
        return json.loads(data)

    def test_exit_codes_do_not_depend_on_the_workers(self) -> None:
        known = self.known_defects(2)
        for actions, code in (({"02": WRONG}, 0), ({"02": WRONG, "05": WRONG}, 3), ({"02": WRONG, "03": CRASH}, 1)):
            found = []
            for workers in ("1", "3"):
                with self.subTest(code, workers=workers):
                    self.prepare()
                    self.files()
                    declared = self.directory / "known.json"
                    declared.write_bytes(known)
                    given = self.arguments(PAIRS, actions, "--workers", workers, "--known-defects", str(declared))
                    result, out, err = self.call(given)
                    self.assertEqual((result, out), (code, ""), err)
                    document = self.read()
                    self.assertEqual(document["ci"]["exit_code"], code)
                    self.assertEqual(document["reproduction"]["command"], ["opentlv-probe", *given])
                    self.assertEqual(document["plan"]["path"], str(self.path))
                    self.assertIn("declarations: 1 matched, 0 stale, 0 missing evidence, 0 out of scope\n", err)
                    self.assertIn(f"at most {workers} worker", err)
                    (recorded,) = document["implementations"]
                    found.append((recorded["checks"], recorded["counts"], document["ci"]))
            self.assertEqual(found[0], found[1])

    def test_sessions_and_failures_are_shown(self) -> None:
        options = ("--restart-budget", "1", "--isolation", "none", "--response-timeout", "20")
        code, _, err = self.call(self.arguments(PAIRS, {"03": CRASH}, *options))
        self.assertEqual(code, 1)
        self.assertIn("started 3 of 3 groups in 4 sessions, at most 1 worker, isolation none\n", err)
        self.assertIn("group 1: session 0: terminated: ", err)
        self.assertIn("summary: 6 selected, 5 attempted, 4 judged, 4 passed, 0 failed, 0 unsupported, "
                      "1 not applicable, 1 errors, 0 not run\n", err)  # fmt: skip
        self.assertTrue(err.endswith("result: failure (exit code 1); reasons: session-failed, execution-error\n"))

    def test_an_unavailable_limit_is_shown(self) -> None:
        with mock.patch.object(parallel, "resolve_limits", lambda limits: resolve_limits(limits, "darwin")):
            code, _, err = self.call(self.arguments(PAIRS, None, "--cpu-time-limit", "1"))
        self.assertEqual((code, self.processes()), (1, 0))
        self.assertIn("limit: the CPU time limit is unavailable, so the adapter did not run", err)
        self.read()

    def test_ctrl_c_writes_the_report_of_what_ran(self) -> None:
        def interrupt() -> None:
            self.wait_for("answered-01", "received-02")
            signal.raise_signal(signal.SIGINT)

        before = signal.getsignal(signal.SIGINT)
        thread = threading.Thread(target=interrupt)
        thread.start()
        self.addCleanup(thread.join)
        code, _, err = self.call(self.arguments(PAIRS, {"02": HANG, "03": HANG}, "--workers", "2"))
        self.assertEqual(code, 1, err)
        self.assertIs(signal.getsignal(signal.SIGINT), before)
        self.assertIn("stop: cancelled: the execution was cancelled\n", err)
        (recorded,) = self.read()["implementations"]
        statuses = Counter(check["execution"]["status"] for check in recorded["checks"])
        self.assertEqual(sum(statuses.values()), 6)
        self.assertEqual(recorded["checks"][0]["verdict"], "pass")
        self.assertEqual(recorded["plan_groups"][0]["interruption"], "cancelled")
        self.assertIsNone(recorded["plan_groups"][2]["stop"])
        self.assertNoneAlive()

    def test_a_refused_plan_starts_nothing_and_writes_no_report(self) -> None:
        arguments = self.arguments(PAIRS, None)
        plan = json.loads(self.path.read_bytes())
        plan["digest"] = "sha256:" + "0" * 64
        for data, code in ((json.dumps(plan).encode(), "plan.digest"), (b"{", "json.syntax")):
            self.path.write_bytes(data)
            result, out, err = self.call(arguments)
            self.assertEqual((result, out, self.saved.exists(), self.processes()), (1, "", False, 0))
            self.assertIn(code, err)
        self.path.write_bytes(self.plan(PAIRS))
        arguments[arguments.index("--corpus") + 1] = str(self.changed())
        result, _, err = self.call(arguments)
        self.assertEqual((result, self.saved.exists(), self.processes()), (1, False, 0))
        self.assertIn("plan.snapshot", err)
        self.assertTrue(err.endswith("plan: not verified\n"))

    def test_misuse(self) -> None:
        valid = self.arguments(PAIRS, None)
        end = valid.index("--")
        missing = str(self.directory / "missing" / "report.json")
        for name, arguments in {
            "no adapter": valid[:end],
            "empty adapter": valid[: end + 1],
            "no workers": [*valid[:end], "--workers", "0", *valid[end:]],
            "no number": [*valid[:end], "--workers", "two", *valid[end:]],
            "report directory": [*valid[:end], "--report", missing, *valid[end:]],
            "report replaces the plan": [*valid[:end], "--report", str(self.path), *valid[end:]],
            "limits": [*valid[:end], "--best-effort-limits", *valid[end:]],
            "selection": [*valid[:end], "--case", "demo.flat.000001", *valid[end:]],
            "no plan": ["run-plan", str(self.directory / "none.json"), *valid[2:]],
            "no corpus": [*valid[:end], "--corpus", missing, *valid[end:]],
        }.items():
            with self.subTest(name):
                with mock.patch("sys.stderr", io.StringIO()):
                    code, out, _ = self.call(arguments)
                self.assertEqual((code, out, self.saved.exists(), self.processes()), (2, "", False, 0))
        self.assertEqual(self.path.read_bytes(), self.plan(PAIRS))

    def test_saved_reports_are_read_but_not_replayed_or_compared(self) -> None:
        self.assertEqual(self.call(self.arguments(PAIRS, {"03": CRASH}))[0], 1)
        report, corpus = str(self.saved), str(self.copy.root)
        code, out, _ = self.call(["validate", report])
        self.assertEqual((code, out), (0, "valid: report version 7, recorded CI result failure (exit code 1)\n"))
        for format_ in ("text", "markdown"):
            code, out, err = self.call(["inspect", report, "--format", format_])
            self.assertEqual(code, 0, err)
            for text in ("workers", "group 2", "budget-exhausted", "plan_group", "demo.flat.000006/decode"):
                self.assertIn(text, out)
            code, out, err = self.call(["inspect", report, "--check", "demo.flat.000003/decode", "--format", format_])
            self.assertEqual(code, 0, err)
            self.assertIn("plan_group", out)
        before = self.processes()
        again = ["--report", str(self.directory / "new.json"), "--record", str(self.directory / "record.json")]
        for arguments in (
            ["preflight", report, "--corpus", corpus],
            ["replay", report, "--corpus", corpus, *again, "--", "adapter"],
            ["compare", "--peers", report, report, "--json", "-"],
        ):
            with self.subTest(arguments[0]):
                code, out, err = self.call(arguments)
                self.assertEqual((code, out, self.processes()), (1, "", before), err)
                self.assertIn("not supported", err)

    def test_the_recorded_plan_runs_again(self) -> None:
        arguments = self.arguments(PAIRS, {"02": WRONG})
        self.assertEqual(self.call(arguments)[0], 3)
        first = self.read()
        self.path.write_bytes(plan_text(first["plan"]["document"]).encode())
        self.saved.unlink()
        self.assertEqual(self.call(arguments)[0], 3)
        self.assertEqual(self.read(), first)


class WorkflowTest(unittest.TestCase):
    def test_every_example_of_the_workflow(self) -> None:
        """The commands, exit codes, and output come from the document, as in `test_readme.py`."""
        text = (ROOT / "docs" / "execution-plan.md").read_text(encoding="utf-8")
        text = text[text.index("## The whole workflow") : text.index("## Handoff to TestLab")]
        examples = EXAMPLE.findall(text)
        self.assertEqual(len(examples), len(re.findall(r"^opentlv-probe ", text, re.MULTILINE)))
        with tempfile.TemporaryDirectory(prefix="probe-workflow-") as directory:

            def call(example: str) -> subprocess.CompletedProcess[str]:
                arguments = [PYTHON if part == "python" else local(part) for part in shlex.split(example)[1:]]
                return subprocess.run(
                    [str(INSTALLED_CLI), *arguments], cwd=directory, capture_output=True, text=True, timeout=180
                )

            # Each command loads the whole Corpus. Only the first and the last one depend on the order.
            first, *others, last = [example for example, *_ in examples]
            results = [call(first)]
            with ThreadPoolExecutor(4) as pool:
                results += pool.map(call, others)
            results.append(call(last))
            for (example, code, stated, quoted), done in zip(examples, results, strict=True):
                with self.subTest(example):
                    self.assertEqual(str(done.returncode), code, done.stderr)
                    shown, output = lines(quoted), lines(done.stdout + done.stderr)
                    self.assertEqual(shown, output[-len(shown) :] if "last lines" in stated else output)
            serial, fast = (
                json.loads((Path(directory) / name).read_bytes()) for name in ("serial.json", "parallel.json")
            )
            for document in (serial, fast):
                del document["reproduction"]["command"], document["implementations"][0]["workers"]
            self.assertEqual(fast, serial)


if __name__ == "__main__":
    unittest.main()

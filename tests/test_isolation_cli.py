# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Isolation, continuation, and resource limits through the command `run` and the Python API.

Each execution runs `stub_adapter.py` as real child processes on a synthetic
snapshot with three checks, a, b, and c. The end-to-end tests start the
installed `opentlv-probe`; tests that need a platform without limits or a
surviving process run the command in this process and replace one function.
Every report must be valid for the schema and the offline reader, and its
counts must agree with the requests that the adapter processes received.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import time
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

from helpers import INSTALLED_CLI, SEQUENCE, SnapshotCopy
from test_execution import PYTHON, STUB, alive
from test_isolation import (
    CONTRACT,
    CRASH_B,
    OK,
    OTHER_BUILD,
    IsolationTestCase,
    enforced,
    missing_program,
    surviving,
)
from test_report_groups import OTHER, handshake
from test_run import KNOWN_DEFECTS_1, REVIEW, STUB_IMPLEMENTATION

import opentlv_probe
from opentlv_probe import (
    GROUPED_REPORT_SCHEMA,
    SESSIONS_REPORT_SCHEMA,
    AdapterCommand,
    Isolation,
    IsolationMode,
    LimitState,
    ResourceLimits,
    SelectionPolicy,
    StopReason,
    build_report,
    execute_sessions,
    report_error,
    resolve_limits,
    resources,
    session,
)
from opentlv_probe.cli import main
from opentlv_probe.reader import read_report

CRASHED = ["completed", "crashed", "not-run"]
CONTINUED = ["completed", "crashed", "completed"]


class Run(NamedTuple):
    code: int
    err: str
    document: dict[str, Any]

    @property
    def execution(self) -> dict[str, Any]:
        (execution,) = self.document["implementations"]
        return execution

    @property
    def statuses(self) -> list[str]:
        return [check["execution"]["status"] for check in self.execution["checks"]]

    @property
    def sent_by(self) -> list[int | None]:
        return [check["session"] for check in self.execution["checks"]]

    @property
    def stop(self) -> str:
        return self.execution["isolation"]["stop"]["reason"]


class CommandTestCase(IsolationTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.saved = self.directory / "report.json"

    def arguments(self, *options: str, scripts: tuple[list[str], ...] = (OK,)) -> list[str]:
        """Return the arguments of `run`. Each of `scripts` has the mode and the parameters of one adapter process."""
        for path in (self.record, self.saved, self.scripts.with_name("sessions.json.started")):
            path.unlink(missing_ok=True)
        declared = self.write("handshake.json", handshake(first=[SEQUENCE]))
        script = self.write("sessions.json", list(scripts))
        stub = [PYTHON, "-I", str(STUB), "ok", f"handshake={declared}", f"record={self.record}", f"sessions={script}"]
        command = ["run", "--corpus", str(self.copy.root), "--report", str(self.saved)]
        return [*command, *options, "--", *stub]

    def read(self, code: int, err: str, schema: str = SESSIONS_REPORT_SCHEMA) -> Run:
        """Read the report of a finished command, and check that it is valid and agrees with the exit code."""
        self.assertTrue(self.saved.exists(), err)
        document = json.loads(self.saved.read_bytes())
        self.assertIsNone(report_error(document))
        self.assertEqual([str(item) for item in read_report(self.saved.read_bytes()).diagnostics], [])
        self.assertEqual(document["schema"], schema)
        self.assertEqual(document["ci"]["exit_code"], code, err)
        reasons = ", ".join(document["ci"]["reasons"]) or "none"
        self.assertEqual(
            err.splitlines()[-1], f"result: {document['ci']['result']} (exit code {code}); reasons: {reasons}"
        )
        run = Run(code, err, document)
        if schema == SESSIONS_REPORT_SCHEMA and document["selection"]["checks"]:
            self.assertReconciled(SimpleNamespace(document=document))  # type: ignore[arg-type]
            self.assertEqual(run.execution["counts"]["attempted"], self.requests())
        return run

    def installed(self, *options: str, scripts: tuple[list[str], ...] = (OK,)) -> Run:
        """Run the installed command."""
        arguments = self.arguments(*options, scripts=scripts)
        done = subprocess.run([INSTALLED_CLI, *arguments], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.stdout, "")
        return self.read(done.returncode, done.stderr)

    def inside(self, *options: str, scripts: tuple[list[str], ...] = (OK,), **expected: Any) -> Run:
        """Run the command in this process, so that a test can replace a function."""
        out, err = io.StringIO(), io.StringIO()
        code = main(self.arguments(*options, scripts=scripts), out, err)
        return self.read(code, err.getvalue(), **expected)


class EndToEndTest(CommandTestCase):
    def test_continuation_after_a_crash(self) -> None:
        run = self.installed("--restart-budget", "2", scripts=(CRASH_B, OK))
        self.assertEqual((run.code, run.statuses, run.sent_by), (1, CONTINUED, [0, 0, 1]))
        self.assertEqual((self.started(), self.requests()), (2, 3))
        self.assertEqual(run.document["ci"]["reasons"], ["session-failed", "execution-error"])
        isolation = {"mode": "none", "restart_budget": 2, "restarts_used": 1}
        self.assertEqual(run.execution["isolation"], isolation | {"stop": {"reason": "finished", "detail": ""}})
        lines = run.err.splitlines()
        self.assertEqual(lines[0], "sessions: 2 sessions, isolation none, 1 of 2 restarts used")
        self.assertRegex(lines[1], r"^session 0: terminated: request 2 ended in crashed: ")
        self.assertEqual(lines[2], "stop: finished")
        self.assertRegex(lines[3], r"^summary: 3 selected, 3 attempted, 2 judged, 2 passed, .*, 1 errors, 0 not run$")
        # The other commands read the report, also when the recorded run failed.
        for command in (["validate"], ["inspect"], ["inspect", "--format", "markdown"]):
            shown = subprocess.run(
                [INSTALLED_CLI, *command, str(self.saved)], capture_output=True, text=True, encoding="utf-8", timeout=60
            )
            self.assertEqual((shown.returncode, shown.stderr), (0, ""))

    def test_isolation_of_every_check(self) -> None:
        run = self.installed("--isolation", "check")
        self.assertEqual((run.code, run.statuses, run.sent_by), (0, ["completed"] * 3, [0, 1, 2]))
        self.assertEqual((self.started(), self.requests()), (3, 3))
        self.assertEqual([item["start"] for item in run.execution["sessions"]], ["initial", "planned", "planned"])
        self.assertEqual({item["cleanup"] for item in run.execution["sessions"]}, {"confirmed"})
        self.assertIn("sessions: 3 sessions, isolation check, 0 of 0 restarts used\nstop: finished\n", run.err)

    def test_isolation_is_not_continuation(self) -> None:
        scripts = (OK, ["crash"], OK)
        run = self.installed("--isolation", "check", scripts=scripts)
        self.assertEqual((run.code, run.statuses, run.stop), (1, CRASHED, "budget-exhausted"))
        self.assertEqual(run.sent_by, [0, 1, None])
        self.assertIn("2 errors, 1 not run\n", run.err)
        self.assertRegex(run.err, r"stop: budget-exhausted: session 1 failed, and the restart budget is 0: ")
        run = self.installed("--isolation", "check", "--restart-budget", "1", scripts=scripts)
        self.assertEqual((run.code, run.statuses, run.stop), (1, CONTINUED, "finished"))
        self.assertEqual(run.sent_by, [0, 1, 2])

    def test_every_process_tree_is_cleaned_up(self) -> None:
        pidfiles = [self.directory / f"{number}.pid" for number in range(3)]
        first, second, third = (f"pidfile={path}" for path in pidfiles)
        options = ("--isolation", "check", "--restart-budget", "1")
        run = self.installed(*options, scripts=(["ok", first], ["crash", second], ["ok", third]))
        self.assertEqual((run.code, run.statuses), (1, CONTINUED))
        self.assertEqual([item["cleanup"] for item in run.execution["sessions"]], ["confirmed"] * 3)
        for path in pidfiles:
            pid, deadline = int(path.read_text(encoding="ascii")), time.monotonic() + 10
            while alive(pid) and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertFalse(alive(pid), path.name)

    @enforced
    def test_a_reached_limit(self) -> None:
        options = ("--cpu-time-limit", "1", "--memory-limit", "4096", "--restart-budget", "1")
        run = self.installed(*options, scripts=(["spin", "after=1"], OK))
        self.assertEqual((run.code, run.statuses), (1, ["completed", "resource-limit", "completed"]))
        self.assertEqual([item["limit_events"] for item in run.execution["sessions"]], [["cpu-time"], []])
        controls = run.execution["controls"]
        self.assertEqual((controls["cpu_time"]["requested_ms"], controls["cpu_time"]["effective_ms"]), (1000, 1000))
        self.assertEqual(controls["memory"]["effective_bytes"], 4096 * 2**20)
        for name in ("cpu_time", "memory"):
            self.assertEqual((controls[name]["state"], controls[name]["required"]), ("enforced", True))
        self.assertIn("session 0: limit reached: cpu-time\n", run.err)


class FailureTest(CommandTestCase):
    def test_each_failure_is_distinct(self) -> None:
        other = f"handshake={self.write('other.json', OTHER_BUILD)}"
        timeout = ("--response-timeout", "0.5")
        for name, options, scripts, statuses, stop, sessions in (
            ("timeout", timeout, (["hang", "after=1"], OK), ["completed", "timeout", "completed"], "finished", 2),
            ("protocol error", (), (["wrong-id", "after=1"], OK), ["completed", "protocol-error", "completed"],
             "finished", 2),
            ("budget", (), (["crash"],), ["crashed", "crashed", "not-run"], "budget-exhausted", 2),
            ("restart", (), (CRASH_B, ["no-version"]), CRASHED, "restart-failed", 2),
            ("identity", (), (CRASH_B, ["ok", other]), CRASHED, "handshake-changed", 2),
            ("setup", (), (["no-version"], OK), ["not-run"] * 3, "setup-failed", 1),
        ):
            with self.subTest(name):
                run = self.inside("--restart-budget", "1", *options, scripts=scripts)
                self.assertEqual((run.code, run.statuses, run.stop), (1, statuses, stop))
                self.assertEqual((len(run.execution["sessions"]), self.started()), (sessions, sessions))
                self.assertRegex(run.err, rf"(?m)^stop: {stop}(: .+)?$")
                self.assertIn(f"{statuses.count('not-run')} not run\n", run.err)

    def test_a_restart_that_does_not_start(self) -> None:
        start, number = session._start, iter(range(9))

        def changed(*arguments: Any) -> Any:
            return missing_program(1)(next(number), lambda: start(*arguments))

        with unittest.mock.patch.object(session, "_start", changed):
            run = self.inside("--restart-budget", "1", scripts=(CRASH_B,))
        self.assertEqual((run.code, run.statuses, run.stop), (1, CRASHED, "restart-failed"))
        self.assertIn("session 1: start-failed: ", run.err)

    def test_an_unconfirmed_cleanup(self) -> None:
        start = session._start
        for scripts, statuses, stop in ((OK, ["completed"] * 3, "finished"), (CRASH_B, CRASHED, "cleanup-failed")):
            with self.subTest(stop), unittest.mock.patch.object(
                session, "_start", lambda *arguments: surviving(0, lambda: start(*arguments))
            ):
                run = self.inside("--restart-budget", "1", scripts=(scripts,))
                self.assertEqual((run.code, run.statuses, run.stop, self.started()), (1, statuses, stop, 1))
                self.assertIn("session 0: the cleanup of its processes is not confirmed\n", run.err)

    def test_known_defects_never_hide_a_failure(self) -> None:
        normative = self.copy.read("demo/cases/demo.flat.000001.json")["normative"]
        subject = {name: normative[name] for name in ("standard", "configuration", "input")} | {"request": SEQUENCE}
        response = {"status": "completed", "observation": OTHER}
        wrong = f"responses={self.write('responses.json', [{'subject': subject, 'response': response}])}"
        declarations = [
            {"finding": check.case_id, "implementation": STUB_IMPLEMENTATION, "check_id": check.check_id,
             "descriptor": list(check.descriptor), "snapshot_sha256": self.snapshot.inputs.content,
                "digest": check.digest, "observation": OTHER, "review": REVIEW, "required": True}
            for check in self.selection.checks
        ]  # fmt: skip
        path = self.write("known.json", {"schema": KNOWN_DEFECTS_1, "declarations": declarations})
        options = ("--known-defects", path, "--restart-budget", "1")
        run = self.inside(*options, scripts=(["ok", wrong],))
        self.assertEqual((run.code, run.document["ci"]["reasons"]), (0, []))
        run = self.inside(*options, scripts=([*CRASH_B, wrong], ["ok", wrong]))
        self.assertEqual([check["disposition"] for check in run.execution["checks"]], ["known", None, "known"])
        self.assertEqual(run.document["ci"]["reasons"], ["session-failed", "execution-error", "missing-evidence"])
        self.assertEqual(run.code, 1)
        self.assertIn("declarations: 2 matched, 0 stale, 1 missing evidence, 0 out of scope\n", run.err)
        run = self.inside("--restart-budget", "1", scripts=([*CRASH_B, wrong], ["ok", wrong]))
        self.assertEqual(run.document["ci"]["reasons"], ["session-failed", "execution-error", "unresolved-mismatch"])
        self.assertEqual(run.code, 1)


class LimitTest(CommandTestCase):
    """A platform without resource limits."""

    LIMITS = ("--cpu-time-limit", "10", "--memory-limit", "512")

    def setUp(self) -> None:
        super().setUp()
        patch = unittest.mock.patch.dict(resources._MECHANISMS, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_an_unavailable_required_limit_starts_no_adapter(self) -> None:
        run = self.inside(*self.LIMITS, "--isolation", "check", "--restart-budget", "5")
        self.assertEqual((run.code, run.statuses, run.stop), (1, ["not-run"] * 3, "control-unavailable"))
        self.assertEqual((self.started(), run.execution["sessions"]), (0, []))
        for name in ("CPU time", "memory"):
            message = f"limit: the {name} limit is unavailable, so the adapter did not run: Probe has no {name} limit"
            self.assertIn(message, run.err)
        self.assertIn("sessions: 0 sessions, isolation check, 0 of 5 restarts used\nstop: control-unavailable: ", run.err)

    def test_best_effort_runs_without_the_limit_and_says_so(self) -> None:
        run = self.inside(*self.LIMITS, "--best-effort-limits")
        self.assertEqual((run.code, run.statuses, self.started()), (0, ["completed"] * 3, 1))
        for name, label in (("cpu_time", "CPU time"), ("memory", "memory")):
            control = run.execution["controls"][name]
            self.assertEqual((control["state"], control["required"]), ("unavailable", False))
            self.assertIn(f"limit: the {label} limit is unavailable, so the adapter ran without it: ", run.err)

    def test_the_api_decides_before_an_execution(self) -> None:
        controls = resolve_limits(ResourceLimits(memory=512))
        self.assertEqual(controls.refusal, "Probe has no memory limit for this platform")
        assert controls.memory is not None
        self.assertIs(controls.memory.state, LimitState.UNAVAILABLE)
        self.assertEqual(resolve_limits(ResourceLimits(memory=512, required=False)).refusal, "")


class OptionTest(CommandTestCase):
    def test_each_option_selects_version_4(self) -> None:
        for options in (
            ("--isolation", "none"),
            ("--restart-budget", "0"),
            ("--report-version", "6"),
            ("--isolation", "none", "--report-version", "6"),
        ):
            with self.subTest(options):
                run = self.inside(*options)
                self.assertEqual((run.code, self.started()), (0, 1))
                isolation = {"mode": "none", "restart_budget": 0, "restarts_used": 0}
                self.assertEqual(run.execution["isolation"], isolation | {"stop": {"reason": "finished", "detail": ""}})
                controls = run.execution["controls"]
                self.assertEqual((controls["cpu_time"], controls["memory"]), (None, None))
                self.assertEqual(run.document["reproduction"]["command"][0], "opentlv-probe")
                self.assertEqual(run.document["reproduction"]["command"][6:][: len(options)], list(options))

    @enforced
    def test_each_limit_selects_version_4(self) -> None:
        for option, name in (("--cpu-time-limit", "cpu_time"), ("--memory-limit", "memory")):
            with self.subTest(option):
                controls = self.inside(option, "4096").execution["controls"]
                self.assertEqual([key for key in ("cpu_time", "memory") if controls[key] is not None], [name])

    def test_the_default_keeps_its_session_report_and_output(self) -> None:
        with unittest.mock.patch("opentlv_probe.cli.execute_sessions", side_effect=AssertionError):
            run = self.inside(schema=GROUPED_REPORT_SCHEMA)
            self.assertEqual(run.code, 0)
            self.assertEqual(run.err.splitlines()[0], "session: completed")
            self.assertNotIn("not run", run.err)
            run = self.inside("--report-version", "5", scripts=(CRASH_B,), schema="urn:opentlv:probe:schema:report:5")
        self.assertEqual((run.code, run.statuses, self.started()), (1, CRASHED, 1))
        # One session of version 4 has the same evidence of each check that was sent, and the same CI result.
        four = self.inside("--report-version", "6", scripts=(CRASH_B,))
        self.assertEqual(four.document["ci"], run.document["ci"])
        for new, old in zip(four.execution["checks"][:2], run.execution["checks"][:2], strict=True):
            self.assertEqual({name: value for name, value in new.items() if name != "session"}, old)

    def test_misuse_starts_nothing_and_writes_no_report(self) -> None:
        limits = ("--best-effort-limits", "--memory-limit", "1")
        for options, message in (
            (("--isolation", "case"), "invalid choice"),
            (("--restart-budget", "-1"), "it is not a whole number"),
            (("--restart-budget", "1.5"), "it is not a whole number"),
            (("--restart-budget", "1_0"), "it is not a whole number"),
            (("--restart-budget", ""), "it is not a whole number"),
            (("--restart-budget", str(2**53)), "restart_budget must be an integer from 0 to 9007199254740991"),
            (("--cpu-time-limit", "0"), "cpu_time must be an integer from 1 to 9007199254740"),
            (("--cpu-time-limit", "0.5"), "it is not a whole number"),
            (("--cpu-time-limit", "9007199254741"), "cpu_time must be an integer"),
            (("--memory-limit", "0"), "memory must be an integer from 1 to 8589934591"),
            (("--memory-limit", "9" * 5000), "--memory-limit"),
            (("--best-effort-limits",), "--best-effort-limits needs --cpu-time-limit or --memory-limit"),
            (("--best-effort-limits", "--isolation", "check"), "--best-effort-limits needs"),
            (("--report-version", "5", "--isolation", "none"), "--isolation needs report version 6"),
            (("--report-version", "5", "--restart-budget", "0"), "--restart-budget needs report version 6"),
            (("--report-version", "5", "--cpu-time-limit", "1"), "--cpu-time-limit needs report version 6"),
            (("--report-version", "5", *limits), "--memory-limit needs report version 6"),
        ):
            with self.subTest(options=[option[:20] for option in options]):
                out, err = io.StringIO(), io.StringIO()
                with unittest.mock.patch("sys.stderr", err):
                    code = main(self.arguments(*options), out, err)
                self.assertEqual((code, out.getvalue()), (2, ""))
                self.assertIn(message, err.getvalue())
                self.assertEqual((self.started(), self.saved.exists()), (0, False))

    def test_other_commands_have_no_such_options(self) -> None:
        for command in ("select", "preflight", "replay"):
            with self.subTest(command), unittest.mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(main([command, "x", "--corpus", ".", "--memory-limit", "1"], io.StringIO()), 2)

    def test_nothing_to_execute(self) -> None:
        with self.subTest("empty selection"):
            out, err = io.StringIO(), io.StringIO()
            arguments = self.arguments("--isolation", "check")
            arguments[2] = str(self.empty())
            run = self.read(main(arguments, out, err), err.getvalue())
            self.assertEqual((run.code, run.stop), (1, "finished"))
            self.assertEqual(run.document["ci"]["reasons"], ["no-judged-checks"])
        with self.subTest("unusable collection"):
            root = self.empty()
            (root / "registry.json").write_text("{}", encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            arguments = self.arguments("--isolation", "check")
            arguments[2] = str(root)
            run = self.read(main(arguments, out, err), err.getvalue())
            self.assertEqual((run.code, run.document["implementations"], self.started()), (1, [], 0))

    def empty(self) -> Path:
        """Return a snapshot whose conformance collection has no case."""
        copy = SnapshotCopy(self)
        copy.add_demo_domain()
        return copy.root


class ApiTest(CommandTestCase):
    def test_every_name_of_the_api_is_exported(self) -> None:
        self.assertEqual(sorted(opentlv_probe.__all__), sorted(set(opentlv_probe.__all__)))
        for name in opentlv_probe.__all__:
            self.assertTrue(hasattr(opentlv_probe, name), name)

    def test_the_command_and_the_api_give_the_same_evidence(self) -> None:
        run = self.inside("--isolation", "check", "--restart-budget", "1", scripts=(OK, ["crash"], OK))
        # The adapter command is the same, so its processes start with the first script again.
        self.scripts.with_name("sessions.json.started").unlink()
        command = run.execution["command"]
        result = execute_sessions(
            AdapterCommand(command["program"], tuple(command["arguments"])),
            self.snapshot,
            self.selection.checks,
            isolation=Isolation(IsolationMode.CHECK, restart_budget=1),
        )
        self.assertIs(result.stop, StopReason.FINISHED)
        self.assertFalse(result.complete)
        report = build_report(self.snapshot, SelectionPolicy(), self.selection, [result], report_version=6)
        document = json.loads(report.to_json())
        for name in ("implementations", "selection", "ci", "schema"):
            self.assertEqual(document[name], run.document[name])

    @enforced
    def test_the_example_of_the_contract(self) -> None:
        text = CONTRACT.read_text(encoding="utf-8")
        (code,) = re.findall(r"(?ms)^```python\n(.*?)^```$", text)
        arguments = self.arguments()
        program, *adapter = arguments[arguments.index("--") + 1 :]
        for old, new in (
            ('"path/to/opentlv-corpus"', repr(str(self.copy.root))),
            ('"path/to/adapter"', f"{program!r}, {tuple(adapter)!r}"),
        ):
            self.assertEqual(code.count(old), 1)
            code = code.replace(old, new)
        names: dict[str, Any] = {}
        exec(compile(code, str(CONTRACT), "exec"), names)
        self.assertEqual((names["report"].exit_code, len(names["result"].sessions), self.started()), (0, 3, 3))
        self.assertIsNone(report_error(names["report"].document))

    def test_the_default_settings_are_one_session_without_limits(self) -> None:
        self.assertEqual(Isolation(), Isolation(IsolationMode.NONE, 0))
        self.assertEqual(ResourceLimits(), ResourceLimits(None, None, True))


if __name__ == "__main__":
    unittest.main()

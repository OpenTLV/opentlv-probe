# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Generic adapter sessions without a snapshot, a check, or an expectation.

Every test calls `run_session` with literal subjects and starts
`stub_adapter.py` as a real child process. `test_execution.py` covers the
same session through `execute` with checks of the Corpus.
"""

from __future__ import annotations

import ast
import dataclasses
import json
import sys
import tempfile
import time
import unittest
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from test_execution import CONTROLS, PYTHON, SHORT, STUB, alive

from opentlv_probe import (
    AdapterCommand,
    ExecutionControls,
    ExecutionStatus,
    Handshake,
    SessionStatus,
    adapter,
    resources,
    session,
)
from opentlv_probe.adapter import Subject
from opentlv_probe.session import HandshakeRejected, Plan, SessionOutcome, run_session

SUBJECTS = tuple(
    Subject(
        standard={"ref": "urn:opentlv:corpus:standard:synthetic:1", "rules": "any"},
        configuration={"number": number},
        input={"text": "ž"},
        request={"operation": "echo", "strictness": "none", "view": "whole"},
    )
    for number in range(3)
)
COMPLETED, NOT_RUN = ExecutionStatus.COMPLETED, ExecutionStatus.NOT_RUN


class SessionTestCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-session-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.record = self.directory / "stdin.jsonl"
        self.handshakes: list[Handshake] = []

    def planned(self, subjects: Sequence[Subject]) -> Plan:
        def plan(handshake: Handshake) -> Sequence[Subject]:
            self.handshakes.append(handshake)
            return subjects

        return plan

    def arguments(self, mode: str, **parameters: str) -> tuple[str, ...]:
        return ("-I", str(STUB), mode, *(f"{name}={value}" for name, value in parameters.items()))

    def run_stub(
        self,
        mode: str,
        plan: Plan | None = None,
        controls: ExecutionControls = CONTROLS,
        **parameters: str,
    ) -> SessionOutcome:
        arguments = self.arguments(mode, **{"record": str(self.record), **parameters})
        return run_session(AdapterCommand(PYTHON, arguments), plan or self.planned(SUBJECTS), controls)

    def received(self) -> list[dict[str, object]]:
        return [json.loads(line) for line in self.record.read_bytes().splitlines()]

    def statuses(self, outcome: SessionOutcome) -> list[ExecutionStatus]:
        return [item.status for item in outcome.outcomes]


def package_imports(module: ModuleType) -> dict[str, set[str]]:
    """Return the names that a module imports from other modules of the package, wherever the import is."""
    assert module.__file__ is not None
    found: dict[str, set[str]] = {}
    for node in ast.walk(ast.parse(Path(module.__file__).read_bytes())):
        if isinstance(node, ast.ImportFrom) and (node.level or (node.module or "").startswith("opentlv_probe")):
            found.setdefault(node.module or "", set()).update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("opentlv_probe"):
                    found.setdefault(alias.name, set())
    return found


class ModuleBoundaryTest(unittest.TestCase):
    def test_generic_modules_import_no_conformance_names(self) -> None:
        self.assertEqual(set(package_imports(session)), {"adapter", "resources"})
        self.assertEqual(package_imports(resources), {})
        imports = package_imports(adapter)
        self.assertEqual(set(imports), {"model", "schemas", "strictjson", "support"})
        # Protocol data that both sides share, and no case, check, or decision.
        self.assertEqual(imports["model"], {"Request"})
        self.assertEqual(imports["support"], {"StandardSupport", "SupportDeclaration"})


class RequestTest(SessionTestCase):
    def test_requests_follow_the_plan(self) -> None:
        result = self.run_stub("ok")
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(self.statuses(result), [COMPLETED] * 3)
        self.assertEqual([item.request_id for item in result.outcomes], ["1", "2", "3"])
        for item in result.outcomes:
            assert item.response is not None
            self.assertEqual(item.response.observation, {"outcome": "accept", "elements": []})
        self.assertEqual(self.handshakes, [result.handshake])
        self.assertEqual(
            self.received(),
            [
                {"type": "hello", "versions": [1]},
                *(
                    {"type": "request", "id": str(number), **dataclasses.asdict(subject)}
                    for number, subject in enumerate(SUBJECTS, start=1)
                ),
            ],
        )
        self.assertEqual((result.exit_status, result.terminated), (0, False))
        self.assertEqual(result.containment, "job-object" if sys.platform == "win32" else "process-group")

    def test_empty_plan(self) -> None:
        result = self.run_stub("ok", self.planned(()))
        self.assertEqual(result.status, SessionStatus.COMPLETED, result.detail)
        self.assertEqual(result.outcomes, ())
        self.assertEqual(len(self.received()), 1)

    def test_failures_keep_earlier_outcomes(self) -> None:
        short = ExecutionControls(response_timeout=SHORT)
        bounded = ExecutionControls(record_limit=1024)
        cases = (
            ("crash", CONTROLS, ExecutionStatus.CRASHED),
            ("hang", short, ExecutionStatus.TIMEOUT),
            ("wrong-id", CONTROLS, ExecutionStatus.PROTOCOL_ERROR),
            ("overlong", bounded, ExecutionStatus.PROTOCOL_ERROR),
        )
        for mode, controls, status in cases:
            with self.subTest(mode):
                result = self.run_stub(mode, controls=controls, after="1", size="4096")
                self.assertEqual(result.status, SessionStatus.TERMINATED, result.detail)
                self.assertEqual(self.statuses(result), [COMPLETED, status, NOT_RUN])
                self.assertIn(f"request 2 ended in {status}", result.detail)
                self.assertEqual((result.outcomes[1].request_id, result.outcomes[1].response), ("2", None))
                self.assertEqual((result.outcomes[2].request_id, result.outcomes[2].detail), (None, result.detail))

    def test_invalid_subject_is_not_sent(self) -> None:
        # Each request is built just before it is sent, so the failure
        # keeps the first observation.
        invalid = dataclasses.replace(SUBJECTS[1], standard={"ref": "other"})
        result = self.run_stub("ok", self.planned((SUBJECTS[0], invalid, SUBJECTS[2])))
        self.assertEqual(result.status, SessionStatus.HARNESS_ERROR, result.detail)
        self.assertEqual(self.statuses(result), [COMPLETED, ExecutionStatus.HARNESS_ERROR, NOT_RUN])
        self.assertIn("request 2 is invalid", result.outcomes[1].detail)
        self.assertTrue(result.terminated)
        self.assertEqual(len(self.received()), 2)


class PlanTest(SessionTestCase):
    def assertGone(self, pidfile: Path) -> None:
        pid = int(pidfile.read_text(encoding="ascii"))
        deadline = time.monotonic() + 10
        while alive(pid):
            if time.monotonic() > deadline:
                self.fail(f"the grandchild {pid} outlived the session")
            time.sleep(0.05)

    def test_plan_is_not_called_without_a_handshake(self) -> None:
        missing = AdapterCommand(str(self.directory / "missing-adapter"))
        for result, status in (
            (run_session(missing, self.planned(SUBJECTS)), SessionStatus.START_FAILED),
            (self.run_stub("banner"), SessionStatus.HANDSHAKE_FAILED),
        ):
            with self.subTest(status):
                self.assertEqual(result.status, status, result.detail)
                self.assertEqual(result.outcomes, ())
                self.assertIsNone(result.handshake)
        self.assertEqual(self.handshakes, [])

    def test_failed_plans_send_nothing_and_clean_up(self) -> None:
        cases = (
            (HandshakeRejected("not usable"), SessionStatus.HANDSHAKE_FAILED, "not usable"),
            (RuntimeError("defect"), SessionStatus.HARNESS_ERROR, "Probe failed during the session: RuntimeError('defect')"),
        )
        for number, (error, status, detail) in enumerate(cases):
            with self.subTest(status):

                def plan(handshake: Handshake, error: Exception = error) -> Sequence[Subject]:
                    raise error

                pidfile = self.directory / f"grandchild-{number}.pid"
                record = self.directory / f"stdin-{number}.jsonl"
                result = self.run_stub("ok", plan, pidfile=str(pidfile), record=str(record))
                self.assertEqual((result.status, result.detail), (status, detail))
                self.assertEqual(result.outcomes, ())
                self.assertIsNotNone(result.handshake)
                self.assertTrue(result.terminated)
                self.assertEqual(len(record.read_bytes().splitlines()), 1)
                self.assertGone(pidfile)


if __name__ == "__main__":
    unittest.main()

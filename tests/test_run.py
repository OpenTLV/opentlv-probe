# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The `run` command with the Probe-owned stub adapter.

Each test runs the command-line interface in process. It starts
`stub_adapter.py` as a real child process and checks the exit code and the
report file. Correct observations come from the published `decode`
transcript of the adapter protocol; wrong observations are injected
through the stub's `responses` file. No expectation is ever changed.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import sys
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path
from typing import Any
from unittest import mock

from helpers import DEMO_REF, DIGEST_COMPLETE, REGISTRY, SNAPSHOT, SnapshotCopy, demo_assertion
from stub_adapter import HANDSHAKE as STUB_HANDSHAKE

from opentlv_probe import REPORT_SCHEMA, build_report, report_error
from opentlv_probe.cli import main

STUB = Path(__file__).resolve().parent / "stub_adapter.py"
# See test_execution: the stub runs on the base interpreter.
PYTHON = getattr(sys, "_base_executable", sys.executable)
TRANSCRIPT = files("opentlv_probe") / "protocol" / "transcripts" / "1"
SUBJECT = ("standard", "configuration", "input", "request")


def transcript_responses() -> list[dict[str, Any]]:
    """Pair each request of the decode transcript with its response."""
    requests = [json.loads(line) for line in (TRANSCRIPT / "decode.stdin.jsonl").read_text("utf-8").splitlines()]
    responses = [json.loads(line) for line in (TRANSCRIPT / "decode.stdout.jsonl").read_text("utf-8").splitlines()]
    pairs = []
    for request, response in zip(requests[1:], responses[1:], strict=True):
        assert request["id"] == response["id"]
        pairs.append(
            {
                "subject": {name: request[name] for name in SUBJECT},
                "response": {name: value for name, value in response.items() if name not in ("type", "id")},
            }
        )
    return pairs


class RunTestCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-run-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.report = self.directory / "report.json"

    def responses_file(self, pairs: list[dict[str, Any]]) -> str:
        path = self.directory / "responses.json"
        path.write_text(json.dumps(pairs), encoding="utf-8")
        return str(path)

    def run_probe(
        self,
        *options: str,
        corpus: Path = SNAPSHOT,
        mode: str = "ok",
        report: str | None = None,
        **parameters: str,
    ) -> tuple[int, str, str]:
        adapter = [PYTHON, "-I", str(STUB), mode, *(f"{name}={value}" for name, value in parameters.items())]
        arguments = ["run", "--corpus", str(corpus), "--report", report or str(self.report), *options, "--", *adapter]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(arguments, out, err)
        return code, out.getvalue(), err.getvalue()

    def example(self, *options: str, **parameters: str) -> tuple[int, str, str]:
        return self.run_probe("--collection", "example", "--include-deprecated", *options, **parameters)

    def read_report(self) -> dict[str, Any]:
        document = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertIsNone(report_error(document))
        self.assertEqual(document["schema"], REPORT_SCHEMA)
        return document

    def assertExit(self, result: tuple[int, str, str], code: int, *reasons: str) -> dict[str, Any]:
        self.assertEqual(result[0], code, result[2])
        document = self.read_report()
        self.assertEqual(document["ci"]["exit_code"], code)
        self.assertEqual(document["ci"]["reasons"], list(reasons))
        self.assertIn(f"(exit code {code})", result[2])
        return document


class ExitCodeTest(RunTestCase):
    def test_success(self) -> None:
        result = self.example(responses=self.responses_file(transcript_responses()))
        document = self.assertExit(result, 0)
        (implementation,) = document["implementations"]
        self.assertEqual(implementation["counts"]["judged"], 3)
        self.assertEqual(implementation["counts"]["pass"], 3)
        rejection = implementation["checks"][2]
        self.assertEqual((rejection["verdict"], rejection["reason_match"]), ("pass", "exact"))
        self.assertEqual(rejection["response"]["native_code"], "E_TRUNCATED")
        self.assertEqual(rejection["state"], "deprecated")
        self.assertEqual(implementation["checks"][0]["digest"], DIGEST_COMPLETE)
        self.assertEqual(document["reproduction"]["command"][:2], ["opentlv-probe", "run"])
        self.assertIn("summary: 3 selected, 3 attempted, 3 judged, 3 passed, 0 failed", result[2])

    def test_unresolved_mismatch(self) -> None:
        document = self.assertExit(self.example(), 3, "unresolved-mismatch")
        verdicts = [check["verdict"] for check in document["implementations"][0]["checks"]]
        self.assertEqual(verdicts, ["fail", "fail", "fail"])
        self.assertEqual(
            [check["disposition"] for check in document["implementations"][0]["checks"]], ["unresolved"] * 3
        )

    def test_reason_match_never_changes_the_exit_code(self) -> None:
        pairs = transcript_responses()
        pairs[2]["response"] = {"status": "completed", "observation": {"outcome": "reject", "reason": "truncated"}}
        document = self.assertExit(self.example(responses=self.responses_file(pairs)), 0)
        self.assertEqual(document["implementations"][0]["checks"][2]["reason_match"], "ancestor")
        pairs[2]["response"] = {"status": "completed", "observation": {"outcome": "reject"}, "native_code": "E_X"}
        document = self.assertExit(self.example(responses=self.responses_file(pairs)), 0)
        self.assertEqual(document["implementations"][0]["checks"][2]["reason_match"], "unavailable")

    def test_execution_failure_takes_precedence_over_a_mismatch(self) -> None:
        pairs = transcript_responses()
        pairs[1]["response"]["observation"]["elements"][0]["value"] = "fe"
        result = self.example(mode="exit-nonzero", responses=self.responses_file(pairs))
        document = self.assertExit(result, 1, "session-failed", "unresolved-mismatch")
        self.assertEqual(document["implementations"][0]["session"]["status"], "exit-failed")
        self.assertEqual(document["implementations"][0]["counts"]["fail"], 1)

    def test_crash_is_an_execution_error(self) -> None:
        document = self.assertExit(
            self.example(mode="crash"), 1, "session-failed", "execution-error", "no-judged-checks"
        )
        checks = document["implementations"][0]["checks"]
        self.assertEqual([check["execution"]["status"] for check in checks], ["crashed", "not-run", "not-run"])
        self.assertEqual([check["verdict"] for check in checks], ["error"] * 3)
        self.assertIn("internal error", document["implementations"][0]["session"]["stderr"]["text"])

    def test_timeout_uses_the_given_control(self) -> None:
        document = self.assertExit(
            self.example("--response-timeout", "0.5", mode="hang"),
            1,
            "session-failed",
            "execution-error",
            "no-judged-checks",
        )
        implementation = document["implementations"][0]
        self.assertEqual(implementation["session"]["controls"]["response_timeout_ms"], 500)
        self.assertEqual(implementation["checks"][0]["execution"]["status"], "timeout")

    def test_adapter_that_cannot_start(self) -> None:
        missing = str(self.directory / "missing-adapter")
        arguments = ["run", "--corpus", str(SNAPSHOT), "--collection", "example", "--report", str(self.report)]
        out, err_ = io.StringIO(), io.StringIO()
        code = main([*arguments, "--", missing], out, err_)
        self.assertEqual(code, 1, err_.getvalue())
        document = self.read_report()
        self.assertEqual(document["implementations"][0]["session"]["status"], "start-failed")
        self.assertEqual(
            document["ci"]["reasons"], ["session-failed", "execution-error", "no-judged-checks"]
        )


class InsufficientEvidenceTest(RunTestCase):
    def test_empty_selection(self) -> None:
        document = self.assertExit(self.run_probe(corpus=SnapshotCopy(self).root), 1, "no-judged-checks")
        implementation = document["implementations"][0]
        self.assertEqual(implementation["counts"]["selected"], 0)
        self.assertEqual(implementation["session"]["status"], "completed")
        self.assertEqual(implementation["adapter"], {"name": "stub-adapter", "version": "0"})

    def test_all_unsupported_by_the_declaration(self) -> None:
        handshake = copy.deepcopy(STUB_HANDSHAKE)
        handshake["standards"][0]["configurations"] = False
        path = self.directory / "handshake.json"
        path.write_text(json.dumps(handshake), encoding="utf-8")
        document = self.assertExit(self.example(handshake=str(path)), 1, "no-judged-checks")
        checks = document["implementations"][0]["checks"]
        self.assertEqual({check["verdict"] for check in checks}, {"unsupported"})
        self.assertEqual({check["request_id"] for check in checks}, {None})
        self.assertEqual(document["implementations"][0]["counts"]["attempted"], 0)

    def test_limits_and_support_conflicts_are_preserved(self) -> None:
        document = self.assertExit(self.example(mode="unsupported"), 1, "support-conflict", "no-judged-checks")
        checks = document["implementations"][0]["checks"]
        self.assertEqual([check["verdict"] for check in checks], ["unsupported"] * 3)
        self.assertEqual([check["undeclared_limit"] for check in checks], [False, True, False])
        self.assertEqual([check["support_conflict"] for check in checks], [False, False, True])
        self.assertEqual(checks[0]["response"]["limit"], "value-length")
        self.assertEqual(checks[0]["response"]["native_code"], "E2BIG")

    def test_missing_required_capability_leaves_zero_judged(self) -> None:
        snapshot = SnapshotCopy(self)
        snapshot.add_demo_domain()
        snapshot.write_demo_case(1, [demo_assertion("decode", requires=["view-first"])])
        handshake = copy.deepcopy(STUB_HANDSHAKE)
        handshake["standards"][0]["ref"] = DEMO_REF
        path = self.directory / "handshake.json"
        path.write_text(json.dumps(handshake), encoding="utf-8")
        document = self.assertExit(self.run_probe(corpus=snapshot.root, handshake=str(path)), 1, "no-judged-checks")
        (implementation,) = document["implementations"]
        counts = implementation["counts"]
        self.assertEqual([counts[key] for key in ("selected", "attempted", "judged", "not_applicable")], [1, 0, 0, 1])
        (check,) = implementation["checks"]
        self.assertEqual(check["execution"]["status"], "not-applicable")
        self.assertIsNone(check["request_id"])

    def test_unusable_collection(self) -> None:
        snapshot = SnapshotCopy(self)
        snapshot.write_bytes(REGISTRY, b"{}")
        document = self.assertExit(
            self.run_probe(corpus=snapshot.root), 1, "corpus-unusable", "corpus-defect", "no-judged-checks"
        )
        self.assertEqual(document["implementations"], [])
        self.assertFalse(document["corpus"]["usable"])
        self.assertEqual(document["corpus"]["defects"][0]["code"], "registry.schema")


class OutputTest(RunTestCase):
    def test_report_on_standard_output(self) -> None:
        code, out, err = self.example(report="-", responses=self.responses_file(transcript_responses()))
        self.assertEqual(code, 0, err)
        document = json.loads(out)
        self.assertIsNone(report_error(document))
        self.assertFalse(self.report.exists())
        self.assertFalse(document["corpus"]["conformance_evidence"])
        self.assertIn("never conformance evidence", err)

    def test_invalid_report_is_never_written(self) -> None:
        def corrupt_exit_code(document: dict[str, Any]) -> None:
            document["ci"]["exit_code"] = 7

        def unserializable(document: dict[str, Any]) -> None:
            document["selection"]["cases"] = {"example.case.000001"}

        for corrupt in (corrupt_exit_code, unserializable):

            def build(*arguments: Any, corrupt: Any = corrupt, **options: Any) -> Any:
                report = build_report(*arguments, **options)
                corrupt(report.document)
                return report

            for target in ("-", str(self.report)):
                with self.subTest(corrupt=corrupt.__name__, target=target):
                    with mock.patch("opentlv_probe.cli.build_report", build):
                        code, out, err = self.example(
                            report=target, responses=self.responses_file(transcript_responses())
                        )
                    self.assertEqual((code, out), (1, ""), err)
                    self.assertIn("the report is invalid against its schema, so it was not written", err)
                    self.assertNotIn("(exit code", err)
                    self.assertFalse(self.report.exists())


class MisuseTest(RunTestCase):
    def assertMisuse(self, result: tuple[int, str, str], message: str) -> None:
        code, out, err = result
        self.assertEqual((code, out), (2, ""), err)
        self.assertIn(message, err)
        self.assertFalse(self.report.exists())

    def test_report_directory_must_exist(self) -> None:
        self.assertMisuse(self.example(report=str(self.directory / "missing" / "report.json")), "does not exist")
        self.assertMisuse(self.example(report=str(self.directory)), "is a directory")

    def test_unknown_case(self) -> None:
        self.assertMisuse(self.run_probe("--case", "fixed.flat.000019"), "has no case fixed.flat.000019")

    def test_missing_snapshot(self) -> None:
        self.assertMisuse(self.run_probe(corpus=SNAPSHOT / "missing"), "is not a directory")

    def test_invalid_options(self) -> None:
        for options in (("--response-timeout", "0"), ("--exit-timeout", "nan"), ("--handshake-timeout", "x")):
            with self.subTest(options=options):
                self.assertMisuse(self.example(*options), "is not a positive number of seconds")

    def test_adapter_is_required(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["run", "--corpus", str(SNAPSHOT), "--report", str(self.report)], out, err)
        self.assertEqual(code, 2)
        self.assertFalse(self.report.exists())


if __name__ == "__main__":
    unittest.main()

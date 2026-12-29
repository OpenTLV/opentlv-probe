# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The `run` command with the Probe-owned stub adapter.

Each test runs the command-line interface in process. It starts
`stub_adapter.py` as a real child process and checks the exit code and the
report file. Correct observations come from the published `decode`
transcript of the adapter protocol; wrong observations are injected
through the stub's `responses` file. No expectation is ever changed.
Known-defect documents are written for the stub's implementation identity,
so that each outcome of a declaration follows from injected observations.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import sys
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path
from typing import Any
from unittest import mock

from helpers import (
    DEMO_REF,
    DIGEST_COMPLETE,
    DIGEST_EXAMPLE_2,
    DIGEST_EXAMPLE_3,
    REGISTRY,
    SNAPSHOT,
    SnapshotCopy,
    demo_assertion,
)
from stub_adapter import HANDSHAKE as STUB_HANDSHAKE

from opentlv_probe import GROUPED_REPORT_SCHEMA, build_report, report_error
from opentlv_probe.cli import main
from opentlv_probe.reader import read_report

STUB = Path(__file__).resolve().parent / "stub_adapter.py"
# See test_execution: the stub runs on the base interpreter.
PYTHON = getattr(sys, "_base_executable", sys.executable)
TRANSCRIPT = files("opentlv_probe") / "protocol" / "transcripts" / "2"
SUBJECT = ("standard", "configuration", "input", "request")
KNOWN_DEFECTS_1 = "urn:opentlv:probe:schema:known-defects:2"
DIGESTS = {
    "example.case.000001/decode": DIGEST_COMPLETE,
    "example.case.000002/decode": DIGEST_EXAMPLE_2,
    "example.case.000003/decode": DIGEST_EXAMPLE_3,
}
EMPTY = {"outcome": "accept", "elements": []}
"""The stub's default observation, which fails every example check."""
STUB_IMPLEMENTATION = STUB_HANDSHAKE["implementation"]
REVIEW = {"status": "reviewed", "reviewers": ["run-reviewer"], "date": "2026-12-16"}


def declaration(
    check_id: str,
    observation: dict[str, Any] | None = None,
    *,
    finding: str = "EX-1",
    required: bool = True,
    implementation: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "finding": finding,
        "implementation": implementation or STUB_IMPLEMENTATION,
        "check_id": check_id,
        "digest": DIGESTS[check_id],
        "descriptor": ['urn:opentlv:corpus:standard:fixed', 'flat', 'decode', 'strict', 'sequence'],
        "snapshot_sha256": "ed7a8c1efe3d9d2c76bb6672a0af350525435542ba10d6976c81053b2a279be5",
        "observation": observation or EMPTY,
        "review": REVIEW,
        "required": required,
    }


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

    def known_defects_file(self, *declarations: dict[str, Any], name: str = "known-defects.json") -> str:
        path = self.directory / name
        document = {"schema": KNOWN_DEFECTS_1, "declarations": list(declarations)}
        path.write_text(json.dumps(document), encoding="utf-8")
        return str(path)

    def read_report(self, schema: str = GROUPED_REPORT_SCHEMA) -> dict[str, Any]:
        document = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertIsNone(report_error(document))
        self.assertEqual(read_report(self.report.read_bytes()).diagnostics, ())
        self.assertEqual(document["schema"], schema)
        return document

    def assertExit(
        self, result: tuple[int, str, str], code: int, *reasons: str, schema: str = GROUPED_REPORT_SCHEMA
    ) -> dict[str, Any]:
        self.assertEqual(result[0], code, result[2])
        document = self.read_report(schema)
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
        self.assertEqual(document["corpus"]["defects"][0]["code"], "snapshot.identity-mismatch")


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


class KnownDefectsTest(RunTestCase):
    """`run --known-defects`: report version 2, each outcome, and its exit code."""

    def declared(self, *declarations: dict[str, Any], options: tuple[str, ...] = (), **parameters: str) -> Any:
        path = self.known_defects_file(*declarations)
        return self.example("--known-defects", path, *options, **parameters), path

    def assertSameEvidence(self, first: dict[str, Any], second: dict[str, Any]) -> None:
        ignored = ("disposition", "declaration")
        for old, new in zip(first["implementations"][0]["checks"], second["implementations"][0]["checks"], strict=True):
            self.assertEqual(
                {name: value for name, value in old.items() if name not in ignored},
                {name: value for name, value in new.items() if name not in ignored},
            )

    def test_exact_reviewed_declarations_tolerate_the_findings(self) -> None:
        undeclared = self.assertExit(self.example(), 3, "unresolved-mismatch")
        result, path = self.declared(*(declaration(check_id) for check_id in DIGESTS))
        document = self.assertExit(result, 0, schema=GROUPED_REPORT_SCHEMA)
        self.assertSameEvidence(undeclared, document)
        known_defects = document["known_defects"]
        self.assertEqual(known_defects["path"], path)
        self.assertEqual(known_defects["schema"], KNOWN_DEFECTS_1)
        self.assertEqual(known_defects["sha256"], hashlib.sha256(Path(path).read_bytes()).hexdigest())
        self.assertEqual([item["check_id"] for item in known_defects["declarations"]], list(DIGESTS))
        (implementation,) = document["implementations"]
        self.assertEqual({item["outcome"] for item in implementation["declarations"]}, {"matched"})
        checks = implementation["checks"]
        self.assertEqual([check["verdict"] for check in checks], ["fail"] * 3)
        self.assertEqual([check["disposition"] for check in checks], ["known"] * 3)
        self.assertEqual([check["declaration"] for check in checks], [0, 1, 2])
        self.assertEqual([check["response"]["observation"] for check in checks], [EMPTY] * 3)
        self.assertIn("--known-defects", document["reproduction"]["command"])
        self.assertIn("3 failed, 0 unsupported, 0 not applicable, 0 errors, 3 known, 0 unresolved", result[2])
        self.assertIn("declarations: 3 matched, 0 stale, 0 missing evidence, 0 out of scope", result[2])
        self.assertNotIn("declaration: ", result[2])

    def test_empty_document_writes_version_2_with_the_same_result(self) -> None:
        result, _ = self.declared()
        document = self.assertExit(result, 3, "unresolved-mismatch", schema=GROUPED_REPORT_SCHEMA)
        self.assertEqual(document["known_defects"]["declarations"], [])
        self.assertEqual(document["implementations"][0]["declarations"], [])
        self.assertIn("declarations: 0 matched, 0 stale, 0 missing evidence, 0 out of scope", result[2])

    def test_changed_observation_is_an_unresolved_mismatch(self) -> None:
        pairs = transcript_responses()
        pairs[1]["response"]["observation"]["elements"][0]["value"] = "fe"
        declared = declaration("example.case.000002/decode", {"outcome": "reject"}, finding="EX-2", required=False)
        result, _ = self.declared(declared, responses=self.responses_file(pairs))
        document = self.assertExit(result, 3, "unresolved-mismatch", schema=GROUPED_REPORT_SCHEMA)
        (implementation,) = document["implementations"]
        self.assertEqual(implementation["declarations"], [{"index": 0, "outcome": "stale", "cause": "observation-changed"}])
        check = implementation["checks"][1]
        self.assertEqual((check["verdict"], check["disposition"], check["declaration"]), ("fail", "unresolved", 0))
        self.assertIn(
            "declaration: 0: EX-2: example.case.000002/decode: stale (observation-changed), not required", result[2]
        )

    def test_fixed_defect_makes_a_required_declaration_stale(self) -> None:
        pairs = self.responses_file(transcript_responses())
        result, _ = self.declared(declaration("example.case.000001/decode"), responses=pairs)
        document = self.assertExit(result, 1, "stale-declaration", schema=GROUPED_REPORT_SCHEMA)
        (implementation,) = document["implementations"]
        self.assertEqual([check["verdict"] for check in implementation["checks"]], ["pass"] * 3)
        self.assertEqual(implementation["declarations"], [{"index": 0, "outcome": "stale", "cause": "passed"}])
        self.assertIn("declaration: 0: EX-1: example.case.000001/decode: stale (passed), required", result[2])

    def test_required_declaration_without_evidence_fails(self) -> None:
        handshake = copy.deepcopy(STUB_HANDSHAKE)
        handshake["standards"][0]["configurations"] = False
        path = self.directory / "handshake.json"
        path.write_text(json.dumps(handshake), encoding="utf-8")
        result, _ = self.declared(declaration("example.case.000001/decode"), handshake=str(path))
        document = self.assertExit(
            result, 1, "no-judged-checks", "missing-evidence", schema=GROUPED_REPORT_SCHEMA
        )
        self.assertEqual(
            document["implementations"][0]["declarations"], [{"index": 0, "outcome": "missing-evidence", "cause": None}]
        )
        self.assertIn("missing-evidence, required", result[2])

    def test_execution_errors_are_never_tolerated(self) -> None:
        result, _ = self.declared(*(declaration(check_id, required=False) for check_id in DIGESTS), mode="crash")
        document = self.assertExit(
            result, 1, "session-failed", "execution-error", "no-judged-checks", schema=GROUPED_REPORT_SCHEMA
        )
        checks = document["implementations"][0]["checks"]
        self.assertEqual([check["verdict"] for check in checks], ["error"] * 3)
        self.assertEqual([check["disposition"] for check in checks], [None] * 3)

    def test_declarations_outside_the_selection_are_not_stale(self) -> None:
        other = {"name": "other-implementation", "version": "0"}
        result, _ = self.declared(
            declaration("example.case.000001/decode"),
            declaration("example.case.000002/decode", implementation=other),
            options=("--case", "example.case.000002"),
        )
        document = self.assertExit(result, 3, "unresolved-mismatch", schema=GROUPED_REPORT_SCHEMA)
        (implementation,) = document["implementations"]
        self.assertEqual({item["outcome"] for item in implementation["declarations"]}, {"out-of-scope"})
        self.assertEqual([check["declaration"] for check in implementation["checks"]], [None])
        self.assertIn("declarations: 0 matched, 0 stale, 0 missing evidence, 2 out of scope", result[2])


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

    def test_invalid_known_defects_are_refused_before_execution(self) -> None:
        valid = {"schema": KNOWN_DEFECTS_1, "declarations": [declaration("example.case.000001/decode")]}
        conflict = copy.deepcopy(valid)
        conflict["declarations"].append(declaration("example.case.000001/decode", {"outcome": "reject"}))
        documents = {
            "syntax": (b'{"schema": ', "json.syntax"),
            "duplicate member": (b'{"schema": 1, "schema": 2}', "json.duplicate-member"),
            "unsupported version": (
                json.dumps(dict(valid, schema="urn:opentlv:probe:schema:known-defects:1")).encode(),
                "known-defects.unsupported",
            ),
            "invalid": (json.dumps(dict(valid, note="x")).encode(), "known-defects.invalid"),
            "conflict": (json.dumps(conflict).encode(), "known-defects.conflict"),
        }
        record = self.directory / "stdin.log"
        for name, (data, code) in documents.items():
            with self.subTest(name):
                path = self.directory / "known-defects.json"
                path.write_bytes(data)
                self.assertMisuse(
                    self.example("--known-defects", str(path), record=str(record)),
                    f"the known-defect document {path} is invalid: {code}:",
                )
                self.assertFalse(record.exists())
        for path, message in (
            (self.directory / "missing.json", "cannot read the known-defect document"),
            (self.directory, "is a directory"),
        ):
            with self.subTest(str(path)):
                self.assertMisuse(self.example("--known-defects", str(path), record=str(record)), message)
                self.assertFalse(record.exists())

    def test_adapter_is_required(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["run", "--corpus", str(SNAPSHOT), "--report", str(self.report)], out, err)
        self.assertEqual(code, 2)
        self.assertFalse(self.report.exists())


if __name__ == "__main__":
    unittest.main()

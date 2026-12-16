# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The report schema, the report document, and the CI result.

The sessions here are built directly from execution results, without an
adapter process, so that each condition of the CI result can be combined
with the others. `test_cli` runs the same paths with the stub adapter.
"""

from __future__ import annotations

import copy
import json
import unittest
from importlib.resources import files
from typing import Any

from helpers import REGISTRY, SNAPSHOT, SnapshotCopy, demo_assertion
from jsonschema import Draft202012Validator

from opentlv_probe import (
    PROTOCOL_VERSIONS,
    REPORT_SCHEMA,
    AdapterCommand,
    Applicability,
    Check,
    CheckExecution,
    CiReason,
    CiResult,
    Collection,
    ExecutionControls,
    ExecutionStatus,
    Response,
    ResponseStatus,
    SelectionPolicy,
    SessionResult,
    SessionStatus,
    Snapshot,
    StreamCapture,
    SupportDecision,
    build_report,
    load_snapshot,
    report_error,
    select,
)
from opentlv_probe.adapter import parse_handshake

SCHEMA_FILE = files("opentlv_probe") / "report" / "schemas" / "report-1.schema.json"
DEMO = "urn:opentlv:corpus:standard:demo:1"
ACCEPT = {"outcome": "accept", "elements": []}
OTHER = {"outcome": "accept", "elements": [{"tag": "01", "value": ""}]}
HANDSHAKE = {
    "type": "handshake",
    "version": 1,
    "adapter": {"name": "report-test-adapter", "version": "1", "revision": "abc"},
    "implementation": {"name": "report-test-implementation", "version": "2"},
    "standards": [
        {
            "ref": DEMO,
            "rules": ["flat"],
            "requests": [{"operation": "decode", "strictness": "strict", "view": "sequence"}],
            "configurations": True,
            "capabilities": [],
        }
    ],
    "limits": {"complete": False, "known": [{"id": "value-length", "description": "Short values only"}]},
}
APPLICABLE = SupportDecision(Applicability.APPLICABLE)


def completed(check: Check, number: int, observation: dict[str, Any], **diagnostics: str) -> CheckExecution:
    record = {"type": "response", "id": str(number), "status": "completed", "observation": observation, **diagnostics}
    response = Response(ResponseStatus.COMPLETED, observation=observation, record=record, **diagnostics)
    return CheckExecution(check, ExecutionStatus.COMPLETED, APPLICABLE, str(number), response, diagnostics.get("detail", ""))


def unsupported(check: Check, number: int, **members: str) -> CheckExecution:
    record = {"type": "response", "id": str(number), "status": "unsupported", **members}
    response = Response(ResponseStatus.UNSUPPORTED, record=record, **members)
    return CheckExecution(check, ExecutionStatus.UNSUPPORTED, APPLICABLE, str(number), response)


def session(
    executions: list[CheckExecution],
    status: SessionStatus = SessionStatus.COMPLETED,
    detail: str = "",
    handshake: bool = True,
) -> SessionResult:
    return SessionResult(
        command=AdapterCommand("adapter", ("--flag",)),
        controls=ExecutionControls(response_timeout=0.25),
        containment="process-group",
        offered_versions=PROTOCOL_VERSIONS,
        status=status,
        detail=detail,
        handshake=parse_handshake(copy.deepcopy(HANDSHAKE)) if handshake else None,
        executions=tuple(executions),
        exit_status=0 if status is SessionStatus.COMPLETED else None,
        terminated=status is not SessionStatus.COMPLETED,
        stderr=StreamCapture(b"log \xff line\n", 9, False),
    )


class ReportTestCase(unittest.TestCase):
    snapshot: Snapshot
    checks: tuple[Check, ...]

    @classmethod
    def setUpClass(cls) -> None:
        copy_ = SnapshotCopy(cls)
        copy_.add_demo_domain()
        for serial in (1, 2, 3):
            copy_.write_demo_case(serial, [demo_assertion("decode", result=ACCEPT)])
        cls.snapshot = load_snapshot(copy_.root)
        cls.selection = select(cls.snapshot)
        cls.checks = cls.selection.checks
        assert len(cls.checks) == 3 and not cls.snapshot.defects

    def build(self, *sessions: SessionResult, snapshot: Snapshot | None = None, **options: Any) -> Any:
        snapshot = snapshot or self.snapshot
        selection = self.selection if snapshot is self.snapshot else (select(snapshot) if snapshot.usable else None)
        report = build_report(snapshot, SelectionPolicy(), selection, sessions, **options)
        self.assertIsNone(report_error(report.document), report.to_json())
        self.assertEqual(report.document["ci"]["result"], report.result.value)
        self.assertEqual(report.document["ci"]["exit_code"], report.exit_code)
        self.assertEqual(report.document["ci"]["reasons"], [reason.value for reason in report.reasons])
        return report

    def passing(self) -> list[CheckExecution]:
        return [completed(check, number, ACCEPT) for number, check in enumerate(self.checks, start=1)]


class CiResultTest(ReportTestCase):
    def test_success(self) -> None:
        report = self.build(session(self.passing()))
        self.assertEqual((report.result, report.exit_code, report.reasons), (CiResult.SUCCESS, 0, ()))

    def test_unresolved_mismatch(self) -> None:
        executions = self.passing()
        executions[1] = completed(self.checks[1], 2, OTHER)
        report = self.build(session(executions))
        self.assertEqual((report.result, report.exit_code), (CiResult.MISMATCH, 3))
        self.assertEqual(report.reasons, (CiReason.UNRESOLVED_MISMATCH,))

    def test_execution_failure_takes_precedence_over_a_mismatch(self) -> None:
        executions = [
            completed(self.checks[0], 1, OTHER),
            CheckExecution(self.checks[1], ExecutionStatus.CRASHED, APPLICABLE, "2", detail="exited with status 70"),
            CheckExecution(self.checks[2], ExecutionStatus.NOT_RUN, detail="terminated"),
        ]
        report = self.build(session(executions, SessionStatus.TERMINATED, "request 2 ended in crashed"))
        self.assertEqual((report.result, report.exit_code), (CiResult.FAILURE, 1))
        self.assertEqual(
            report.reasons,
            (CiReason.SESSION_FAILED, CiReason.EXECUTION_ERROR, CiReason.UNRESOLVED_MISMATCH),
        )

    def test_failed_exit_after_complete_responses_fails(self) -> None:
        report = self.build(session(self.passing(), SessionStatus.EXIT_FAILED, "exited with status 5"))
        self.assertEqual(report.reasons, (CiReason.SESSION_FAILED,))
        self.assertEqual(report.exit_code, 1)

    def test_bad_request_is_an_execution_error(self) -> None:
        executions = self.passing()
        executions[0] = CheckExecution(self.checks[0], ExecutionStatus.BAD_REQUEST, APPLICABLE, "1")
        self.assertEqual(self.build(session(executions)).reasons, (CiReason.EXECUTION_ERROR,))

    def test_zero_judged_checks(self) -> None:
        not_applicable = SupportDecision(Applicability.NOT_APPLICABLE, "capabilities not declared: x")
        unsupported_ = SupportDecision(Applicability.UNSUPPORTED, "request is not supported")
        variants = {
            "all unsupported": [
                CheckExecution(check, ExecutionStatus.UNSUPPORTED, unsupported_, detail=unsupported_.detail)
                for check in self.checks
            ],
            "all not applicable": [
                CheckExecution(check, ExecutionStatus.NOT_APPLICABLE, not_applicable) for check in self.checks
            ],
            "all limits": [
                unsupported(check, number, cause="limit", limit="value-length")
                for number, check in enumerate(self.checks, start=1)
            ],
        }
        for name, executions in variants.items():
            with self.subTest(name):
                report = self.build(session(executions))
                self.assertEqual(report.reasons, (CiReason.NO_JUDGED_CHECKS,))
                self.assertEqual(report.exit_code, 1)

    def test_empty_selection_judges_nothing(self) -> None:
        snapshot = load_snapshot(SnapshotCopy(self).root)
        selection = select(snapshot)
        self.assertEqual(selection.checks, ())
        empty = session([])
        report = build_report(snapshot, SelectionPolicy(), selection, [empty])
        self.assertIsNone(report_error(report.document))
        self.assertEqual(report.reasons, (CiReason.NO_JUDGED_CHECKS,))
        self.assertEqual(report.document["implementations"][0]["counts"]["selected"], 0)

    def test_limits_and_conflicts_are_preserved(self) -> None:
        executions = [
            unsupported(self.checks[0], 1, cause="limit", limit="value-length", native_code="E2BIG"),
            unsupported(self.checks[1], 2, cause="limit", detail="too deep"),
            completed(self.checks[2], 3, ACCEPT),
        ]
        report = self.build(session(executions))
        self.assertEqual(report.result, CiResult.SUCCESS)
        checks = report.document["implementations"][0]["checks"]
        self.assertEqual([check["verdict"] for check in checks], ["unsupported", "unsupported", "pass"])
        self.assertEqual([check["undeclared_limit"] for check in checks], [False, True, False])
        self.assertEqual(checks[0]["response"]["native_code"], "E2BIG")
        counts = report.document["implementations"][0]["counts"]
        self.assertEqual((counts["unsupported"], counts["undeclared_limit"], counts["judged"]), (2, 1, 1))

        executions[1] = unsupported(self.checks[1], 2, cause="configuration")
        report = self.build(session(executions))
        self.assertEqual(report.reasons, (CiReason.SUPPORT_CONFLICT,))
        self.assertTrue(report.document["implementations"][0]["checks"][1]["support_conflict"])
        self.assertEqual(report.document["implementations"][0]["counts"]["support_conflict"], 1)

    def test_corpus_defect_fails_even_when_every_check_passes(self) -> None:
        defective = SnapshotCopy(self)
        defective.add_demo_domain()
        for serial in (1, 2, 3):
            defective.write_demo_case(serial, [demo_assertion("decode", result=ACCEPT)])
        defective.write("demo/cases/demo.flat.000004.json", {"schema": "urn:opentlv:corpus:schema:case:1"})
        snapshot = load_snapshot(defective.root)
        self.assertTrue(snapshot.usable and snapshot.defects)
        selection = select(snapshot)
        executions = [completed(check, number, ACCEPT) for number, check in enumerate(selection.checks, start=1)]
        report = build_report(snapshot, SelectionPolicy(), selection, [session(executions)])
        self.assertIsNone(report_error(report.document))
        self.assertEqual(report.reasons, (CiReason.CORPUS_DEFECT,))
        self.assertEqual(report.document["selection"]["excluded"][0]["reason"], "corpus-defect")

    def test_unusable_collection_writes_a_failure_report(self) -> None:
        broken = SnapshotCopy(self)
        broken.write_bytes(REGISTRY, b"{")
        snapshot = load_snapshot(broken.root)
        self.assertFalse(snapshot.usable)
        report = build_report(snapshot, SelectionPolicy.of(["demo.flat.000001"]), None)
        self.assertIsNone(report_error(report.document), report.to_json())
        self.assertEqual(
            report.reasons, (CiReason.CORPUS_UNUSABLE, CiReason.CORPUS_DEFECT, CiReason.NO_JUDGED_CHECKS)
        )
        self.assertEqual(report.document["implementations"], [])
        self.assertEqual(report.document["selection"]["cases"], ["demo.flat.000001"])

    def test_session_without_handshake(self) -> None:
        executions = [CheckExecution(check, ExecutionStatus.NOT_RUN, detail="no handshake") for check in self.checks]
        report = self.build(session(executions, SessionStatus.HANDSHAKE_FAILED, "no handshake", handshake=False))
        implementation = report.document["implementations"][0]
        self.assertIsNone(implementation["adapter"])
        self.assertIsNone(implementation["handshake"])
        self.assertIsNone(implementation["session"]["protocol"]["selected"])
        self.assertEqual(implementation["counts"]["attempted"], 0)
        self.assertEqual(
            report.reasons, (CiReason.SESSION_FAILED, CiReason.EXECUTION_ERROR, CiReason.NO_JUDGED_CHECKS)
        )

    def test_sessions_must_run_the_selection(self) -> None:
        with self.assertRaises(ValueError):
            build_report(self.snapshot, SelectionPolicy(), self.selection, [session(self.passing()[:2])])
        with self.assertRaises(ValueError):
            build_report(self.snapshot, SelectionPolicy(), None)


class DocumentTest(ReportTestCase):
    def test_records_the_evidence_of_each_check(self) -> None:
        executions = self.passing()
        executions[0] = completed(self.checks[0], 1, OTHER, native_code="E_OK", detail="decoded")
        report = self.build(session(executions), corpus_path="corpus", command=["opentlv-probe", "run"])
        document = report.document
        self.assertEqual(document["schema"], REPORT_SCHEMA)
        self.assertEqual(document["probe"]["name"], "opentlv-probe")
        self.assertEqual(document["reproduction"]["command"], ["opentlv-probe", "run"])
        self.assertIn("jsonschema", document["reproduction"]["dependencies"])
        corpus = document["corpus"]
        self.assertEqual((corpus["path"], corpus["root"]), ("corpus", str(self.snapshot.root)))
        self.assertEqual((corpus["collection"], corpus["conformance_evidence"]), ("conformance", True))
        self.assertEqual([item["path"] for item in corpus["files"]], ["registry.json", "lifecycle.json"])
        self.assertTrue(all(len(item["sha256"]) == 64 for item in corpus["files"]))

        (implementation,) = document["implementations"]
        self.assertEqual(implementation["adapter"], {"name": "report-test-adapter", "version": "1", "revision": "abc"})
        self.assertEqual(implementation["implementation"], {"name": "report-test-implementation", "version": "2"})
        self.assertEqual(implementation["handshake"], HANDSHAKE)
        self.assertEqual(
            implementation["command"],
            {"program": "adapter", "arguments": ["--flag"], "environment": "inherited", "working_directory": None},
        )
        session_ = implementation["session"]
        self.assertEqual(session_["protocol"], {"offered": [1], "selected": 1})
        self.assertEqual(session_["controls"]["response_timeout_ms"], 250)
        self.assertEqual(session_["controls"]["handshake_timeout_ms"], 30000)
        self.assertEqual(session_["stderr"], {"text": "log � line\n", "size": 9, "truncated": False})
        self.assertEqual(
            implementation["counts"],
            {
                "selected": 3,
                "attempted": 3,
                "judged": 3,
                "pass": 2,
                "fail": 1,
                "unsupported": 0,
                "not_applicable": 0,
                "error": 0,
                "undeclared_limit": 0,
                "support_conflict": 0,
            },
        )
        check = implementation["checks"][0]
        self.assertEqual(check["check_id"], self.checks[0].check_id)
        self.assertEqual(check["digest"], self.checks[0].digest)
        self.assertEqual(check["state"], "active")
        self.assertEqual(check["expect"], {"result": ACCEPT})
        self.assertEqual(check["request_id"], "1")
        self.assertEqual(check["execution"], {"status": "completed", "detail": "decoded"})
        self.assertEqual(check["response"]["observation"], OTHER)
        self.assertEqual(check["response"]["native_code"], "E_OK")
        self.assertEqual(
            (check["verdict"], check["reason_match"], check["disposition"]), ("fail", None, "unresolved")
        )
        self.assertEqual(
            check["differences"],
            [{"expected": 0, "changes": [{"pointer": "/elements/0", "observed": {"tag": "01", "value": ""}}], "truncated": False}],
        )

    def test_example_collection_is_never_conformance_evidence(self) -> None:
        snapshot = load_snapshot(SNAPSHOT, Collection.EXAMPLE)
        selection = select(snapshot)
        executions = [CheckExecution(check, ExecutionStatus.NOT_RUN) for check in selection.checks]
        report = build_report(snapshot, SelectionPolicy(), selection, [session(executions)])
        self.assertIsNone(report_error(report.document))
        self.assertFalse(report.document["corpus"]["conformance_evidence"])
        self.assertEqual(report.document["corpus"]["files"][1]["path"], "examples/lifecycle.json")
        self.assertEqual(report.document["selection"]["excluded"][0]["reason"], "deprecated")

    def test_report_text_is_reproducible(self) -> None:
        first = build_report(self.snapshot, SelectionPolicy(), self.selection, [session(self.passing())])
        second = build_report(self.snapshot, SelectionPolicy(), self.selection, [session(self.passing())])
        self.assertEqual(first.to_json(), second.to_json())
        self.assertTrue(first.to_json().endswith("}\n"))
        self.assertEqual(json.loads(first.to_json()), first.document)

    def test_schema_rejects_inconsistent_reports(self) -> None:
        executions = self.passing()
        executions[0] = completed(self.checks[0], 1, OTHER)
        document = self.build(session(executions)).document
        mutations = {
            "unknown member": lambda d: d.update(extra=1),
            "mismatch exit code": lambda d: d["ci"].update(exit_code=1),
            "success with reasons": lambda d: d["ci"].update(result="success", exit_code=0),
            "failure without reasons": lambda d: d["ci"].update(result="failure", exit_code=1, reasons=[]),
            "finding without disposition": lambda d: d["implementations"][0]["checks"][0].update(disposition=None),
            "pass with a disposition": lambda d: d["implementations"][0]["checks"][1].update(disposition="unresolved"),
            "judged without a completed execution": lambda d: d["implementations"][0]["checks"][1].update(
                execution={"status": "crashed", "detail": ""}
            ),
            "error with a reason match": lambda d: d["implementations"][0]["checks"][1].update(
                execution={"status": "timeout", "detail": ""}, verdict="error", reason_match="exact"
            ),
            "examples as evidence": lambda d: d["corpus"].update(collection="example"),
            "invalid case": lambda d: d["implementations"][0]["checks"][1].update(state="invalid"),
            "undefined verdict": lambda d: d["implementations"][0]["checks"][1].update(verdict="not-comparable"),
        }
        for name, mutate in mutations.items():
            with self.subTest(name):
                changed = copy.deepcopy(document)
                mutate(changed)
                self.assertIsNotNone(report_error(changed))


class SchemaTest(unittest.TestCase):
    def test_schema_is_published_with_its_identity(self) -> None:
        schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["$id"], REPORT_SCHEMA)
        self.assertEqual(schema["properties"]["schema"], {"const": REPORT_SCHEMA})

    def test_schema_is_self_contained_and_closed(self) -> None:
        schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
        pending: list[Any] = [schema]
        while pending:
            item = pending.pop()
            if isinstance(item, dict):
                reference = item.get("$ref")
                if reference is not None:
                    self.assertTrue(reference.startswith("#/$defs/"), reference)
                if "properties" in item and item.get("type") == "object":
                    self.assertIs(item.get("additionalProperties"), False, sorted(item["properties"]))
                pending.extend(item.values())
            elif isinstance(item, list):
                pending.extend(item)

    def test_statuses_and_verdicts_match_the_engine(self) -> None:
        schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
        check = schema["$defs"]["check"]["properties"]
        self.assertEqual(check["execution"]["properties"]["status"]["enum"], [status.value for status in ExecutionStatus])
        self.assertEqual(
            schema["$defs"]["session"]["properties"]["status"]["enum"], [status.value for status in SessionStatus]
        )
        # Report version 1 records no known-defect declarations, so it has
        # every reason of the CI policy except those of declarations.
        declarations = {CiReason.STALE_DECLARATION, CiReason.MISSING_EVIDENCE}
        self.assertEqual(
            schema["properties"]["ci"]["properties"]["reasons"]["items"]["enum"],
            [reason.value for reason in CiReason if reason not in declarations],
        )


if __name__ == "__main__":
    unittest.main()

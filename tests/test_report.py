# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The report schemas, the report document, and the CI result.

The sessions here are built directly from execution results, without an
adapter process, so that each condition of the CI result can be combined
with the others. `test_run` runs the same paths with the stub adapter.
Report version 2 is compared with version 1 of the same sessions, so that
the tests show that declarations never change the evidence. Every report
that `build` returns is also built as version 3 and compared with it.
"""

from __future__ import annotations

import copy
import hashlib
import json
import unittest
from importlib.resources import files
from typing import Any

from helpers import REGISTRY, SNAPSHOT, SnapshotCopy, demo_assertion
from jsonschema import Draft202012Validator

from opentlv_probe import (
    GROUPED_REPORT_SCHEMA,
    KNOWN_DEFECTS_REPORT_SCHEMA,
    PROTOCOL_VERSIONS,
    REPORT_SCHEMA,
    REPORT_SCHEMAS,
    AdapterCommand,
    Applicability,
    Check,
    CheckExecution,
    CiReason,
    CiResult,
    Collection,
    DeclarationOutcome,
    Disposition,
    ExecutionControls,
    ExecutionStatus,
    Response,
    ResponseStatus,
    SelectionPolicy,
    SessionResult,
    SessionStatus,
    Snapshot,
    StaleCause,
    StreamCapture,
    SupportDecision,
    build_report,
    isolation,
    load_known_defects,
    load_snapshot,
    report_error,
    select,
)
from opentlv_probe.adapter import parse_handshake
from opentlv_probe.reporting import SESSIONS_REPORT_SCHEMA
from opentlv_probe.resources import LimitState, ResourceLimit
from opentlv_probe.session import Cleanup

SCHEMAS = files("opentlv_probe") / "report" / "schemas"
SCHEMA_FILE = SCHEMAS / "report-1.schema.json"
SCHEMA_FILE_2 = SCHEMAS / "report-2.schema.json"
SCHEMA_FILE_3 = SCHEMAS / "report-3.schema.json"
SCHEMA_FILE_4 = SCHEMAS / "report-4.schema.json"
DECLARATIONS_SCHEMA = files("opentlv_probe") / "declarations" / "schemas" / "known-defects-1.schema.json"
KNOWN_DEFECTS_1 = "urn:opentlv:probe:schema:known-defects:1"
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
IMPLEMENTATION = {"name": "report-test-implementation", "version": "2"}
REVIEW = {"status": "reviewed", "reviewers": ["report-reviewer"], "date": "2026-12-16"}

# The members that report version 2 adds to version 1.
ADDED = {
    "document": ("known_defects",),
    "implementation": ("declarations",),
    "counts": ("known", "unresolved"),
    "check": ("declaration",),
}
# The members that report version 3 adds to version 2.
ADDED_3 = {"document": (), "implementation": ("groups", "not_judged"), "counts": (), "check": ("standard",)}

# Only sessions with resource controls can end in `resource-limit`, and
# these report versions have no place for the evidence of such a limit.
RECORDED_STATUSES = [status.value for status in ExecutionStatus if status is not ExecutionStatus.RESOURCE_LIMIT]


def declaration(
    check: Check,
    observation: dict[str, Any],
    *,
    finding: str = "EX-1",
    implementation: dict[str, str] | None = None,
    review: dict[str, Any] | None = None,
    required: bool = True,
) -> dict[str, Any]:
    return {
        "finding": finding,
        "implementation": implementation or IMPLEMENTATION,
        "check_id": check.check_id,
        "digest": check.digest,
        "observation": observation,
        "review": review or REVIEW,
        "required": required,
    }


def document_bytes(*declarations: dict[str, Any]) -> bytes:
    return json.dumps({"schema": KNOWN_DEFECTS_1, "declarations": list(declarations)}).encode("utf-8")


def without(document: dict[str, Any], schema: str, added: dict[str, tuple[str, ...]]) -> dict[str, Any]:
    """Return a report with another schema identity and without the members that a version adds."""
    result = copy.deepcopy(document)
    result["schema"] = schema
    for name in added["document"]:
        del result[name]
    for implementation in result["implementations"]:
        for name in added["implementation"]:
            del implementation[name]
        for name in added["counts"]:
            del implementation["counts"][name]
        for check in implementation["checks"]:
            for name in added["check"]:
                del check[name]
    return result


def version_1(document: dict[str, Any]) -> dict[str, Any]:
    """Return a report version 2 without the members that version 2 adds."""
    return without(document, REPORT_SCHEMA, ADDED)


def version_2(document: dict[str, Any]) -> dict[str, Any]:
    """Return a report version 3 without the members that version 3 adds."""
    return without(document, KNOWN_DEFECTS_REPORT_SCHEMA, ADDED_3)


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
        self.assert_version_3(report, build_report(
            snapshot, SelectionPolicy(), selection, sessions, report_version=3, **options
        ))
        return report

    def assert_version_3(self, report: Any, third: Any) -> None:
        """Version 3 has the same evidence and result, with or without declarations."""
        self.assertIsNone(report_error(third.document), third.to_json())
        self.assertEqual(third.document["schema"], GROUPED_REPORT_SCHEMA)
        self.assertEqual((third.result, third.reasons, third.groups), (report.result, report.reasons, report.groups))
        second = version_2(third.document)
        if report.document["schema"] == REPORT_SCHEMA:
            self.assertIsNone(second["known_defects"])
            for implementation in second["implementations"]:
                self.assertEqual(implementation["declarations"], [])
                self.assertEqual({check["declaration"] for check in implementation["checks"]} - {None}, set())
            second = version_1(second)
        self.assertEqual(second, report.document)
        self.assertEqual([item["groups"] for item in third.document["implementations"]], list(third.groups))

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

    def test_version_1_never_records_declarations(self) -> None:
        executions = self.passing()
        executions[0] = completed(self.checks[0], 1, OTHER)
        document = self.build(session(executions)).document
        self.assertNotIn("known_defects", document)
        mutations = {
            "known disposition": lambda d: d["implementations"][0]["checks"][0].update(disposition="known"),
            "declaration reason": lambda d: d["ci"].update(
                result="failure", exit_code=1, reasons=["stale-declaration", "unresolved-mismatch"]
            ),
            "declaration of a check": lambda d: d["implementations"][0]["checks"][0].update(declaration=None),
            "declarations": lambda d: d.update(
                known_defects={"path": None, "schema": KNOWN_DEFECTS_1, "sha256": "0" * 64, "declarations": []}
            ),
        }
        for name, mutate in mutations.items():
            with self.subTest(name):
                changed = copy.deepcopy(document)
                mutate(changed)
                self.assertIsNotNone(report_error(changed))

    def test_unsupported_schema_identity(self) -> None:
        document = self.build(session(self.passing())).document
        for identity in ("urn:opentlv:probe:schema:report:5", None, 1):
            with self.subTest(identity=identity):
                changed = dict(document, schema=identity)
                self.assertIn("unsupported report schema identity", report_error(changed) or "")
        self.assertIsNotNone(report_error([]))


class KnownDefectsReportTest(ReportTestCase):
    """Report version 2: the declarations, their outcomes, and unchanged evidence."""

    def build_2(self, data: bytes, *sessions: SessionResult, **options: Any) -> Any:
        known_defects = load_known_defects(data)
        report = self.build(*sessions, known_defects=known_defects, **options)
        self.assertEqual(report.document["schema"], KNOWN_DEFECTS_REPORT_SCHEMA)
        return report

    def assertSameEvidence(self, first: dict[str, Any], second: dict[str, Any]) -> None:
        """Assert that two reports record the same evidence of every check."""
        evidence = ("disposition", *ADDED["check"])
        for old, new in zip(first["implementations"], second["implementations"], strict=True):
            for old_check, new_check in zip(old["checks"], new["checks"], strict=True):
                self.assertEqual(
                    {name: value for name, value in old_check.items() if name not in evidence},
                    {name: value for name, value in new_check.items() if name not in evidence},
                )

    def test_without_declarations_the_report_has_version_1(self) -> None:
        report = self.build(session(self.passing()))
        self.assertEqual(report.document["schema"], REPORT_SCHEMA)
        self.assertNotIn("known_defects", report.document)

    def test_an_empty_document_changes_only_the_version(self) -> None:
        executions = self.passing()
        executions[1] = completed(self.checks[1], 2, OTHER)
        first = self.build(session(executions))
        second = self.build_2(document_bytes(), session(executions), known_defects_path="none.json")
        self.assertEqual((second.result, second.reasons), (first.result, first.reasons))
        self.assertEqual(
            second.document["known_defects"],
            {
                "path": "none.json",
                "schema": KNOWN_DEFECTS_1,
                "sha256": hashlib.sha256(document_bytes()).hexdigest(),
                "declarations": [],
            },
        )
        (implementation,) = second.document["implementations"]
        self.assertEqual(implementation["declarations"], [])
        self.assertEqual((implementation["counts"]["known"], implementation["counts"]["unresolved"]), (0, 1))
        self.assertEqual([check["declaration"] for check in implementation["checks"]], [None] * 3)
        self.assertEqual(version_1(second.document), first.document)

    def test_known_finding_keeps_its_evidence(self) -> None:
        executions = self.passing()
        executions[1] = completed(self.checks[1], 2, OTHER, native_code="E_X")
        declared = declaration(self.checks[1], OTHER)
        first = self.build(session(executions))
        second = self.build_2(document_bytes(declared), session(executions))
        self.assertEqual((first.result, first.exit_code), (CiResult.MISMATCH, 3))
        self.assertEqual((second.result, second.exit_code, second.reasons), (CiResult.SUCCESS, 0, ()))
        self.assertSameEvidence(first.document, second.document)

        self.assertEqual(second.document["known_defects"]["path"], None)
        self.assertEqual(second.document["known_defects"]["declarations"], [declared])
        (implementation,) = second.document["implementations"]
        self.assertEqual(implementation["declarations"], [{"index": 0, "outcome": "matched", "cause": None}])
        check = implementation["checks"][1]
        self.assertEqual((check["verdict"], check["disposition"], check["declaration"]), ("fail", "known", 0))
        self.assertEqual(check["response"]["observation"], OTHER)
        self.assertEqual(check["response"]["native_code"], "E_X")
        self.assertEqual(check["differences"], first.document["implementations"][0]["checks"][1]["differences"])
        counts = implementation["counts"]
        self.assertEqual(
            [counts[name] for name in ("judged", "pass", "fail", "known", "unresolved")], [3, 2, 1, 1, 0]
        )
        # Apart from the disposition, the report is version 1 with the
        # members that version 2 adds.
        expected = copy.deepcopy(first.document)
        expected["implementations"][0]["checks"][1]["disposition"] = "known"
        expected["ci"] = {"result": "success", "exit_code": 0, "reasons": []}
        self.assertEqual(version_1(second.document), expected)

    def test_each_outcome_is_recorded(self) -> None:
        executions = [
            completed(self.checks[0], 1, OTHER),
            completed(self.checks[1], 2, ACCEPT),
            completed(self.checks[2], 3, OTHER),
        ]
        declared = [
            declaration(self.checks[0], OTHER, finding="EX-A"),
            declaration(self.checks[1], OTHER, finding="EX-B"),
            declaration(self.checks[2], OTHER, finding="EX-C", review={"status": "proposed"}, required=False),
            declaration(self.checks[0], OTHER, finding="EX-D", implementation={"name": "other", "version": "2"}),
        ]
        report = self.build_2(document_bytes(*declared), session(executions))
        self.assertEqual((report.result, report.exit_code), (CiResult.FAILURE, 1))
        self.assertEqual(report.reasons, (CiReason.STALE_DECLARATION, CiReason.UNRESOLVED_MISMATCH))
        self.assertEqual(report.document["known_defects"]["declarations"], declared)
        (implementation,) = report.document["implementations"]
        self.assertEqual(
            implementation["declarations"],
            [
                {"index": 0, "outcome": "matched", "cause": None},
                {"index": 1, "outcome": "stale", "cause": "passed"},
                {"index": 2, "outcome": "matched", "cause": None},
                {"index": 3, "outcome": "out-of-scope", "cause": None},
            ],
        )
        checks = implementation["checks"]
        self.assertEqual(
            [(check["verdict"], check["disposition"], check["declaration"]) for check in checks],
            [("fail", "known", 0), ("pass", None, 1), ("fail", "unresolved", 2)],
        )
        self.assertEqual((implementation["counts"]["known"], implementation["counts"]["unresolved"]), (1, 1))

    def test_changed_observation_and_missing_evidence(self) -> None:
        executions = [
            completed(self.checks[0], 1, ACCEPT),
            unsupported(self.checks[1], 2, cause="limit", limit="value-length"),
            completed(self.checks[2], 3, {"outcome": "reject"}),
        ]
        declared = [declaration(self.checks[1], OTHER), declaration(self.checks[2], OTHER, required=False)]
        first = self.build(session(executions))
        report = self.build_2(document_bytes(*declared), session(executions))
        self.assertEqual(report.reasons, (CiReason.MISSING_EVIDENCE, CiReason.UNRESOLVED_MISMATCH))
        self.assertEqual(report.exit_code, 1)
        self.assertSameEvidence(first.document, report.document)
        (implementation,) = report.document["implementations"]
        self.assertEqual(
            implementation["declarations"],
            [
                {"index": 0, "outcome": "missing-evidence", "cause": None},
                {"index": 1, "outcome": "stale", "cause": "observation-changed"},
            ],
        )
        self.assertEqual(
            [(check["disposition"], check["declaration"]) for check in implementation["checks"]],
            [(None, None), (None, 0), ("unresolved", 1)],
        )

    def test_failed_session_has_no_declaration_in_scope(self) -> None:
        executions = [CheckExecution(check, ExecutionStatus.NOT_RUN, detail="no handshake") for check in self.checks]
        failed = session(executions, SessionStatus.HANDSHAKE_FAILED, "no handshake", handshake=False)
        report = self.build_2(document_bytes(declaration(self.checks[0], OTHER)), failed)
        self.assertEqual(
            report.reasons, (CiReason.SESSION_FAILED, CiReason.EXECUTION_ERROR, CiReason.NO_JUDGED_CHECKS)
        )
        (implementation,) = report.document["implementations"]
        self.assertEqual(implementation["declarations"], [{"index": 0, "outcome": "out-of-scope", "cause": None}])

    def test_unusable_collection_records_the_declarations(self) -> None:
        broken = SnapshotCopy(self)
        broken.write_bytes(REGISTRY, b"{")
        snapshot = load_snapshot(broken.root)
        data = document_bytes(declaration(self.checks[0], OTHER))
        report = build_report(snapshot, SelectionPolicy(), None, known_defects=load_known_defects(data))
        self.assertIsNone(report_error(report.document), report.to_json())
        self.assertEqual(report.document["implementations"], [])
        self.assertEqual(len(report.document["known_defects"]["declarations"]), 1)

    def test_report_text_is_reproducible(self) -> None:
        data = document_bytes(declaration(self.checks[0], OTHER), declaration(self.checks[1], ACCEPT, required=False))
        executions = self.passing()
        executions[0] = completed(self.checks[0], 1, OTHER)
        texts = {self.build_2(data, session(executions)).to_json() for _ in range(2)}
        self.assertEqual(len(texts), 1)

    def test_declaration_references_are_checked(self) -> None:
        # Regression: the schema alone accepted any index, such as 999, and
        # a declaration of another check or implementation.
        executions = [
            completed(self.checks[0], 1, OTHER),
            completed(self.checks[1], 2, ACCEPT),
            completed(self.checks[2], 3, OTHER),
        ]
        declared = [
            declaration(self.checks[0], OTHER, finding="EX-A"),
            declaration(self.checks[1], OTHER, finding="EX-B"),
            declaration(self.checks[2], OTHER, finding="EX-C", review={"status": "proposed"}, required=False),
            declaration(self.checks[0], OTHER, finding="EX-D", implementation={"name": "other", "version": "2"}),
        ]
        document = self.build_2(document_bytes(*declared), session(executions)).document

        def check(position: int, **members: Any) -> Any:
            return lambda d: d["implementations"][0]["checks"][position].update(**members)

        def outcome(position: int, **members: Any) -> Any:
            return lambda d: d["implementations"][0]["declarations"][position].update(**members)

        def swap_outcomes(d: Any) -> None:
            outcomes = d["implementations"][0]["declarations"]
            outcomes[0], outcomes[2] = outcomes[2], outcomes[0]

        def reassign(d: Any) -> None:
            d["known_defects"]["declarations"][0]["check_id"] = self.checks[1].check_id

        mutations = {
            "index beyond the declarations": (check(2, declaration=999), "/implementations/0/checks/2/declaration"),
            "declaration of another check": (check(2, declaration=0), "/implementations/0/checks/2/declaration"),
            "no declaration while one is in scope": (check(1, declaration=None), "/implementations/0/checks/1/declaration"),
            "out-of-scope declaration of a check": (check(0, declaration=3), "/implementations/0/checks/0/declaration"),
            "missing outcome": (
                lambda d: d["implementations"][0]["declarations"].pop(),
                "/implementations/0/declarations",
            ),
            "outcomes out of order": (swap_outcomes, "/implementations/0/declarations/0/index"),
            "outcome index beyond the declarations": (outcome(3, index=999), "/implementations/0/declarations/3/index"),
            "in scope for another implementation": (
                outcome(3, outcome="matched"),
                "/implementations/0/declarations/3",
            ),
            "declaration names another check": (reassign, "/implementations/0/declarations/1"),
            "in scope without a selected check": (
                lambda d: d["known_defects"]["declarations"][1].update(check_id="demo.flat.000009/decode"),
                "/implementations/0/checks/1/declaration",
            ),
            "known with a proposed declaration": (
                check(2, disposition="known"),
                "/implementations/0/checks/2/disposition",
            ),
            "known with a stale declaration": (
                lambda d: (check(0, disposition="known")(d), outcome(0, outcome="stale", cause="observation-changed")(d)),
                "/implementations/0/checks/0/disposition",
            ),
            "unresolved although a reviewed declaration matches": (
                check(0, disposition="unresolved"),
                "/implementations/0/checks/0/disposition",
            ),
            # Regression: a check without a disposition was not compared
            # with its declaration.
            "pass with a matched, reviewed declaration": (
                outcome(1, outcome="matched", cause=None),
                "/implementations/0/checks/1/disposition",
            ),
        }
        for name, (mutate, pointer) in mutations.items():
            with self.subTest(name):
                changed = copy.deepcopy(document)
                mutate(changed)
                error = report_error(changed)
                self.assertIsNotNone(error)
                self.assertTrue(error.startswith(f"{pointer}:"), error)

    def test_schema_rejects_inconsistent_reports(self) -> None:
        executions = self.passing()
        executions[0] = completed(self.checks[0], 1, OTHER)
        executions[2] = completed(self.checks[2], 3, OTHER)
        data = document_bytes(
            declaration(self.checks[0], OTHER),
            declaration(self.checks[1], OTHER, review={"status": "proposed"}, required=False),
        )
        document = self.build_2(data, session(executions)).document
        checks = document["implementations"][0]["checks"]
        self.assertEqual([check["disposition"] for check in checks], ["known", None, "unresolved"])

        def outcome(index: int, **members: Any) -> Any:
            return lambda d: d["implementations"][0]["declarations"][index].update(**members)

        def declared(index: int, **members: Any) -> Any:
            return lambda d: d["known_defects"]["declarations"][index].update(**members)

        mutations = {
            "version 1 identity": lambda d: d.update(schema=REPORT_SCHEMA),
            "without declarations": lambda d: d.pop("known_defects"),
            "known without a declaration": lambda d: d["implementations"][0]["checks"][0].update(declaration=None),
            "known disposition of a pass": lambda d: d["implementations"][0]["checks"][1].update(disposition="known"),
            "unknown disposition": lambda d: d["implementations"][0]["checks"][0].update(disposition="accepted"),
            "negative declaration index": lambda d: d["implementations"][0]["checks"][2].update(declaration=-1),
            "stale without a cause": outcome(0, outcome="stale"),
            "matched with a cause": outcome(0, cause="passed"),
            "unknown outcome": outcome(1, outcome="ignored"),
            "unknown cause": outcome(1, outcome="stale", cause="fixed"),
            "without a count": lambda d: d["implementations"][0]["counts"].pop("known"),
            "unknown document identity": lambda d: d["known_defects"].update(
                schema="urn:opentlv:probe:schema:known-defects:2"
            ),
            "short hash": lambda d: d["known_defects"].update(sha256="abc"),
            "finding as a URL": declared(0, finding="https://example.com/1"),
            "reviewed without reviewers": declared(0, review={"status": "reviewed", "date": "2026-12-16"}),
            "proposed with reviewers": declared(1, review={"status": "proposed", "reviewers": ["x"]}),
            "declaration with an extra member": declared(0, note="x"),
            "unknown CI reason": lambda d: d["ci"].update(result="failure", exit_code=1, reasons=["stale"]),
        }
        for name, mutate in mutations.items():
            with self.subTest(name):
                changed = copy.deepcopy(document)
                mutate(changed)
                self.assertIsNotNone(report_error(changed))


def read_schema(file: Any) -> Any:
    return json.loads(file.read_text(encoding="utf-8"))


class SchemaTest(unittest.TestCase):
    def test_schemas_are_published_with_their_identities(self) -> None:
        self.assertEqual(
            REPORT_SCHEMAS,
            (REPORT_SCHEMA, KNOWN_DEFECTS_REPORT_SCHEMA, GROUPED_REPORT_SCHEMA, SESSIONS_REPORT_SCHEMA),
        )
        published = (SCHEMA_FILE, SCHEMA_FILE_2, SCHEMA_FILE_3, SCHEMA_FILE_4)
        self.assertEqual(sorted(entry.name for entry in SCHEMAS.iterdir()), [file.name for file in published])
        for identity, file in zip(REPORT_SCHEMAS, published, strict=True):
            with self.subTest(identity):
                schema = read_schema(file)
                Draft202012Validator.check_schema(schema)
                self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
                self.assertEqual(schema["$id"], identity)
                self.assertEqual(schema["properties"]["schema"], {"const": identity})

    def test_schemas_are_self_contained_and_closed(self) -> None:
        for file in (SCHEMA_FILE, SCHEMA_FILE_2, SCHEMA_FILE_3, SCHEMA_FILE_4):
            with self.subTest(file.name):
                self.assert_self_contained_and_closed(read_schema(file))

    def assert_self_contained_and_closed(self, schema: Any) -> None:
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
        self.assertEqual(check["execution"]["properties"]["status"]["enum"], RECORDED_STATUSES)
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

    def test_version_2_matches_the_engine(self) -> None:
        schema = read_schema(SCHEMA_FILE_2)
        definitions = schema["$defs"]
        check = definitions["check"]["properties"]
        self.assertEqual(check["execution"]["properties"]["status"]["enum"], RECORDED_STATUSES)
        self.assertEqual(definitions["session"]["properties"]["status"]["enum"], [status.value for status in SessionStatus])
        self.assertEqual(
            schema["properties"]["ci"]["properties"]["reasons"]["items"]["enum"], [reason.value for reason in CiReason]
        )
        self.assertEqual(check["disposition"]["anyOf"][0]["enum"], [item.value for item in Disposition])
        outcome = definitions["declaration_outcome"]["properties"]
        self.assertEqual(outcome["outcome"]["enum"], [item.value for item in DeclarationOutcome])
        self.assertEqual(outcome["cause"]["anyOf"][0]["enum"], [item.value for item in StaleCause])
        self.assertEqual(
            schema["properties"]["known_defects"]["properties"]["schema"]["enum"], [KNOWN_DEFECTS_1]
        )

    def test_version_2_records_declarations_as_the_contract_defines_them(self) -> None:
        contract = read_schema(DECLARATIONS_SCHEMA)["$defs"]
        recorded = read_schema(SCHEMA_FILE_2)["$defs"]
        self.assertEqual(recorded["declaration"]["required"], contract["declaration"]["required"])
        self.assertEqual(list(recorded["declaration"]["properties"]), list(contract["declaration"]["properties"]))
        self.assertEqual(
            recorded["declaration"]["properties"]["finding"]["pattern"],
            contract["declaration"]["properties"]["finding"]["pattern"],
        )
        self.assertEqual(recorded["review"]["required"], contract["review"]["required"])
        self.assertEqual(list(recorded["review"]["properties"]), list(contract["review"]["properties"]))
        for member in ("if", "then", "else"):
            self.assertEqual(recorded["review"][member], contract["review"][member])

    def test_version_2_adds_members_to_version_1(self) -> None:
        first, second = read_schema(SCHEMA_FILE), read_schema(SCHEMA_FILE_2)
        objects = {
            "document": lambda schema: schema,
            "implementation": lambda schema: schema["$defs"]["implementation"],
            "counts": lambda schema: schema["$defs"]["implementation"]["properties"]["counts"],
            "check": lambda schema: schema["$defs"]["check"],
        }
        for name, find in objects.items():
            with self.subTest(name):
                old, new = find(first), find(second)
                self.assertEqual([item for item in new["required"] if item not in ADDED[name]], old["required"])
                self.assertEqual([item for item in new["properties"] if item not in ADDED[name]], list(old["properties"]))

    def test_version_3_only_adds_members_to_version_2(self) -> None:
        second, third = read_schema(SCHEMA_FILE_2), read_schema(SCHEMA_FILE_3)
        definitions = third["$defs"]
        for name in ("standard", "combination", "group"):
            del definitions[name]
        # Version 3 defines the counts once, for sessions and groups, and permits no known-defect document.
        definitions["implementation"]["properties"]["counts"] = definitions.pop("counts")
        nullable = third["properties"]["known_defects"]
        self.assertEqual(nullable["anyOf"][1], {"type": "null"})
        third["properties"]["known_defects"] = nullable["anyOf"][0]
        for name in ("implementation", "check"):
            for member in ADDED_3[name]:
                definitions[name]["required"].remove(member)
                del definitions[name]["properties"][member]
        for schema in (second, third):
            for member in ("$id", "title", "description"):
                del schema[member]
            del schema["properties"]["schema"]
            schema["properties"]["known_defects"].pop("description", None)
            del schema["$defs"]["implementation"]["properties"]["declarations"]["description"]
        self.assertEqual(third, second)

    def test_version_4_matches_the_engine(self) -> None:
        definitions = read_schema(SCHEMA_FILE_4)["$defs"]

        def values(name: str, *path: str) -> Any:
            item = definitions[name]["properties"]
            for part in path:
                item = item[part]
            return item["enum"] if "enum" in item else item["anyOf"][0]["enum"]

        for found, engine in (
            (values("check", "execution", "properties", "status"), ExecutionStatus),
            (values("session", "status"), SessionStatus),
            (values("session", "start"), isolation.SessionStart),
            (values("session", "handshake"), isolation.HandshakeRelation),
            (values("session", "cleanup"), Cleanup),
            (values("isolation", "mode"), isolation.IsolationMode),
            (values("isolation", "stop", "properties", "reason"), isolation.StopReason),
            (values("cpu_time", "state"), LimitState),
            (values("memory", "state"), LimitState),
            (values("session", "limit_events")[3], ResourceLimit),
        ):
            with self.subTest(engine.__name__):
                self.assertEqual(found, [item.value for item in engine])

    def test_version_4_changes_only_the_sessions_of_version_3(self) -> None:
        third, fourth = read_schema(SCHEMA_FILE_3), read_schema(SCHEMA_FILE_4)
        old, new = third["$defs"], fourth["$defs"]
        self.assertEqual(sorted(new.keys() - old.keys()), ["cpu_time", "isolation", "memory"])
        self.assertEqual(old.keys() - new.keys(), set())
        for name in old.keys() - {"implementation", "session", "counts", "check"}:
            self.assertEqual(new[name], old[name], name)
        for name, added, removed in (
            ("implementation", ["isolation", "protocol", "containment", "controls", "sessions"], ["session"]),
            ("counts", ["not_run"], []),
            ("check", ["session"], []),
        ):
            with self.subTest(name):
                self.assertEqual(new[name]["required"], list(new[name]["properties"]))
                self.assertEqual([item for item in new[name]["required"] if item not in old[name]["required"]], added)
                kept = [item for item in old[name]["required"] if item not in new[name]["required"]]
                self.assertEqual(kept, removed)
        self.assertEqual({**fourth["properties"], "schema": None, "implementations": None},
                         {**third["properties"], "schema": None, "implementations": None})


if __name__ == "__main__":
    unittest.main()

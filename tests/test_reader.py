# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The offline report reader: accepted reports, each consistency rule, and the diagnostics.

The tests need no Corpus checkout and no adapter. They read the
reports in `data/reports/` and the reports of the reference runs, whose
baseline v0.1.0 wrote, and change single records of them.
"""

from __future__ import annotations

import copy
import json
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any

from opentlv_probe import CiReason, report_error
from opentlv_probe.reader import ReadStatus, json_text, pointer, read_report, reason_paths

DATA = Path(__file__).resolve().parent / "data"
# The baseline replaces the platform's containment; any permitted value serves.
_BASELINE = (DATA / "reference-runs.json").read_text(encoding="utf-8").replace("<containment>", "job-object")
REPORTS: dict[str, dict[str, Any]] = {
    name: run["report"] for name, run in json.loads(_BASELINE)["runs"].items() if run["report"] is not None
}
REPORTS["editions-v3"] = json.loads((DATA / "reports" / "report-3.json").read_bytes())
S = "/implementations/0"
Found = list[tuple[str, str | None]]


def encode(document: Any) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def session(document: dict[str, Any]) -> dict[str, Any]:
    return document["implementations"][0]


def check(document: dict[str, Any], index: int = 0) -> dict[str, Any]:
    return session(document)["checks"][index]


def setter(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    """Return a change that sets the value at a JSON Pointer."""

    def change(document: dict[str, Any]) -> None:
        target: Any = document
        *parents, last = [int(part) if part.isdigit() else part for part in path.split("/")[1:]]
        for part in parents:
            target = target[part]
        target[last] = value

    return change


class ReaderTestCase(unittest.TestCase):
    maxDiff = None

    def found(self, name: str, *changes: Callable[[dict[str, Any]], None]) -> Found:
        document = copy.deepcopy(REPORTS[name])
        for change in changes:
            change(document)
        report = read_report(encode(document))
        self.assertEqual(report.document is None, bool(report.diagnostics))
        return [(item.code, item.location) for item in report.diagnostics]


class ValidReportTest(ReaderTestCase):
    def test_every_reference_report_is_valid(self) -> None:
        self.assertEqual({report["schema"][-1] for report in REPORTS.values()}, {"5"})
        for name, document in REPORTS.items():
            with self.subTest(name):
                report = read_report(encode(document))
                self.assertEqual([str(item) for item in report.diagnostics], [])
                self.assertIs(report.status, ReadStatus.VALID)
                self.assertEqual(report.document, document)

    def test_saved_reports_are_valid(self) -> None:
        for version in (1, 2, 3, 4):
            data = (DATA / "reports" / f"report-{version}.json").read_bytes()
            self.assertEqual(read_report(data).diagnostics, ())

    def test_whitespace_and_member_order_have_no_effect(self) -> None:
        document = REPORTS["known-defects-v2"]
        for data in (
            encode(document).replace(b"\n", b"\r\n"),
            json.dumps(document, sort_keys=True).encode("ascii"),
        ):
            self.assertIs(read_report(data).status, ReadStatus.VALID)

    def test_reasons_name_the_records_that_cause_them(self) -> None:
        found = reason_paths(REPORTS["crash-after-mismatch-v1"])
        self.assertEqual(
            {reason: [pointer(path) for path in paths] for reason, paths in found.items()},
            {
                CiReason.SESSION_FAILED: [f"{S}/session/status"],
                CiReason.EXECUTION_ERROR: [f"{S}/checks/{index}/verdict" for index in (1, 2, 3)],
                CiReason.UNRESOLVED_MISMATCH: [f"{S}/checks/0/disposition"],
            },
        )

    def test_a_second_session_with_the_same_checks_is_valid(self) -> None:
        self.assertEqual(self.found("success-v1", self.repeat), [])

    def test_a_second_session_with_other_checks(self) -> None:
        # The digest of both checks of the case changes, so the session agrees with itself.
        def digest(document: dict[str, Any]) -> None:
            for item in document["implementations"][1]["checks"][:2]:
                item["digest"] = "sha256:" + "0" * 64

        second = "/implementations/1/checks"
        self.assertEqual(
            self.found("success-v1", self.repeat, digest),
            [("report.selection", f"{second}/0/digest"), ("report.selection", f"{second}/1/digest")],
        )
        found = self.found("success-v1", self.repeat, lambda d: d["implementations"][1]["checks"].pop())
        self.assertIn(("report.selection", second), found)
        self.assertIn(("report.count", "/selection/checks"), found)

    @staticmethod
    def repeat(document: dict[str, Any]) -> None:
        document["implementations"].append(copy.deepcopy(document["implementations"][0]))


class StageTest(ReaderTestCase):
    def one(self, data: bytes, status: ReadStatus = ReadStatus.INVALID) -> tuple[str, str | None, str]:
        report = read_report(data)
        self.assertIs(report.status, status)
        self.assertIsNone(report.document)
        (item,) = report.diagnostics
        return item.code, item.location, item.message

    def test_strict_json(self) -> None:
        text = encode(REPORTS["success-v1"])
        self.assertEqual(self.one(text[:200])[0], "json.syntax")
        self.assertEqual(self.one(b'{\n  "a": ]')[:2], ("json.syntax", "line 2 column 8"))
        code, location, message = self.one(text.decode("utf-8").encode("utf-16"))
        self.assertEqual((code, location), ("json.encoding", None))
        self.assertIn("a shell may have converted", message)
        self.assertEqual(self.one(b"\xef\xbb\xbf" + text)[0], "json.encoding")
        code, _, message = self.one(text.replace(b'"schema":', b'"schema": "x", "schema":', 1))
        self.assertEqual((code, message), ("json.duplicate-member", 'duplicate member name "schema"'))
        self.assertEqual(self.one(text.replace(b'"error": 0', b'"error": 0.0', 1))[0], "json.number")
        self.assertEqual(self.one(b'"\\ud800"')[0], "json.string")
        self.assertEqual(self.one(b"[" * 100_000)[:2], ("json.syntax", None))

    def test_a_duplicate_member_name_is_escaped(self) -> None:
        message = self.one(b'{"\\u001b[2J\\u202e": 1, "\\u001b[2J\\u202e": 2}')[2]
        self.assertEqual(message, 'duplicate member name "\\u001b[2J\\u202e"')

    def test_versions(self) -> None:
        document = REPORTS["success-v1"]
        for identity in ("urn:opentlv:probe:schema:report:1", "x"):
            data = encode({**document, "schema": identity})
            self.assertEqual(self.one(data, ReadStatus.UNSUPPORTED)[:2], ("report.unsupported", "/schema"))
        for value, location in (([], "(document)"), ({}, "(document)"), ({"schema": 1}, "/schema")):
            self.assertEqual(self.one(encode(value))[:2], ("report.schema", location))

    def test_unknown_protocol_version(self) -> None:
        changed = copy.deepcopy(document := REPORTS["success-v1"])
        session(changed)["handshake"]["version"] = 1
        session(changed)["session"]["protocol"]["selected"] = 1
        self.assertEqual(
            self.one(encode(changed), ReadStatus.UNSUPPORTED)[:2],
            ("report.unsupported", f"{S}/session/protocol/selected"),
        )
        self.assertEqual(session(document)["handshake"]["version"], 2)

    def test_schema(self) -> None:
        # Version 1 has no such reason. Later stages do not run.
        changes = setter("/ci/reasons", ["stale-declaration"]), setter(f"{S}/counts/judged", 7)
        self.assertEqual(self.found("mismatch-v1", *changes), [("report.schema", "/ci/reasons/0")])


# Each change breaks the rule that the comment names, and nothing else than the listed locations.
RULES: tuple[tuple[str, str, Any, Found], ...] = (
    # Identities
    ("success-v1", f"{S}/checks/0/key", "other", [("report.identity", f"{S}/checks/0/check_id")]),
    ("success-v1", f"{S}/checks/1/digest", "sha256:" + "0" * 64, [("report.identity", f"{S}/checks/1/digest")]),
    # Selection
    (
        "success-v1",
        "/selection/excluded/0/case_id",
        "demo.flat.000001",
        [("report.selection", "/selection/excluded/0/case_id")],
    ),
    (
        "success-v1",
        "/selection/excluded/1/case_id",
        "demo.flat.000010",
        [("report.selection", "/selection/excluded/1/case_id")],
    ),
    ("success-v1", "/selection/include_deprecated", True, [("report.selection", "/selection/excluded/0/reason")]),
    ("success-v1", f"{S}/checks/2/state", "deprecated", [("report.selection", f"{S}/checks/2/state")]),
    (
        "stale-declaration-v2",
        "/selection/cases",
        ["demo.flat.000001"],
        [("report.selection", f"{S}/checks/0/case_id")],
    ),
    ("unusable-collection", "/selection/checks", 1, [("report.selection", "/selection/checks")]),
    # Sessions
    ("success-v1", f"{S}/implementation/version", "9", [("report.session", f"{S}/implementation")]),
    ("success-v1", f"{S}/adapter", None, [("report.session", f"{S}/adapter")]),
    ("start-failed", f"{S}/session/protocol/selected", 1, [("report.session", f"{S}/session/protocol/selected")]),
    ("start-failed", f"{S}/session/terminated", True, [("report.session", f"{S}/session/terminated")]),
    ("start-failed", f"{S}/session/exit_status", 1, [("report.session", f"{S}/session/exit_status")]),
    ("success-v1", f"{S}/session/exit_status", 5, [("report.session", f"{S}/session/exit_status")]),
    ("success-v1", f"{S}/session/terminated", True, [("report.session", f"{S}/session/terminated")]),
    ("success-v1", f"{S}/session/stderr/truncated", True, [("report.session", f"{S}/session/stderr/truncated")]),
    ("crash-after-mismatch-v1", f"{S}/session/status", "exit-failed", [
        ("report.session", f"{S}/checks/{index}/execution/status") for index in (1, 2, 3)
    ]),
    ("exit-failed-after-mismatch", f"{S}/session/status", "terminated", [("report.session", f"{S}/session/status")]),
    # Executions
    (
        "success-v1",
        f"{S}/checks/0/request_id",
        "77",
        [("report.execution", f"{S}/checks/0/response/id")],
    ),
    (
        "success-v1",
        f"{S}/checks/0/support/applicability",
        "unsupported",
        [("report.execution", f"{S}/checks/0/support/applicability")],
    ),
    ("success-v1", f"{S}/checks/0/support", None, [("report.execution", f"{S}/checks/0/support")]),
    (
        "success-v1",
        f"{S}/checks/0/undeclared_limit",
        True,
        [
            ("report.count", f"{S}/counts/undeclared_limit"),
            ("report.count", f"{S}/groups/0/counts/undeclared_limit"),
            ("report.execution", f"{S}/checks/0/undeclared_limit"),
        ],
    ),
    # Protocol records
    ("success-v1", f"{S}/handshake/limits/complete", 1, [("report.record", f"{S}/handshake")]),
    ("success-v1", f"{S}/session/protocol/offered", [1], [("report.record", f"{S}/handshake")]),
    ("success-v1", f"{S}/checks/0/response/extra", 1, [("report.record", f"{S}/checks/0/response")]),
    # Evaluation
    ("success-v1", f"{S}/checks/3/reason_match", "mismatch", [("report.evaluation", f"{S}/checks/3/reason_match")]),
    ("success-v1", f"{S}/checks/0/expect", {}, [("report.evaluation", f"{S}/checks/0/verdict")]),
    (
        "mismatch-v1",
        f"{S}/checks/2/differences/0/changes/0/expected",
        "03",
        [("report.evaluation", f"{S}/checks/2/differences/0/changes/0")],
    ),
    (
        "mismatch-v1",
        f"{S}/checks/2/differences/0/truncated",
        True,
        [("report.evaluation", f"{S}/checks/2/differences/0/truncated")],
    ),
    (
        "mismatch-v1",
        f"{S}/checks/2/differences/0/expected",
        1,
        [("report.evaluation", f"{S}/checks/2/differences/0/expected")],
    ),
    # Counts
    *(
        ("known-defects-v2", f"{S}/counts/{name}", 99, [("report.count", f"{S}/counts/{name}")])
        for name in REPORTS["known-defects-v2"]["implementations"][0]["counts"]
    ),
    ("success-v1", "/selection/checks", 9, [("report.count", "/selection/checks")]),
    # Declarations
    (
        "changed-finding-v2",
        f"{S}/declarations/0/cause",
        "passed",
        [("report.declaration", f"{S}/declarations/0/cause")],
    ),
    (
        "changed-finding-v2",
        f"{S}/checks/0/declaration",
        None,
        [("report.declaration", f"{S}/checks/0/declaration")],
    ),
    ("stale-declaration-v2", "/known_defects/declarations/0/digest", "sha256:" + "0" * 64, [
        ("report.declaration", f"{S}/declarations/0/cause")
    ]),
    # CI result
    ("unusable-collection", "/ci/reasons", ["corpus-defect"], [("report.ci", "/ci/reasons")]),
    (
        "mismatch-v1",
        "/ci",
        {"result": "failure", "exit_code": 1, "reasons": ["unresolved-mismatch"]},
        [("report.ci", "/ci/result")],
    ),
    (
        "zero-judged-v1",
        "/ci",
        {"result": "success", "exit_code": 0, "reasons": []},
        [("report.ci", "/ci/result"), ("report.ci", "/ci/reasons")],
    ),
)


class ConsistencyTest(ReaderTestCase):
    def test_one_changed_record(self) -> None:
        for name, path, value, expected in RULES:
            with self.subTest(report=name, path=path):
                self.assertEqual(self.found(name, setter(path, value)), expected)

    def test_a_repeated_check(self) -> None:
        found = self.found("success-v1", lambda d: session(d)["checks"].insert(1, check(d)))
        self.assertIn(("report.identity", f"{S}/checks/1/check_id"), found)
        self.assertIn(("report.identity", f"{S}/checks/1/request_id"), found)
        self.assertIn(("report.count", f"{S}/counts/selected"), found)

    def test_a_failure_recorded_as_a_pass(self) -> None:
        change = {"verdict": "pass", "differences": [], "disposition": None}
        self.assertEqual(
            self.found("mismatch-v1", lambda d: check(d).update(change)),
            [
                ("report.count", f"{S}/counts/pass"),
                ("report.count", f"{S}/counts/fail"),
                ("report.count", f"{S}/counts/unresolved"),
                *(("report.count", f"{S}/groups/0/counts/{member}") for member in ("pass", "fail", "unresolved")),
                ("report.evaluation", f"{S}/checks/0/verdict"),
            ],
        )

    def test_a_completed_check_recorded_as_an_error(self) -> None:
        change = {"verdict": "error", "reason_match": None}
        found = self.found("success-v1", lambda d: check(d).update(change))
        self.assertIn(("report.evaluation", f"{S}/checks/0/verdict"), found)

    def test_a_crashed_session_recorded_as_completed(self) -> None:
        self.assertEqual(
            self.found("crash-after-mismatch-v1", setter(f"{S}/session/status", "completed")),
            [
                ("report.session", f"{S}/session/exit_status"),
                *(("report.session", f"{S}/checks/{index}/execution/status") for index in (1, 2, 3)),
                ("report.ci", "/ci/reasons"),
            ],
        )

    def test_a_request_after_the_failed_one(self) -> None:
        def change(document: dict[str, Any]) -> None:
            check(document, 2).update(copy.deepcopy(check(REPORTS["success-v1"], 2)), request_id="3")
            check(document, 2)["response"]["id"] = "3"

        found = self.found("crash-after-mismatch-v1", change)
        self.assertIn(("report.session", f"{S}/checks/2/execution/status"), found)

    def test_a_missing_handshake(self) -> None:
        found = self.found("success-v1", setter(f"{S}/handshake", None))
        self.assertEqual(
            found,
            [
                ("report.session", f"{S}/adapter"),
                ("report.session", f"{S}/implementation"),
                ("report.session", f"{S}/session/status"),
                ("report.session", f"{S}/session/protocol/selected"),
            ],
        )

    def test_a_proposed_declaration_never_makes_a_finding_known(self) -> None:
        self.assertEqual(
            self.found("proposed-declaration-v2", setter(f"{S}/checks/0/disposition", "known")),
            [
                ("report.count", f"{S}/counts/known"),
                ("report.count", f"{S}/counts/unresolved"),
                ("report.count", f"{S}/groups/0/counts/known"),
                ("report.count", f"{S}/groups/0/counts/unresolved"),
                ("report.declaration", f"{S}/checks/0/disposition"),
                ("report.ci", "/ci/result"),
                ("report.ci", "/ci/reasons"),
            ],
        )

    def test_repeated_declarations(self) -> None:
        def change(document: dict[str, Any]) -> None:
            document["known_defects"]["declarations"] *= 2
            session(document)["declarations"].append({**session(document)["declarations"][0], "index": 1})

        self.assertEqual(
            self.found("proposed-declaration-v2", change),
            [
                ("report.declaration", "/known_defects/declarations/1"),
                ("report.declaration", f"{S}/declarations/1"),
            ],
        )

    def test_more_changes_than_a_report_records(self) -> None:
        def change(count: int, recorded: int, truncated: bool) -> Callable[[dict[str, Any]], None]:
            def apply(document: dict[str, Any]) -> None:
                item = check(document)
                item["expect"] = {"result": {"outcome": "accept", "elements": []}}
                item["response"]["observation"] = {"outcome": "accept", "elements": list(range(count))}
                changes = [{"pointer": f"/elements/{index}", "observed": index} for index in range(recorded)]
                item["differences"] = [{"expected": 0, "changes": changes, "truncated": truncated}]

            return apply

        base = f"{S}/checks/0/differences/0"
        for arguments, expected in (
            ((100, 100, False), []),
            ((101, 100, True), []),
            ((101, 100, False), [("report.evaluation", f"{base}/truncated")]),
            ((101, 99, True), [("report.evaluation", f"{base}/changes")]),
            ((5, 4, False), [("report.evaluation", f"{base}/changes")]),
        ):
            with self.subTest(arguments):
                self.assertEqual(self.found("exit-failed-after-mismatch", change(*arguments)), expected)

    def test_a_harness_error(self) -> None:
        def change(document: dict[str, Any]) -> None:
            session(document)["session"]["status"] = "harness-error"
            check(document, 1)["execution"]["status"] = "harness-error"

        self.assertEqual(self.found("crash-after-mismatch-v1", change), [])
        second = setter(f"{S}/checks/2/execution/status", "harness-error")
        found = self.found("crash-after-mismatch-v1", change, second)
        self.assertIn(("report.session", f"{S}/checks/2/execution/status"), found)

    def test_diagnostics_never_affect_validity(self) -> None:
        changes = (
            setter(f"{S}/checks/0/response/detail", "verdict: fail"),
            setter(f"{S}/checks/0/response/native_code", "E"),
            setter(f"{S}/checks/0/execution/detail", "other"),
            setter(f"{S}/session/detail", "other"),
        )
        self.assertEqual(self.found("success-v1", *changes), [])


class ReportErrorTest(unittest.TestCase):
    def test_accepts_what_only_the_reader_refuses(self) -> None:
        changed = copy.deepcopy(REPORTS["known-defects-v2"])
        session(changed)["counts"]["judged"] = 99
        self.assertIn("counts/judged", report_error(changed) or "")
        session(changed)["declarations"][1]["index"] = 0
        self.assertEqual(report_error(changed), f"{S}/declarations/1/index: 0 is not the position 1")


class TextTest(unittest.TestCase):
    def test_text_cannot_control_a_terminal(self) -> None:
        text = "\x1b[2J\x7f\x9b\u061c\u200b\u202e\u2066\ufeff\n\"ž"
        self.assertEqual(
            json_text(text), '"\\u001b[2J\\u007f\\u009b\\u061c\\u200b\\u202e\\u2066\\ufeff\\n\\"ž"'
        )
        self.assertEqual(json_text({"b": [1, None], "a": True}), '{"a": true, "b": [1, null]}')

    def test_pointer(self) -> None:
        self.assertEqual(pointer(()), "(document)")
        self.assertEqual(pointer(("a/b", 0, "c~d")), "/a~1b/0/c~0d")

    def test_diagnostic_line(self) -> None:
        report = read_report(b"[]")
        self.assertTrue(str(report.diagnostics[0]).startswith("report.schema: (document): "))


if __name__ == "__main__":
    unittest.main()

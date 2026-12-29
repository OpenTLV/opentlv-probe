# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Known-defect matching and the CI policy.

The sessions run the Corpus example collection and are built directly from
execution results, without an adapter process, so that each outcome of a
declaration can be combined with the other conditions of the CI result.
The declarations are the published valid examples, so the tests follow the
matching examples of `docs/known-defects.md`. The tests inject observations;
they never change an expectation to provoke a result.
"""

from __future__ import annotations

import copy
import dataclasses
import unittest
from importlib.resources import files
from typing import Any

from helpers import DIGEST_CLAUSE_REMOVED, SNAPSHOT

from opentlv_probe import (
    PROTOCOL_VERSIONS,
    AdapterCommand,
    Applicability,
    Check,
    CheckExecution,
    CiReason,
    CiResult,
    Collection,
    DeclarationMatch,
    DeclarationOutcome,
    Disposition,
    ExecutionControls,
    ExecutionStatus,
    Identity,
    KnownDefect,
    Response,
    ResponseStatus,
    SelectionPolicy,
    SessionResult,
    SessionStatus,
    StaleCause,
    StreamCapture,
    SupportDecision,
    Verdict,
    assess,
    build_report,
    evaluate,
    load_snapshot,
    match_known_defects,
    read_known_defects,
    report_error,
    select,
)
from opentlv_probe.adapter import parse_handshake
from opentlv_probe.known_defects import match_evaluated

EXAMPLES = files("opentlv_probe") / "declarations" / "examples" / "2" / "valid"
REVISION = "0123456789abcdef0123456789abcdef01234567"
LIBRARY = Identity("example-library", "2.4.1", REVISION)
WITHOUT_REVISION = Identity("example-library", "2.4.1")
EARLIER = Identity("example-library", "2.4.0")

CASE_1 = "example.case.000001/decode"
CASE_2 = "example.case.000002/decode"
CASE_3 = "example.case.000003/decode"

# The expected results of the example cases, and the declared defects.
EXPECTED = {
    CASE_1: {
        "outcome": "accept",
        "elements": [{"tag": "0000", "value": ""}, {"tag": "1234", "value": "aa"}, {"tag": "1234", "value": "bbcc"}],
    },
    CASE_2: {"outcome": "accept", "elements": [{"tag": "0102030405060708", "value": "ff"}]},
    CASE_3: {"outcome": "reject", "reason": "truncated.value"},
}
DROPPED = {"outcome": "accept", "elements": [{"tag": "1234", "value": "aa"}, {"tag": "1234", "value": "bbcc"}]}
REORDERED = {"elements": [{"value": "aa", "tag": "1234"}, {"tag": "1234", "value": "bbcc"}], "outcome": "accept"}
REVERSED = {"outcome": "accept", "elements": [{"tag": "1234", "value": "aa"}, {"tag": "0000", "value": ""}]}
SWAPPED = {"outcome": "accept", "elements": [{"tag": "0807060504030201", "value": "ff"}]}
APPLICABLE = SupportDecision(Applicability.APPLICABLE)
UNSUPPORTED = SupportDecision(Applicability.UNSUPPORTED, "no such request")


def declarations(name: str) -> tuple[KnownDefect, ...]:
    unit = load_snapshot(SNAPSHOT, Collection.EXAMPLE)
    return tuple(dataclasses.replace(entry, snapshot_sha256=unit.inputs.content)
                 for entry in read_known_defects((EXAMPLES / f"{name}.json").read_bytes()))


REVIEWED = declarations("reviewed")
A, B, C = REVIEWED
(PROPOSED,) = declarations("proposed")


def handshake(implementation: Identity) -> dict[str, Any]:
    identity: dict[str, Any] = {"name": implementation.name, "version": implementation.version}
    if implementation.revision is not None:
        identity["revision"] = implementation.revision
    return {
        "type": "handshake",
        "version": 2,
        "adapter": {"name": "policy-test-adapter", "version": "1"},
        "implementation": identity,
        "standards": [
            {
                "ref": "urn:opentlv:corpus:standard:fixed",
                "rules": "flat",
                "request": {"operation": "decode", "strictness": "strict", "view": "sequence"},
                "configurations": True,
                "capabilities": [],
            }
        ],
        "limits": {"complete": True, "known": [{"id": "value-length", "description": "Short values only"}]},
    }


def completed(check: Check, observation: dict[str, Any], **diagnostics: str) -> CheckExecution:
    number = check.case_id[-1]
    record = {"type": "response", "id": number, "status": "completed", "observation": observation, **diagnostics}
    response = Response(ResponseStatus.COMPLETED, observation=copy.deepcopy(observation), record=record, **diagnostics)
    return CheckExecution(check, ExecutionStatus.COMPLETED, APPLICABLE, number, response)


class PolicyTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshot = load_snapshot(SNAPSHOT, Collection.EXAMPLE)
        # The example case 3 is deprecated, so the selection includes it explicitly.
        cls.selection = select(cls.snapshot, SelectionPolicy.of((), include_deprecated=True))
        cls.checks = {check.check_id: check for check in cls.selection.checks}
        assert list(cls.checks) == [CASE_1, CASE_2, CASE_3] and not cls.snapshot.defects

    def session(
        self,
        overrides: dict[str, Any] | None = None,
        implementation: Identity | None = LIBRARY,
        status: SessionStatus = SessionStatus.COMPLETED,
        selection: Any = None,
    ) -> SessionResult:
        """Return a session in which every check passes, except those of `overrides`.

        An override is an observation or a whole execution.
        """
        overrides = overrides or {}
        executions = []
        for check in (selection or self.selection).checks:
            override = overrides.get(check.check_id, EXPECTED[check.check_id])
            executions.append(override if isinstance(override, CheckExecution) else completed(check, override))
        return SessionResult(
            command=AdapterCommand("adapter"),
            controls=ExecutionControls(),
            containment="process-group",
            offered_versions=PROTOCOL_VERSIONS,
            status=status,
            detail="",
            handshake=None if implementation is None else parse_handshake(handshake(implementation)),
            executions=tuple(executions),
            exit_status=0 if status is SessionStatus.COMPLETED else None,
            terminated=status is not SessionStatus.COMPLETED,
            stderr=StreamCapture(),
        )

    def assess(self, *sessions: SessionResult, known_defects: Any = REVIEWED, selection: Any = None) -> Any:
        return assess(self.snapshot, selection or self.selection, sessions, known_defects)

    def outcomes(self, assessment: Any, index: int = 0) -> list[tuple[str, DeclarationOutcome, StaleCause | None]]:
        return [
            (match.declaration.finding, match.outcome, match.cause)
            for match in assessment.sessions[index].declarations
        ]

    def check(self, assessment: Any, check_id: str, index: int = 0) -> Any:
        (found,) = [item for item in assessment.sessions[index].checks if item.execution.check.check_id == check_id]
        return found

    def assertResult(self, assessment: Any, result: CiResult, *reasons: CiReason) -> None:
        self.assertEqual((assessment.result, assessment.reasons), (result, reasons))
        self.assertEqual(assessment.exit_code, {CiResult.SUCCESS: 0, CiResult.FAILURE: 1, CiResult.MISMATCH: 3}[result])


class MatchingExamplesTest(PolicyTestCase):
    """The matching examples of the contract, row by row."""

    def test_declared_observation_is_a_known_finding(self) -> None:
        for observation in (DROPPED, REORDERED):
            with self.subTest(observation=observation):
                assessment = self.assess(self.session({CASE_1: observation}))
                self.assertEqual(
                    self.outcomes(assessment),
                    [
                        ("EX-2026-001", DeclarationOutcome.MATCHED, None),
                        ("EX-2026-002", DeclarationOutcome.STALE, StaleCause.PASSED),
                        ("EX-2026-001", DeclarationOutcome.OUT_OF_SCOPE, None),
                    ],
                )
                checked = self.check(assessment, CASE_1)
                self.assertEqual(checked.evaluation.verdict, Verdict.FAIL)
                self.assertEqual(checked.evaluation.disposition, Disposition.KNOWN)
                self.assertIs(checked.declaration.declaration, A)
                self.assertResult(assessment, CiResult.SUCCESS)

    def test_fixed_defect_makes_a_required_declaration_stale(self) -> None:
        assessment = self.assess(self.session())
        self.assertEqual(self.outcomes(assessment)[0], ("EX-2026-001", DeclarationOutcome.STALE, StaleCause.PASSED))
        checked = self.check(assessment, CASE_1)
        self.assertEqual((checked.evaluation.verdict, checked.evaluation.disposition), (Verdict.PASS, None))
        self.assertResult(assessment, CiResult.FAILURE, CiReason.STALE_DECLARATION)

    def test_changed_observation_is_unresolved_and_stale(self) -> None:
        for observation in (REVERSED, {"outcome": "reject", "reason": "truncated.value"}, {"outcome": "reject"}):
            with self.subTest(observation=observation):
                assessment = self.assess(self.session({CASE_1: observation}))
                self.assertEqual(
                    self.outcomes(assessment)[0],
                    ("EX-2026-001", DeclarationOutcome.STALE, StaleCause.OBSERVATION_CHANGED),
                )
                checked = self.check(assessment, CASE_1)
                self.assertEqual(
                    (checked.evaluation.verdict, checked.evaluation.disposition), (Verdict.FAIL, Disposition.UNRESOLVED)
                )
                self.assertResult(
                    assessment, CiResult.FAILURE, CiReason.STALE_DECLARATION, CiReason.UNRESOLVED_MISMATCH
                )

    def test_missing_evidence(self) -> None:
        check = self.checks[CASE_1]
        response = Response(
            ResponseStatus.UNSUPPORTED,
            record={"type": "response", "id": "1", "status": "unsupported", "cause": "limit", "limit": "value-length"},
            cause="limit",
            limit="value-length",
        )
        executions = {
            "unsupported by the declaration": (CheckExecution(check, ExecutionStatus.UNSUPPORTED, UNSUPPORTED), ()),
            "over a known limit": (
                CheckExecution(check, ExecutionStatus.UNSUPPORTED, APPLICABLE, "1", response),
                (),
            ),
            "timeout": (
                CheckExecution(check, ExecutionStatus.TIMEOUT, APPLICABLE, "1", detail="no response"),
                (CiReason.SESSION_FAILED, CiReason.EXECUTION_ERROR),
            ),
        }
        for name, (execution, failures) in executions.items():
            with self.subTest(name):
                status = SessionStatus.TERMINATED if failures else SessionStatus.COMPLETED
                assessment = self.assess(self.session({CASE_1: execution}, status=status))
                self.assertEqual(self.outcomes(assessment)[0], ("EX-2026-001", DeclarationOutcome.MISSING_EVIDENCE, None))
                self.assertIsNone(self.check(assessment, CASE_1).evaluation.disposition)
                self.assertResult(assessment, CiResult.FAILURE, *failures, CiReason.MISSING_EVIDENCE)

    def test_revised_definition_makes_a_declaration_stale(self) -> None:
        revised = dataclasses.replace(A, digest=DIGEST_CLAUSE_REMOVED)
        for observation, reasons in (
            (DROPPED, (CiReason.STALE_DECLARATION, CiReason.UNRESOLVED_MISMATCH)),
            (EXPECTED[CASE_1], (CiReason.STALE_DECLARATION,)),
        ):
            with self.subTest(observation=observation):
                assessment = self.assess(self.session({CASE_1: observation}), known_defects=(revised,))
                self.assertEqual(
                    self.outcomes(assessment), [("EX-2026-001", DeclarationOutcome.STALE, StaleCause.DIGEST_CHANGED)]
                )
                self.assertResult(assessment, CiResult.FAILURE, *reasons)
        # Even without evidence, the digest decides first.
        unsupported = CheckExecution(self.checks[CASE_1], ExecutionStatus.UNSUPPORTED, UNSUPPORTED)
        assessment = self.assess(self.session({CASE_1: unsupported}), known_defects=(revised,))
        self.assertEqual(self.outcomes(assessment)[0][2], StaleCause.DIGEST_CHANGED)

    def test_changed_request_or_snapshot_cannot_exempt_a_finding(self) -> None:
        for declaration in (
            dataclasses.replace(A, snapshot_sha256="0" * 64),
            dataclasses.replace(A, descriptor=(*A.descriptor[:4], "last")),
        ):
            with self.subTest(declaration=declaration):
                assessment = self.assess(self.session({CASE_1: DROPPED}), known_defects=(declaration,))
                self.assertEqual(self.outcomes(assessment)[0][2], StaleCause.BINDING_CHANGED)
                self.assertResult(assessment, CiResult.FAILURE, CiReason.STALE_DECLARATION,
                                  CiReason.UNRESOLVED_MISMATCH)

    def test_declaration_that_is_not_required_never_fails(self) -> None:
        for observation in (EXPECTED[CASE_3], {"outcome": "reject", "reason": "truncated"}, {"outcome": "reject"}):
            with self.subTest(observation=observation):
                assessment = self.assess(self.session({CASE_3: observation}), known_defects=(B,))
                self.assertEqual(self.outcomes(assessment), [("EX-2026-002", DeclarationOutcome.STALE, StaleCause.PASSED)])
                self.assertResult(assessment, CiResult.SUCCESS)
        # A changed observation is still an unresolved mismatch.
        assessment = self.assess(self.session({CASE_3: EXPECTED[CASE_1]}), known_defects=(B,))
        self.assertEqual(self.outcomes(assessment)[0][2], StaleCause.OBSERVATION_CHANGED)
        self.assertResult(assessment, CiResult.MISMATCH, CiReason.UNRESOLVED_MISMATCH)
        # Missing evidence is reported but does not fail.
        unsupported = CheckExecution(self.checks[CASE_3], ExecutionStatus.UNSUPPORTED, UNSUPPORTED)
        assessment = self.assess(self.session({CASE_3: unsupported}), known_defects=(B,))
        self.assertEqual(self.outcomes(assessment)[0][1], DeclarationOutcome.MISSING_EVIDENCE)
        self.assertResult(assessment, CiResult.SUCCESS)
        # And a match makes the finding known.
        assessment = self.assess(self.session({CASE_3: dict(B.observation)}), known_defects=(B,))
        self.assertEqual(self.check(assessment, CASE_3).evaluation.disposition, Disposition.KNOWN)
        self.assertResult(assessment, CiResult.SUCCESS)

    def test_implementation_without_the_declared_revision_is_out_of_scope(self) -> None:
        assessment = self.assess(self.session({CASE_1: DROPPED}, implementation=WITHOUT_REVISION))
        self.assertEqual({outcome for _, outcome, _ in self.outcomes(assessment)}, {DeclarationOutcome.OUT_OF_SCOPE})
        checked = self.check(assessment, CASE_1)
        self.assertIsNone(checked.declaration)
        self.assertEqual(checked.evaluation.disposition, Disposition.UNRESOLVED)
        self.assertResult(assessment, CiResult.MISMATCH, CiReason.UNRESOLVED_MISMATCH)

    def test_checks_left_out_of_the_selection_are_out_of_scope(self) -> None:
        selection = select(self.snapshot, SelectionPolicy.of(["example.case.000002"]))
        assessment = self.assess(self.session(selection=selection), selection=selection)
        self.assertEqual({outcome for _, outcome, _ in self.outcomes(assessment)}, {DeclarationOutcome.OUT_OF_SCOPE})
        self.assertResult(assessment, CiResult.SUCCESS)
        # A deprecated case without explicit inclusion is left out, too.
        selection = select(self.snapshot)
        assessment = self.assess(self.session({CASE_1: DROPPED}, selection=selection), selection=selection)
        self.assertEqual(
            [outcome for _, outcome, _ in self.outcomes(assessment)],
            [DeclarationOutcome.MATCHED, DeclarationOutcome.OUT_OF_SCOPE, DeclarationOutcome.OUT_OF_SCOPE],
        )
        self.assertResult(assessment, CiResult.SUCCESS)

    def test_declaration_for_another_version(self) -> None:
        assessment = self.assess(self.session({CASE_1: DROPPED}, implementation=EARLIER))
        self.assertEqual(
            self.outcomes(assessment),
            [
                ("EX-2026-001", DeclarationOutcome.OUT_OF_SCOPE, None),
                ("EX-2026-002", DeclarationOutcome.OUT_OF_SCOPE, None),
                ("EX-2026-001", DeclarationOutcome.MATCHED, None),
            ],
        )
        self.assertIs(self.check(assessment, CASE_1).declaration.declaration, C)
        self.assertResult(assessment, CiResult.SUCCESS)

    def test_proposed_declaration_does_not_tolerate_a_finding(self) -> None:
        assessment = self.assess(self.session({CASE_2: SWAPPED}), known_defects=(PROPOSED,))
        self.assertEqual(self.outcomes(assessment), [("EX-2026-003", DeclarationOutcome.MATCHED, None)])
        checked = self.check(assessment, CASE_2)
        self.assertFalse(checked.declaration.known)
        self.assertEqual(checked.evaluation.disposition, Disposition.UNRESOLVED)
        self.assertResult(assessment, CiResult.MISMATCH, CiReason.UNRESOLVED_MISMATCH)


class MatchingTest(PolicyTestCase):
    def test_identity_is_exact(self) -> None:
        for implementation in (
            Identity("Example-Library", "2.4.1", REVISION),
            Identity("example-library", "v2.4.1", REVISION),
            Identity("example-library", "2.4.1 ", REVISION),
            Identity("example-library", "2.4.1", REVISION.upper()),
            Identity("example-library", "2.4.0", REVISION),
        ):
            with self.subTest(implementation=implementation):
                assessment = self.assess(self.session({CASE_1: DROPPED}, implementation=implementation))
                self.assertEqual({outcome for _, outcome, _ in self.outcomes(assessment)}, {DeclarationOutcome.OUT_OF_SCOPE})
                self.assertResult(assessment, CiResult.MISMATCH, CiReason.UNRESOLVED_MISMATCH)

    def test_rejections_match_by_their_reason(self) -> None:
        declared = read_known_defects(
            (
                '{"schema": "urn:opentlv:probe:schema:known-defects:2", "declarations": [{"finding": "EX-1", '
                '"implementation": {"name": "example-library", "version": "2.4.1", "revision": "%s"}, '
                '"descriptor": ["urn:opentlv:corpus:standard:fixed","flat","decode","strict","sequence"], '
                '"snapshot_sha256": "%s", "check_id": "%s", "digest": "%s", "observation": {"outcome": "reject", "reason": "truncated.value"}, '
                '"review": {"status": "reviewed", "reviewers": ["r"], "date": "2026-12-15"}, "required": true}]}'
                % (REVISION, self.snapshot.inputs.content, CASE_1, A.digest)
            ).encode("utf-8")
        )
        cases = {
            "same reason": ({"outcome": "reject", "reason": "truncated.value"}, DeclarationOutcome.MATCHED),
            "ancestor": ({"outcome": "reject", "reason": "truncated"}, DeclarationOutcome.STALE),
            "no reason": ({"outcome": "reject"}, DeclarationOutcome.STALE),
        }
        for name, (observation, outcome) in cases.items():
            with self.subTest(name):
                assessment = self.assess(self.session({CASE_1: observation}), known_defects=declared)
                self.assertEqual(self.outcomes(assessment)[0][1], outcome)

    def test_diagnostics_never_affect_a_match(self) -> None:
        execution = completed(self.checks[CASE_1], DROPPED, native_code="E42", detail="dropped an element")
        assessment = self.assess(self.session({CASE_1: execution}))
        self.assertEqual(self.outcomes(assessment)[0][1], DeclarationOutcome.MATCHED)
        self.assertResult(assessment, CiResult.SUCCESS)

    def test_evidence_is_unchanged(self) -> None:
        session = self.session({CASE_1: DROPPED})
        assessment = self.assess(session)
        for execution, checked in zip(session.executions, assessment.sessions[0].checks, strict=True):
            evaluation = evaluate(self.snapshot.cases[execution.check.case_id], execution)
            self.assertIs(checked.execution, execution)
            self.assertEqual(checked.evaluation.verdict, evaluation.verdict)
            self.assertEqual(checked.evaluation.reason_match, evaluation.reason_match)
            self.assertEqual(checked.evaluation.differences, evaluation.differences)
        self.assertEqual(session.executions[0].response.observation, DROPPED)

    def test_conflicting_declarations_are_refused(self) -> None:
        conflict = dataclasses.replace(A, finding="EX-2026-009")
        session = self.session({CASE_1: DROPPED})
        with self.assertRaisesRegex(ValueError, "two declarations for example.case.000001/decode"):
            match_known_defects((A, conflict), self.snapshot, session)
        for sessions in ((session,), ()):
            with self.subTest(sessions=len(sessions)), self.assertRaises(ValueError):
                assess(self.snapshot, self.selection, sessions, (A, conflict))
        # Declarations of different identities never conflict.
        other = dataclasses.replace(A, implementation=WITHOUT_REVISION)
        self.assertEqual(len(match_known_defects((A, other), self.snapshot, session)), 2)

    def test_matching_evaluates_each_check_of_the_session(self) -> None:
        session = self.session({CASE_1: DROPPED})
        matches = match_known_defects(REVIEWED, self.snapshot, session)
        self.assertEqual(
            [(match.outcome, match.cause) for match in matches],
            [
                (DeclarationOutcome.MATCHED, None),
                (DeclarationOutcome.STALE, StaleCause.PASSED),
                (DeclarationOutcome.OUT_OF_SCOPE, None),
            ],
        )
        self.assertEqual(matches, self.assess(session).sessions[0].declarations)

    def test_check_outside_the_snapshot_is_refused(self) -> None:
        check = dataclasses.replace(
            self.checks[CASE_1], check_id="example.case.999999/decode", case_id="example.case.999999"
        )
        session = dataclasses.replace(self.session(), executions=(completed(check, DROPPED),))
        with self.assertRaisesRegex(ValueError, "not a check of the snapshot"):
            match_known_defects(REVIEWED, self.snapshot, session)

    def test_evaluated_results_must_follow_the_session(self) -> None:
        session = self.session({CASE_1: DROPPED})
        results = [(e, evaluate(self.snapshot.cases[e.check.case_id], e)) for e in session.executions]
        for name, wrong in (("missing", results[:-1]), ("reordered", results[::-1]), ("none", [])):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "do not follow the executions"):
                match_evaluated(REVIEWED, session, wrong, self.snapshot.inputs.content)
        self.assertEqual(match_evaluated(REVIEWED, session, results, self.snapshot.inputs.content), match_known_defects(REVIEWED, self.snapshot, session))

    def test_known_needs_review_and_match(self) -> None:
        self.assertTrue(DeclarationMatch(A, DeclarationOutcome.MATCHED).known)
        self.assertFalse(DeclarationMatch(PROPOSED, DeclarationOutcome.MATCHED).known)
        self.assertFalse(DeclarationMatch(A, DeclarationOutcome.STALE, StaleCause.PASSED).known)


class PrecedenceTest(PolicyTestCase):
    def test_known_findings_do_not_hide_failures(self) -> None:
        error = CheckExecution(self.checks[CASE_2], ExecutionStatus.CRASHED, APPLICABLE, "2", detail="crashed")
        assessment = self.assess(self.session({CASE_1: DROPPED, CASE_2: error}, status=SessionStatus.TERMINATED))
        self.assertEqual(self.check(assessment, CASE_1).evaluation.disposition, Disposition.KNOWN)
        self.assertResult(assessment, CiResult.FAILURE, CiReason.SESSION_FAILED, CiReason.EXECUTION_ERROR)

    def test_failure_takes_precedence_over_a_new_finding(self) -> None:
        assessment = self.assess(self.session({CASE_2: SWAPPED}))
        self.assertEqual(self.check(assessment, CASE_2).evaluation.disposition, Disposition.UNRESOLVED)
        self.assertResult(assessment, CiResult.FAILURE, CiReason.STALE_DECLARATION, CiReason.UNRESOLVED_MISMATCH)

    def test_new_finding_next_to_a_known_one_is_a_mismatch(self) -> None:
        assessment = self.assess(self.session({CASE_1: DROPPED, CASE_2: SWAPPED}))
        dispositions = [item.evaluation.disposition for item in assessment.sessions[0].checks]
        self.assertEqual(dispositions, [Disposition.KNOWN, Disposition.UNRESOLVED, None])
        self.assertResult(assessment, CiResult.MISMATCH, CiReason.UNRESOLVED_MISMATCH)

    def test_zero_judged_checks_remain_a_failure(self) -> None:
        unsupported = {
            check_id: CheckExecution(check, ExecutionStatus.UNSUPPORTED, UNSUPPORTED)
            for check_id, check in self.checks.items()
        }
        assessment = self.assess(self.session(unsupported))
        self.assertEqual(
            [outcome for _, outcome, _ in self.outcomes(assessment)],
            [DeclarationOutcome.MISSING_EVIDENCE, DeclarationOutcome.MISSING_EVIDENCE, DeclarationOutcome.OUT_OF_SCOPE],
        )
        self.assertResult(assessment, CiResult.FAILURE, CiReason.NO_JUDGED_CHECKS, CiReason.MISSING_EVIDENCE)
        # A known finding is judged, so a session of known findings only judges.
        only_known = self.assess(self.session({**unsupported, CASE_1: DROPPED}), known_defects=(A,))
        self.assertResult(only_known, CiResult.SUCCESS)

    def test_session_without_handshake(self) -> None:
        not_run = {
            check_id: CheckExecution(check, ExecutionStatus.NOT_RUN, detail="no handshake")
            for check_id, check in self.checks.items()
        }
        assessment = self.assess(self.session(not_run, implementation=None, status=SessionStatus.HANDSHAKE_FAILED))
        self.assertEqual({outcome for _, outcome, _ in self.outcomes(assessment)}, {DeclarationOutcome.OUT_OF_SCOPE})
        self.assertResult(
            assessment, CiResult.FAILURE, CiReason.SESSION_FAILED, CiReason.EXECUTION_ERROR, CiReason.NO_JUDGED_CHECKS
        )

    def test_each_session_matches_separately(self) -> None:
        assessment = self.assess(
            self.session({CASE_1: DROPPED}), self.session({CASE_1: DROPPED}, implementation=EARLIER)
        )
        self.assertEqual([match.outcome for match in assessment.sessions[0].declarations][::2], [
            DeclarationOutcome.MATCHED, DeclarationOutcome.OUT_OF_SCOPE
        ])
        self.assertEqual([match.outcome for match in assessment.sessions[1].declarations][::2], [
            DeclarationOutcome.OUT_OF_SCOPE, DeclarationOutcome.MATCHED
        ])
        self.assertResult(assessment, CiResult.SUCCESS)

    def test_without_declarations_every_finding_is_unresolved(self) -> None:
        session = self.session({CASE_1: DROPPED})
        assessment = self.assess(session, known_defects=())
        self.assertEqual(assessment.sessions[0].declarations, ())
        self.assertEqual(self.check(assessment, CASE_1).evaluation.disposition, Disposition.UNRESOLVED)
        self.assertResult(assessment, CiResult.MISMATCH, CiReason.UNRESOLVED_MISMATCH)
        # The report of version 1 records the same CI result.
        report = build_report(self.snapshot, SelectionPolicy(), self.selection, (session,))
        self.assertIsNone(report_error(report.document))
        self.assertEqual((report.result, report.reasons), (assessment.result, assessment.reasons))


if __name__ == "__main__":
    unittest.main()

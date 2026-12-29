# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Generic evaluation of observations against Corpus expectations.

The cases are synthetic cases of the `demo` domain with ordinary
expectations. The tests inject wrong or alternative observations; they
never change an expectation to provoke a result.
"""

from __future__ import annotations

import unittest
from typing import Any

from helpers import SnapshotCopy, demo_assertion

from opentlv_probe import (
    MISSING,
    Applicability,
    Case,
    Check,
    CheckExecution,
    Disposition,
    ExecutionStatus,
    ReasonMatch,
    Response,
    ResponseStatus,
    SupportDecision,
    Verdict,
    evaluate,
    load_snapshot,
)
from opentlv_probe.evaluation import DIFFERENCE_LIMIT, difference, reason_match

ACCEPT = {"outcome": "accept", "elements": [{"tag": "01", "value": "02"}]}
REJECT = {"outcome": "reject", "reason": "truncated.value"}
EMPTY = {"outcome": "accept", "elements": []}
APPLICABLE = SupportDecision(Applicability.APPLICABLE)


def alternatives(key: str, *results: dict[str, Any]) -> dict[str, Any]:
    assertion = demo_assertion(key)
    assertion["expect"] = {"one_of": list(results), "basis": "permitted-alternatives"}
    return assertion


def completed(check: Check, observation: dict[str, Any], **diagnostics: str) -> CheckExecution:
    record = {"type": "response", "id": "1", "status": "completed", "observation": observation, **diagnostics}
    response = Response(ResponseStatus.COMPLETED, observation=observation, record=record, **diagnostics)
    return CheckExecution(check, ExecutionStatus.COMPLETED, APPLICABLE, "1", response)


class EvaluationTestCase(unittest.TestCase):
    cases: dict[str, Case]

    @classmethod
    def setUpClass(cls) -> None:
        copy = SnapshotCopy(cls)
        copy.add_demo_domain()
        copy.write_demo_case(1, [demo_assertion("accept", result=ACCEPT)])
        copy.write_demo_case(2, [demo_assertion("reject", result=REJECT)])
        copy.write_demo_case(3, [alternatives("either", EMPTY, REJECT)])
        copy.write_demo_case(4, [alternatives("accepts", EMPTY, ACCEPT)])
        copy.write_demo_case(5, [demo_assertion("flag", result={"outcome": "accept", "flag": True, "count": 1})])
        snapshot = load_snapshot(copy.root)
        assert not snapshot.defects, snapshot.defects
        cls.cases = snapshot.cases

    def evaluate(self, serial: int, observation: dict[str, Any], **diagnostics: str) -> Any:
        case = self.cases[f"demo.flat.{serial:06d}"]
        (check,) = case.checks()
        return evaluate(case, completed(check, observation, **diagnostics))


class AcceptanceTest(EvaluationTestCase):
    def test_equal_acceptance_passes_whatever_the_member_order(self) -> None:
        evaluation = self.evaluate(1, {"elements": [{"value": "02", "tag": "01"}], "outcome": "accept"})
        self.assertEqual(evaluation.verdict, Verdict.PASS)
        self.assertIsNone(evaluation.reason_match)
        self.assertEqual(evaluation.differences, ())
        self.assertIsNone(evaluation.disposition)

    def test_different_acceptance_fails_with_its_differences(self) -> None:
        evaluation = self.evaluate(1, {"outcome": "accept", "elements": [{"tag": "01", "value": "03"}]})
        self.assertEqual(evaluation.verdict, Verdict.FAIL)
        self.assertEqual(evaluation.disposition, Disposition.UNRESOLVED)
        (found,) = evaluation.differences
        self.assertEqual(found.expected, 0)
        self.assertEqual([(c.pointer, c.expected, c.observed) for c in found.changes], [("/elements/0/value", "02", "03")])
        self.assertFalse(found.truncated)

    def test_missing_and_extra_items_and_members(self) -> None:
        evaluation = self.evaluate(1, {"outcome": "accept", "elements": [ACCEPT["elements"][0], {"tag": "05"}]})
        (change,) = evaluation.differences[0].changes
        self.assertEqual((change.pointer, change.expected, change.observed), ("/elements/1", MISSING, {"tag": "05"}))
        evaluation = self.evaluate(1, {"outcome": "accept"})
        (change,) = evaluation.differences[0].changes
        self.assertEqual((change.pointer, change.observed), ("/elements", MISSING))
        self.assertEqual(change.expected, ACCEPT["elements"])

    def test_booleans_never_equal_integers(self) -> None:
        self.assertEqual(self.evaluate(5, {"outcome": "accept", "flag": True, "count": 1}).verdict, Verdict.PASS)
        evaluation = self.evaluate(5, {"outcome": "accept", "flag": 1, "count": True})
        self.assertEqual(evaluation.verdict, Verdict.FAIL)
        self.assertEqual([c.pointer for c in evaluation.differences[0].changes], ["/count", "/flag"])

    def test_unexpected_acceptance_fails_without_a_reason_match(self) -> None:
        evaluation = self.evaluate(2, EMPTY)
        self.assertEqual(evaluation.verdict, Verdict.FAIL)
        self.assertIsNone(evaluation.reason_match)
        pointers = [change.pointer for change in evaluation.differences[0].changes]
        self.assertEqual(pointers, ["/elements", "/outcome", "/reason"])


class RejectionTest(EvaluationTestCase):
    def test_reason_matches_are_separate_from_the_verdict(self) -> None:
        for reason, match in (
            ("truncated.value", ReasonMatch.EXACT),
            ("truncated", ReasonMatch.ANCESTOR),
            ("truncated.header", ReasonMatch.MISMATCH),
            ("truncated.value.extra", ReasonMatch.MISMATCH),
            ("trunc", ReasonMatch.MISMATCH),
            ("unregistered", ReasonMatch.MISMATCH),
            (None, ReasonMatch.UNAVAILABLE),
        ):
            with self.subTest(reason=reason):
                observation = {"outcome": "reject"} if reason is None else {"outcome": "reject", "reason": reason}
                evaluation = self.evaluate(2, observation)
                self.assertEqual(evaluation.verdict, Verdict.PASS)
                self.assertEqual(evaluation.reason_match, match)
                self.assertEqual(evaluation.differences, ())
                self.assertIsNone(evaluation.disposition)

    def test_unexpected_rejection_fails_without_a_reason_match(self) -> None:
        evaluation = self.evaluate(1, REJECT)
        self.assertEqual(evaluation.verdict, Verdict.FAIL)
        self.assertIsNone(evaluation.reason_match)
        self.assertEqual(evaluation.disposition, Disposition.UNRESOLVED)

    def test_reason_match_function(self) -> None:
        self.assertEqual(reason_match("a.b", ["x", "a.b.c"]), ReasonMatch.ANCESTOR)
        self.assertEqual(reason_match("a.b.c", ["x", "a.b.c"]), ReasonMatch.EXACT)
        self.assertEqual(reason_match("a.bc", ["a.b"]), ReasonMatch.MISMATCH)


class AlternativesTest(EvaluationTestCase):
    def test_any_alternative_passes(self) -> None:
        self.assertEqual(self.evaluate(3, EMPTY).verdict, Verdict.PASS)
        self.assertEqual(self.evaluate(4, EMPTY).verdict, Verdict.PASS)
        self.assertEqual(self.evaluate(4, ACCEPT).verdict, Verdict.PASS)

    def test_rejection_alternative_passes_with_its_reason_match(self) -> None:
        evaluation = self.evaluate(3, {"outcome": "reject"})
        self.assertEqual((evaluation.verdict, evaluation.reason_match), (Verdict.PASS, ReasonMatch.UNAVAILABLE))
        evaluation = self.evaluate(3, {"outcome": "reject", "reason": "truncated"})
        self.assertEqual((evaluation.verdict, evaluation.reason_match), (Verdict.PASS, ReasonMatch.ANCESTOR))

    def test_no_alternative_matches(self) -> None:
        evaluation = self.evaluate(3, ACCEPT)
        self.assertEqual(evaluation.verdict, Verdict.FAIL)
        self.assertEqual([found.expected for found in evaluation.differences], [0, 1])
        self.assertEqual(self.evaluate(4, REJECT).verdict, Verdict.FAIL)


class DiagnosticsTest(EvaluationTestCase):
    def test_native_code_and_detail_never_affect_the_evaluation(self) -> None:
        for serial, observation in ((1, ACCEPT), (1, EMPTY), (2, REJECT), (2, {"outcome": "reject"})):
            with self.subTest(serial=serial, observation=observation):
                plain = self.evaluate(serial, observation)
                self.assertEqual(self.evaluate(serial, observation, native_code="E_OK", detail="fine"), plain)
                self.assertEqual(self.evaluate(serial, observation, native_code="truncated.value"), plain)


class NotJudgedTest(EvaluationTestCase):
    def test_statuses_without_an_observation(self) -> None:
        case = self.cases["demo.flat.000001"]
        (check,) = case.checks()
        expected = {
            ExecutionStatus.UNSUPPORTED: Verdict.UNSUPPORTED,
            ExecutionStatus.NOT_APPLICABLE: Verdict.NOT_APPLICABLE,
            ExecutionStatus.BAD_REQUEST: Verdict.ERROR,
            ExecutionStatus.PROTOCOL_ERROR: Verdict.ERROR,
            ExecutionStatus.CRASHED: Verdict.ERROR,
            ExecutionStatus.TIMEOUT: Verdict.ERROR,
            ExecutionStatus.RESOURCE_LIMIT: Verdict.ERROR,
            ExecutionStatus.HARNESS_ERROR: Verdict.ERROR,
            ExecutionStatus.NOT_RUN: Verdict.ERROR,
        }
        self.assertEqual(set(expected) | {ExecutionStatus.COMPLETED}, set(ExecutionStatus))
        for status, verdict in expected.items():
            with self.subTest(status=status):
                evaluation = evaluate(case, CheckExecution(check, status))
                self.assertEqual(evaluation.verdict, verdict)
                self.assertFalse(evaluation.verdict.judged)
                self.assertEqual((evaluation.reason_match, evaluation.differences, evaluation.disposition), (None, (), None))

    def test_unsupported_response_is_not_judged(self) -> None:
        case = self.cases["demo.flat.000001"]
        (check,) = case.checks()
        response = Response(ResponseStatus.UNSUPPORTED, cause="limit", limit="value-length")
        execution = CheckExecution(check, ExecutionStatus.UNSUPPORTED, APPLICABLE, "1", response)
        self.assertEqual(evaluate(case, execution).verdict, Verdict.UNSUPPORTED)

    def test_check_of_another_case_is_refused(self) -> None:
        (check,) = self.cases["demo.flat.000001"].checks()
        with self.assertRaises(ValueError):
            evaluate(self.cases["demo.flat.000002"], completed(check, ACCEPT))


class DifferenceTest(unittest.TestCase):
    def test_pointers_escape_member_names(self) -> None:
        (change,) = difference(0, {"a/b~c": 1}, {"a/b~c": 2}).changes
        self.assertEqual(change.pointer, "/a~1b~0c")

    def test_changes_are_bounded(self) -> None:
        found = difference(0, {"items": list(range(DIFFERENCE_LIMIT + 50))}, {"items": []})
        self.assertEqual(len(found.changes), DIFFERENCE_LIMIT)
        self.assertTrue(found.truncated)
        found = difference(0, {"items": list(range(DIFFERENCE_LIMIT))}, {"items": []})
        self.assertEqual(len(found.changes), DIFFERENCE_LIMIT)
        self.assertFalse(found.truncated)

    def test_type_changes_are_one_change(self) -> None:
        (change,) = difference(0, {"value": [1]}, {"value": {"0": 1}}).changes
        self.assertEqual((change.pointer, change.expected, change.observed), ("/value", [1], {"0": 1}))


if __name__ == "__main__":
    unittest.main()

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The offline comparison of reports and its artifact, as `docs/report-comparison.md` specifies them.

The reports come from the installed command and the stub adapter on the
synthetic snapshot of the reference runs. Where no run gives the evidence
that a test needs, the test changes a copy of a report, which the offline
reader must still accept.
"""

from __future__ import annotations

import copy
import itertools
import json
import subprocess
import sys
import unittest
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator
from reference_runs import (
    DEPRECATED,
    ELEMENT,
    EMPTY,
    INVALID,
    MISMATCHES,
    OTHER_ELEMENT,
    SCENARIOS,
    Capture,
    Scenario,
    case_id,
    check_id,
)
from test_inspect import OFFLINE

from opentlv_probe import canonicalize
from opentlv_probe.compare import (
    COMPARISON_SCHEMA,
    ComparisonInput,
    ComparisonReason,
    ComparisonResult,
    NotComparable,
    Refusal,
    compare_baseline,
    compare_peers,
    comparison_error,
    comparison_text,
)
from opentlv_probe.reader import read_report
from opentlv_probe.reporting import check_counts, combination

VERSION_3 = ("--report-version", "5")
FIRST, SECOND, THIRD, ALTERNATIVE = check_id(1, "first"), check_id(2), check_id(3), check_id(7)
TRUNCATED: dict[str, Any] = {"outcome": "reject", "reason": "truncated"}
OTHER_REASON: dict[str, Any] = {"outcome": "reject", "reason": "other"}

NAMES = (
    "success-v1", "success-v2", "mismatch-v1", "known-defects-v2", "stale-declaration-v2", "zero-judged-v1",
    "zero-judged-v2", "empty-selection", "unsupported-responses", "start-failed", "bad-request",
    "crash-after-mismatch-v1", "unusable-collection",
)
RUNS = [scenario for scenario in SCENARIOS if scenario.name in NAMES] + [
    Scenario("success-v3", 0, options=VERSION_3),
    Scenario("mismatch-v3", 3, options=VERSION_3, answers=MISMATCHES),
    Scenario("alternative", 0, answers={ALTERNATIVE: ELEMENT}),
    Scenario("ancestor", 0, answers={THIRD: TRUNCATED}),
    Scenario("wrong-reason", 0, answers={THIRD: OTHER_REASON}),
    Scenario("other-rejection", 3, answers=MISMATCHES | {FIRST: OTHER_REASON}),
    Scenario("known-2", 0, cases=(2,), answers=MISMATCHES, declarations={SECOND: {}}),
    Scenario("cases-1-2", 0, cases=(1, 2)),
    Scenario("cases-1-2-3", 0, cases=(1, 2, 3)),
    Scenario("cases-3-4-5", 0, cases=(3, 4, 5)),
    Scenario("deprecated", 0, options=("--include-deprecated",), answers={check_id(DEPRECATED): EMPTY}),
]
SWAPPED = {
    "regression": "improvement",
    "support-lost": "support-gained",
    "more-specific": "less-specific",
    "now-known": "no-longer-known",
}
SWAPPED |= {second: first for first, second in SWAPPED.items()}


def encode(document: Any) -> bytes:
    return json.dumps(document, ensure_ascii=False).encode("utf-8")


def checks(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [check for implementation in document["implementations"] for check in implementation["checks"]]


class CompareTestCase(unittest.TestCase):
    maxDiff = None
    data: dict[str, bytes]

    @classmethod
    def prepare(cls) -> None:
        capture = Capture(cls)
        with ThreadPoolExecutor(max_workers=4) as pool:
            for scenario, record in zip(RUNS, pool.map(capture.run, RUNS), strict=True):
                assert record["exit_code"] == scenario.code, (scenario.name, record["exit_code"])
        cls.data = {run.name: (capture.directory / "cli" / run.name / "report.json").read_bytes() for run in RUNS}

        def platform(document: dict[str, Any]) -> None:
            document["reproduction"]["platform"] = "other"

        def redefined(document: dict[str, Any]) -> None:
            for check in checks(document):
                if check["case_id"] == case_id(2):
                    check["digest"] = "sha256:" + "0" * 64

        for name, change in (("platform", platform), ("redefined", redefined)):
            cls.data[name] = cls.changed("success-v1", change)

    @classmethod
    def changed(cls, name: str, change: Callable[[dict[str, Any]], None]) -> bytes:
        """Return a changed copy of a report, which must still be valid."""
        document = json.loads(cls.data[name])
        change(document)
        for session in document["implementations"]:
            groups = []
            for key, records in itertools.groupby(sorted(session["checks"], key=combination), combination):
                group_checks = list(records)
                groups.append({"standard": group_checks[0]["standard"], "request": group_checks[0]["request"],
                               "counts": check_counts(group_checks)})
            session["groups"] = groups
            session["not_judged"] = [{"standard": group["standard"], "request": group["request"]}
                                     for group in groups if not group["counts"]["judged"]]
        data = encode(document)
        assert not read_report(data).diagnostics, read_report(data).diagnostics
        return data

    def input(self, source: str | bytes, path: str | None = None) -> ComparisonInput:
        data = self.data[source] if isinstance(source, str) else source
        name = source if isinstance(source, str) else "changed"
        return ComparisonInput(path or f"{name}.json", read_report(data))

    def peers(self, *sources: str | bytes) -> dict[str, Any]:
        return self.checked(compare_peers([self.input(source) for source in sources]))

    def baseline(self, first: str | bytes, second: str | bytes) -> dict[str, Any]:
        return self.checked(compare_baseline(self.input(first), self.input(second)))

    def checked(self, document: dict[str, Any]) -> dict[str, Any]:
        self.assertIsNone(comparison_error(document))
        return document

    def entry(self, document: dict[str, Any], check: str) -> dict[str, Any]:
        (found,) = [entry for entry in document["entries"] if entry["check_id"] == check]
        return found

    def assert_result(self, document: dict[str, Any], result: str, *reasons: str) -> None:
        self.assertEqual(document["result"], {"result": result, "reasons": list(reasons)})


def setUpModule() -> None:
    # Every class reads the same reports, which no test changes.
    unittest.addModuleCleanup(CompareTestCase.doClassCleanups)
    CompareTestCase.prepare()


class SpecifiedExamplesTest(CompareTestCase):
    """The tables of the section Examples."""

    def test_single_checks(self) -> None:
        for first, second, check, *expected in (
            ("success-v1", "alternative", ALTERNATIVE, "all-pass", "different", None, "unchanged", None),
            ("success-v1", "ancestor", THIRD, "all-pass", "reason-only", "different", "unchanged", "less-specific"),
            ("mismatch-v1", "mismatch-v3", SECOND, "all-fail", "identical", None, "unchanged", None),
            ("mismatch-v1", "other-rejection", FIRST, "all-fail", "reason-only", None, "unchanged", None),
            ("success-v1", "mismatch-v1", SECOND, "mixed", "different", None, "regression", None),
        ):
            with self.subTest(first=first, second=second):
                entry = self.entry(self.baseline(first, second), check)
                shared, change = entry["shared"], entry["change"]
                found = [shared["verdict"], shared["observation"], shared["reason_match"]]
                self.assertEqual([*found, change["change"], change["reason_match"]], expected)

    def test_two_runs(self) -> None:
        for first, second, shared, result, reasons, changes in (
            ("success-v1", "platform", 8, "equal", "", {"unchanged": 8, "not_judged": 2}),
            ("success-v1", "success-v3", 8, "equal", "", {"unchanged": 8, "not_judged": 2}),
            (
                "success-v1", "mismatch-v1", 8, "different", "verdict-differs observation-differs ci-differs",
                {"regression": 4, "unchanged": 4, "not_judged": 2},
            ),
            (
                "mismatch-v1", "known-defects-v2", 8, "different", "disposition-differs ci-differs",
                {"unchanged": 8, "not_judged": 2},
            ),
            (
                "success-v1", "redefined", 7, "incomplete", "definition-changed",
                {"unchanged": 7, "not_judged": 2, "incomparable": 2},
            ),
            (
                "cases-1-2-3", "crash-after-mismatch-v1", 1, "different",
                "session-incomplete execution-error verdict-differs observation-differs ci-differs",
                {"regression": 1, "incomparable": 3},
            ),
            (
                "cases-1-2", "unsupported-responses", 0, "no-evidence",
                "no-shared-judged-checks support-differs ci-differs", {"support_lost": 3},
            ),
            (
                "known-2", "stale-declaration-v2", 1, "different", "verdict-differs observation-differs ci-differs",
                {"improvement": 1},
            ),
            (
                "zero-judged-v1", "zero-judged-v2", 0, "no-evidence", "no-shared-judged-checks ci-differs",
                {"not_judged": 2},
            ),
            (
                "success-v1", "unusable-collection", 0, "no-evidence",
                "no-shared-judged-checks session-incomplete check-missing ci-differs", {"incomparable": 10},
            ),
        ):
            with self.subTest(first=first, second=second):
                document = self.baseline(first, second)
                self.assert_result(document, result, *reasons.split())
                self.assertEqual(document["totals"]["shared_judged"], shared)
                counted = {name: number for name, number in document["totals"]["changes"]["change"].items() if number}
                self.assertEqual(counted, changes)
        known = self.baseline("mismatch-v1", "known-defects-v2")
        self.assertEqual(known["totals"]["changes"]["disposition"], {"now_known": 4, "no_longer_known": 0})

    def test_partial_overlap(self) -> None:
        document = self.peers("cases-1-2-3", "cases-3-4-5")
        self.assert_result(document, "incomplete", "check-missing")
        members = ("selected", "common", "partial", "judged", "shared_judged", "judged_not_common")
        found = {run["report"]["path"]: [run["coverage"][name] for name in members] for run in document["runs"]}
        self.assertEqual(found, {"cases-1-2-3.json": [4, 1, 3, 4, 1, 3], "cases-3-4-5.json": [3, 1, 2, 3, 1, 2]})
        states = Counter(run.get("reason") for entry in document["entries"] for run in entry["runs"])
        self.assertEqual(states["case-not-named"], 5)

    def test_no_shared_check_is_never_agreement(self) -> None:
        document = self.peers("cases-1-2", "cases-3-4-5")
        self.assert_result(document, "no-evidence", "no-shared-judged-checks", "check-missing")
        self.assertEqual([run["ci"]["result"] for run in document["runs"]], ["success", "success"])
        # Both runs are the same and complete, but nothing was judged.
        self.assert_result(self.peers("zero-judged-v1", "zero-judged-v1"), "no-evidence", "no-shared-judged-checks")


class SymmetryTest(CompareTestCase):
    def test_the_order_of_peers_has_no_effect(self) -> None:
        # Another test validates the artifact of every pair.
        inputs = [self.input(name) for name in self.data]
        for pair in itertools.combinations_with_replacement(inputs, 2):
            with self.subTest([item.path for item in pair]):
                self.assertEqual(json.dumps(compare_peers(pair)), json.dumps(compare_peers(pair[::-1])))
        names = ("success-v1", "mismatch-v3", "alternative", "unusable-collection", "redefined")
        for three in itertools.combinations(names, 3):
            texts = {comparison_text(self.peers(*order)) for order in itertools.permutations(three)}
            self.assertEqual(len(texts), 1, three)

    def test_the_direction_exchanges_only_the_changes(self) -> None:
        inputs = [self.input(name) for name in self.data]
        for first, second in itertools.combinations(inputs, 2):
            with self.subTest(first=first.path, second=second.path):
                # The artifact shares records with the reports, which must not change.
                forward = copy.deepcopy(self.checked(compare_baseline(first, second)))
                backward = copy.deepcopy(compare_baseline(second, first))
                self.assertEqual(forward["result"], backward["result"])
                self.assertEqual([run.pop("role") for run in forward["runs"]], ["baseline", "candidate"])
                self.assertEqual([run.pop("role") for run in backward["runs"]], ["baseline", "candidate"])
                self.assertEqual(forward["runs"], backward["runs"][::-1])
                for old, new in zip(forward["entries"], backward["entries"], strict=True):
                    change = {name: SWAPPED.get(value, value) for name, value in new.pop("change").items()}
                    self.assertEqual(old.pop("change"), change)
                    self.assertEqual(old.pop("runs"), new.pop("runs")[::-1])
                    # Two runs are in one group or in two, whatever their order.
                    self.assertEqual(old, new)

    def test_a_baseline_comparison_contains_the_peer_comparison(self) -> None:
        peers, baseline = self.peers("success-v1", "mismatch-v1"), self.baseline("success-v1", "mismatch-v1")
        self.assertEqual(peers["result"], baseline["result"])
        del baseline["totals"]["changes"]
        self.assertEqual(peers["totals"], baseline["totals"])

    def test_peers_have_no_direction(self) -> None:
        text = comparison_text(self.peers("success-v1", "mismatch-v1"))
        for word in ("role", "baseline", "candidate", "change", "regression", "improvement", "gained", "lost"):
            self.assertNotIn(f'"{word}"', text)

    def test_the_order_of_the_peers(self) -> None:
        def identity(**members: str) -> Callable[[dict[str, Any]], None]:
            def change(document: dict[str, Any]) -> None:
                (session,) = document["implementations"]
                session["implementation"] = {"name": "b", "version": "1"} | members
                session["handshake"]["implementation"] = session["implementation"]

            return change

        expected = [
            {"name": "B", "version": "2"},
            {"name": "a", "version": "10"},
            {"name": "a", "version": "9"},
            {"name": "a", "version": "9", "revision": "1"},
        ]
        sources = [self.changed("cases-1-2", identity(**members)) for members in reversed(expected)]
        document = self.peers("start-failed", *sources)
        self.assertEqual([run["implementation"] for run in document["runs"]], [*expected, None])

    def test_equal_reports_are_separate_runs(self) -> None:
        report = self.input("success-v1").report
        first, second = ComparisonInput("a.json", report), ComparisonInput("b.json", report)
        document = compare_peers([second, first])
        self.assertEqual([run["report"]["path"] for run in document["runs"]], ["a.json", "b.json"])
        self.assert_result(document, "equal")


class EvidenceTest(CompareTestCase):
    def test_the_counts_agree_with_the_source_reports(self) -> None:
        for pair in itertools.combinations(self.data, 2):
            with self.subTest(pair):
                document = self.peers(*pair)
                sources = {f"{name}.json": json.loads(self.data[name]) for name in pair}
                for index, run in enumerate(document["runs"]):
                    source, coverage = sources[run["report"]["path"]], run["coverage"]
                    counts = source["implementations"][0]["counts"] if source["implementations"] else None
                    self.assertEqual(run["counts"], counts)
                    self.assertEqual(coverage["selected"], len(checks(source)))
                    names = ("common", "definition_changed", "definition_conflict", "partial")
                    self.assertEqual(coverage["selected"], sum(coverage[name] for name in names))
                    names = ("shared_judged", "judged_not_by_all", "judged_not_common")
                    self.assertEqual(coverage["judged"], (counts or {"judged": 0})["judged"])
                    self.assertEqual(coverage["judged"], sum(coverage[name] for name in names))
                    self.assertEqual(coverage["shared_judged"], document["totals"]["shared_judged"])
                    # Every check of the source is in one entry, which points to it.
                    found = [entry["runs"][index] for entry in document["entries"]]
                    pointers = [record["pointer"] for record in found if record["state"] == "present"]
                    self.assertEqual(
                        pointers, [f"/implementations/0/checks/{number}" for number in range(len(checks(source)))]
                    )

    def test_the_records_of_a_check_are_those_of_the_report(self) -> None:
        document = self.baseline("success-v1", "mismatch-v1")
        for index, name in enumerate(("success-v1", "mismatch-v1")):
            source = checks(json.loads(self.data[name]))
            for entry, check in zip(document["entries"], source, strict=True):
                record = entry["runs"][index]
                self.assertEqual((entry["check_id"], entry["digest"]), (check["check_id"], check["digest"]))
                self.assertEqual(record["lifecycle"], check["state"])
                self.assertEqual(record["execution"], check["execution"]["status"])
                for member in ("verdict", "reason_match", "disposition"):
                    self.assertEqual(record[member], check[member])
                differs = entry["shared"] is not None and entry["shared"]["observation"] != "identical"
                self.assertEqual("observation" in record, differs)
                if differs:
                    self.assertEqual(record["observation"], check["response"]["observation"])

    def test_a_changed_definition_is_not_compared(self) -> None:
        document = self.baseline("success-v1", "redefined")
        found = [entry for entry in document["entries"] if entry["check_id"] == SECOND]
        self.assertEqual([entry["matching"] for entry in found], ["definition-changed"] * 2)
        self.assertEqual([entry["change"]["cause"] for entry in found], ["definition-changed"] * 2)
        self.assertEqual([entry["shared"] for entry in found], [None, None])
        self.assertEqual(found[0]["runs"][0], {"state": "other-definition"})
        self.assertEqual(found[1]["runs"][1], {"state": "other-definition"})

    def test_conflicting_definitions_are_excluded_for_every_run(self) -> None:
        def request(document: dict[str, Any]) -> None:
            checks(document)[-1]["request"]["view"] = "other"

        document = self.peers("success-v1", "alternative", self.changed("success-v1", request))
        entry = document["entries"][-1]
        self.assertEqual((entry["matching"], entry["conflicts"]), ("definition-conflict", ["request"]))
        self.assertEqual({run["state"] for run in entry["runs"]}, {"present"})
        self.assertIsNone(entry["support"])
        self.assertIn("definition-conflict", document["result"]["reasons"])
        # A conflict takes precedence over a run without the check.
        document = self.peers("success-v1", "cases-1-2", self.changed("success-v1", request))
        self.assertEqual(document["entries"][-1]["matching"], "definition-conflict")

    def test_conflicting_rule_sets_prevent_agreement(self) -> None:
        def standard(document: dict[str, Any]) -> None:
            (session,) = document["implementations"]
            for item in (*session["checks"], *session["groups"], *session["not_judged"]):
                item["standard"]["rules"] = "other"

        changed = self.changed("success-v3", standard)
        self.assert_result(self.peers("success-v1", changed), "no-evidence", "no-shared-judged-checks", "definition-conflict")
        document = self.peers("success-v3", changed)
        self.assertEqual({tuple(entry["conflicts"]) for entry in document["entries"]}, {("standard",)})
        self.assert_result(document, "no-evidence", "no-shared-judged-checks", "definition-conflict")

    def test_why_a_check_is_missing(self) -> None:
        def focused(document: dict[str, Any]) -> None:
            # As the report of a focused replay, which has one of the two assertions of the case.
            (session,) = document["implementations"]
            del session["checks"][0]
            document["selection"]["checks"] = 2
            for name in ("selected", "attempted", "judged", "pass"):
                session["counts"][name] -= 1

        def renamed(document: dict[str, Any]) -> None:
            (check,) = [check for check in checks(document) if check["case_id"] == case_id(2)]
            check |= {"check_id": f"{case_id(2)}/other", "key": "other", "digest": "sha256:" + "0" * 64}

        def without(document: dict[str, Any]) -> None:
            document["selection"]["excluded"] = []

        def missing(source: str | bytes, other: str | bytes, check: str) -> tuple[str, str | None]:
            record = self.entry(self.baseline(other, source), check)["runs"][1]
            self.assertEqual(record["state"], "missing")
            return record["reason"], record["exclusion"]

        retired = check_id(DEPRECATED)
        self.assertEqual(missing("unusable-collection", "success-v1", SECOND), ("collection-unusable", None))
        self.assertEqual(missing("success-v1", "deprecated", retired), ("case-excluded", "deprecated"))
        self.assertEqual(missing("cases-1-2", "success-v1", THIRD), ("case-not-named", None))
        self.assertEqual(missing(self.changed("success-v1", renamed), "success-v1", SECOND), ("case-changed", None))
        self.assertEqual(missing(self.changed("cases-1-2", focused), "success-v1", FIRST), ("assertion-left-out", None))
        self.assertEqual(
            missing(self.changed("success-v1", without), "deprecated", retired), ("not-recorded", None)
        )

    def test_an_invalidated_case_is_not_shared(self) -> None:
        def older(document: dict[str, Any]) -> None:
            # A run before the case was invalidated.
            (session,) = document["implementations"]
            check = copy.deepcopy(session["checks"][-1])
            check |= {"check_id": check_id(INVALID), "case_id": case_id(INVALID), "digest": "sha256:" + "1" * 64}
            session["checks"].append(check)
            document["selection"]["checks"] += 1
            excluded = document["selection"]["excluded"]
            document["selection"]["excluded"] = [item for item in excluded if item["case_id"] != case_id(INVALID)]
            for name in ("selected", check["verdict"]):
                session["counts"][name] += 1

        entry = self.baseline(self.changed("success-v1", older), "success-v1")["entries"][-1]
        self.assertEqual((entry["check_id"], entry["matching"]), (check_id(INVALID), "partial"))
        self.assertEqual(entry["runs"][1], {"state": "missing", "reason": "case-excluded", "exclusion": "invalid"})

    def test_a_deprecated_check_is_compared_with_an_active_one(self) -> None:
        def active(document: dict[str, Any]) -> None:
            for check in checks(document):
                check["state"] = "active"

        document = self.baseline(self.changed("deprecated", active), "deprecated")
        self.assert_result(document, "equal")
        entry = self.entry(document, check_id(DEPRECATED))
        self.assertEqual([run["lifecycle"] for run in entry["runs"]], ["active", "deprecated"])


class DifferenceTest(CompareTestCase):
    def test_an_error_is_no_change_of_support_or_verdict(self) -> None:
        document = self.baseline("cases-1-2-3", "bad-request")
        entry = self.entry(document, SECOND)
        self.assertEqual((entry["matching"], entry["support"], entry["shared"]), ("common", "undetermined", None))
        self.assertEqual(entry["change"]["change"], "incomparable")
        self.assertEqual(entry["change"]["cause"], "execution-error")
        self.assertNotIn("support-differs", document["result"]["reasons"])
        # Two other runs still show different support.
        document = self.peers("cases-1-2", "unsupported-responses", "crash-after-mismatch-v1")
        self.assertEqual(self.entry(document, SECOND)["support"], "different")

    def test_lost_support_is_no_improvement(self) -> None:
        document = self.baseline("mismatch-v1", "unsupported-responses")
        entry = self.entry(document, SECOND)
        self.assertEqual(entry["runs"][0]["verdict"], "fail")
        self.assertEqual(entry["change"]["change"], "support-lost")
        self.assertEqual(
            entry["runs"][1]["unsupported"],
            {"cause": "configuration", "limit": None, "undeclared_limit": False, "support_conflict": True},
        )
        entry = self.entry(self.baseline("unsupported-responses", "mismatch-v1"), SECOND)
        self.assertEqual((entry["change"]["change"], entry["runs"][1]["verdict"]), ("support-gained", "fail"))

    def test_a_support_decision_of_probe_has_no_cause(self) -> None:
        entry = self.entry(self.peers("success-v1", "success-v3"), check_id(9))
        self.assertEqual(
            entry["runs"][0]["unsupported"],
            {"cause": None, "limit": None, "undeclared_limit": False, "support_conflict": False},
        )
        self.assertEqual((entry["support"], entry["shared"]), ("same", None))

    def test_reason_matches(self) -> None:
        for first, second, change in (
            ("ancestor", "success-v1", "more-specific"),
            ("success-v1", "wrong-reason", "changed"),
            ("wrong-reason", "ancestor", "changed"),
        ):
            with self.subTest(first=first, second=second):
                entry = self.entry(self.baseline(first, second), THIRD)
                self.assertEqual((entry["change"]["change"], entry["change"]["reason_match"]), ("unchanged", change))

    def test_groups_name_no_majority(self) -> None:
        document = self.peers("success-v1", "success-v3", "mismatch-v1", "mismatch-v3", "alternative")
        shared = self.entry(document, ALTERNATIVE)["shared"]
        self.assertEqual((shared["verdict"], shared["observation"]), ("mixed", "different"))
        self.assertEqual(sorted(len(group) for group in shared["groups"]), [1, 2, 2])
        self.assertEqual(shared["groups"], sorted(shared["groups"]))
        for group in shared["groups"]:
            records = [self.entry(document, ALTERNATIVE)["runs"][index] for index in group]
            self.assertEqual(len({canonicalize(record["observation"]) for record in records}), 1)

    def test_information_that_a_version_does_not_record(self) -> None:
        runs = self.baseline("success-v1", "success-v2")["runs"]
        self.assertEqual(runs[0]["counts"]["known"], 0)
        self.assertEqual(runs[1]["counts"]["known"], 0)
        self.assertIsNone(runs[0]["known_defects_sha256"])
        self.assertIsNotNone(runs[1]["known_defects_sha256"])
        # A document without declarations changes neither the evidence nor the CI result.
        self.assert_result(self.peers("success-v1", "success-v2"), "equal")


class InputTest(CompareTestCase):
    def refused(self, refusal: Refusal, index: int, *sources: str | bytes) -> None:
        with self.assertRaises(NotComparable) as caught:
            compare_peers([self.input(source) for source in sources])
        self.assertEqual((caught.exception.refusal, caught.exception.index), (refusal, index))

    def document(self, change: Callable[[dict[str, Any]], None]) -> bytes:
        document = json.loads(self.data["cases-1-2"])
        change(document)
        return encode(document)

    def test_inputs_that_cannot_be_compared(self) -> None:
        def duplicate(document: dict[str, Any]) -> None:
            (session,) = document["implementations"]
            session["checks"].insert(1, session["checks"][0])

        def version(document: dict[str, Any]) -> None:
            document["schema"] = "urn:opentlv:probe:schema:report:1"

        def sessions(document: dict[str, Any]) -> None:
            document["implementations"] *= 2

        def example(document: dict[str, Any]) -> None:
            document["corpus"] |= {"collection": "example", "conformance_evidence": False}

        self.refused(Refusal.INVALID, 0, b"{}", "success-v1")
        self.refused(Refusal.INVALID, 1, "success-v1", self.document(duplicate))
        self.refused(Refusal.UNSUPPORTED, 1, "success-v1", self.document(version))
        self.assertEqual(read_report(self.document(sessions)).diagnostics, ())
        self.refused(Refusal.SESSIONS, 2, "success-v1", "success-v3", self.document(sessions))
        self.assertEqual(read_report(self.document(example)).diagnostics, ())
        self.refused(Refusal.COLLECTIONS, 1, "success-v1", self.document(example))
        self.assert_result(self.peers(self.document(example), self.document(example)), "equal")

    def test_one_report_is_no_comparison(self) -> None:
        with self.assertRaises(ValueError):
            compare_peers([self.input("success-v1")])

    def test_a_comparison_only_reads(self) -> None:
        inputs = [self.input("success-v1"), self.input("mismatch-v1")]
        before = copy.deepcopy([item.report.document for item in inputs])
        comparison_text(compare_peers(inputs))
        comparison_text(compare_baseline(*inputs))
        self.assertEqual([item.report.document for item in inputs], before)

    def test_recorded_commands_and_paths_are_left_out(self) -> None:
        document = json.loads(self.data["success-v1"])
        text = comparison_text(self.peers("success-v1", "mismatch-v1"))
        for value in (
            document["corpus"]["root"],
            document["reproduction"]["command"][-1],
            document["implementations"][0]["command"]["program"],
        ):
            self.assertNotIn(json.dumps(value, ensure_ascii=False), text)

    def test_text_of_the_reports_is_data(self) -> None:
        name = "</script>\u202e `|` é"

        def identity(document: dict[str, Any]) -> None:
            (session,) = document["implementations"]
            session["implementation"]["name"] = session["handshake"]["implementation"]["name"] = name

        text = comparison_text(self.peers("success-v1", self.changed("success-v1", identity)))
        self.assertIn(name, [run["implementation"]["name"] for run in json.loads(text)["runs"]])


class ArtifactTest(CompareTestCase):
    def test_the_published_schema(self) -> None:
        directory = files("opentlv_probe") / "comparison" / "schemas"
        self.assertEqual([item.name for item in directory.iterdir()], ["comparison-1.schema.json"])
        schema = json.loads((directory / "comparison-1.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        self.assertEqual(schema["$id"], COMPARISON_SCHEMA)
        reasons = schema["properties"]["result"]["properties"]["reasons"]["items"]["enum"]
        self.assertEqual(reasons, [reason.value for reason in ComparisonReason])
        results = schema["properties"]["result"]["properties"]["result"]["enum"]
        self.assertEqual(results, [result.value for result in ComparisonResult])

    def test_the_order_of_members_in_a_report_has_no_effect_on_the_comparison(self) -> None:
        reordered = json.dumps(json.loads(self.data["mismatch-v1"]), sort_keys=True).encode()
        document = self.peers("mismatch-v1", reordered)
        self.assert_result(document, "equal")

    def test_another_process_writes_the_same_bytes(self) -> None:
        code = OFFLINE.removesuffix("raise SystemExit(main())\n") + (
            "import json\n"
            "from opentlv_probe.compare import ComparisonInput, compare_peers, comparison_text\n"
            "from opentlv_probe.reader import read_report
from opentlv_probe.reporting import check_counts, combination\n"
            "reports = json.loads(sys.stdin.buffer.read())\n"
            "inputs = [ComparisonInput(name, read_report(text.encode('utf-8'))) for name, text in reports]\n"
            "sys.stdout.buffer.write(comparison_text(compare_peers(inputs)).encode('utf-8'))\n"
        )
        names = ("mismatch-v1", "success-v3", "known-defects-v2")
        reports = [[f"{name}.json", self.data[name].decode("utf-8")] for name in names]
        result = subprocess.run(
            [sys.executable, "-c", code], input=encode(reports), capture_output=True, timeout=60, check=False
        )
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout, comparison_text(self.peers(*reversed(names))).encode("utf-8"))

    def test_a_path_that_is_no_unicode_text(self) -> None:
        inputs = [self.input("success-v1"), self.input("success-v1", "\udcff.json")]
        with self.assertRaises(ValueError):
            comparison_text(compare_peers(inputs))

    def test_the_schema_refuses_contradictions(self) -> None:
        valid = self.baseline("success-v1", "mismatch-v1")

        def member(document: dict[str, Any]) -> None:
            document["time"] = "now"

        def peer(document: dict[str, Any]) -> None:
            document["mode"] = "peer"

        def role(document: dict[str, Any]) -> None:
            document["runs"].reverse()

        def result(document: dict[str, Any]) -> None:
            document["result"]["result"] = "equal"

        def cause(document: dict[str, Any]) -> None:
            document["entries"][0]["change"]["cause"] = "check-missing"

        def disposition(document: dict[str, Any]) -> None:
            document["entries"][0]["runs"][1]["disposition"] = None

        def session(document: dict[str, Any]) -> None:
            document["runs"][0]["session"] = None

        def matching(document: dict[str, Any]) -> None:
            document["entries"][0]["matching"] = "partial"

        for change in (member, peer, role, result, cause, disposition, session, matching):
            with self.subTest(change.__name__):
                document = copy.deepcopy(valid)
                change(document)
                self.assertFalse(self.schema_accepts(document))
                self.assertIsNotNone(comparison_error(document))

    def schema_accepts(self, document: dict[str, Any]) -> bool:
        path = files("opentlv_probe") / "comparison" / "schemas" / "comparison-1.schema.json"
        return Draft202012Validator(json.loads(path.read_text(encoding="utf-8"))).is_valid(document)

    def test_conclusions_must_follow_from_the_records(self) -> None:
        valid = self.peers("success-v1", "mismatch-v1", "cases-1-2")
        number = next(i for i, entry in enumerate(valid["entries"]) if entry["check_id"] == SECOND)
        entry = f"/entries/{number}"

        def order(document: dict[str, Any]) -> None:
            document["runs"].reverse()

        def entries(document: dict[str, Any]) -> None:
            document["entries"].reverse()

        def records(document: dict[str, Any]) -> None:
            document["entries"][number]["runs"].pop()

        def state(document: dict[str, Any]) -> None:
            document["entries"][-1]["runs"] = [
                {"state": "other-definition"} if run["state"] == "missing" else run
                for run in document["entries"][-1]["runs"]
            ]

        def observation(document: dict[str, Any]) -> None:
            del document["entries"][number]["runs"][0]["observation"]

        def equal(document: dict[str, Any]) -> None:
            for run in document["entries"][number]["runs"]:
                run["observation"] = OTHER_ELEMENT

        def verdict(document: dict[str, Any]) -> None:
            document["entries"][number]["shared"]["verdict"] = "all-pass"

        def evaluation(document: dict[str, Any]) -> None:
            for run in document["entries"][number]["runs"]:
                run.pop("observation")
            document["entries"][number]["shared"] |= {"observation": "identical", "groups": [[0, 1, 2]]}

        def coverage(document: dict[str, Any]) -> None:
            document["runs"][0]["coverage"]["partial"] += 1

        def counts(document: dict[str, Any]) -> None:
            document["runs"][0]["counts"]["pass"] += 1

        def totals(document: dict[str, Any]) -> None:
            document["totals"]["verdict"]["mixed"] = 0

        def reasons(document: dict[str, Any]) -> None:
            document["result"]["reasons"].remove("check-missing")

        def collection(document: dict[str, Any]) -> None:
            document["runs"][0]["corpus"] |= {"collection": "example", "conformance_evidence": False}

        for change, path in (
            (order, "/runs: "),
            (entries, "/entries: "),
            (records, "/entries: "),
            (state, f"/entries/{len(valid['entries']) - 1}/runs/"),
            (observation, f"{entry}/runs: "),
            (equal, f"{entry}/shared/observation: "),
            (verdict, f"{entry}/shared/verdict: "),
            (evaluation, f"{entry}/shared/groups: "),
            (coverage, "/runs/0/coverage/partial: "),
            (counts, "/runs/0/counts: "),
            (totals, "/totals/verdict/mixed: "),
            (reasons, "/result/reasons: "),
            (collection, "/runs: "),
        ):
            with self.subTest(change.__name__):
                document = copy.deepcopy(valid)
                change(document)
                error = comparison_error(document)
                self.assertTrue(error is not None and error.startswith(path), error)
                self.assertTrue(self.schema_accepts(document))
                with self.assertRaises(ValueError):
                    comparison_text(document)


if __name__ == "__main__":
    unittest.main()

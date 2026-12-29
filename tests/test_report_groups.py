# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Report version 3: the results of each edition, rule set, and request.

The synthetic snapshot has two editions of one domain. Edition 2 has three
requests, and the stub adapter declares a different part of them in each
run. The runs use the command line and the stub as a real child process.
"""

from __future__ import annotations

import copy
import json
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any

from helpers import DEMO_REF, REGISTRY, SEQUENCE, SnapshotCopy, demo_assertion, demo_case
from stub_adapter import HANDSHAKE as STUB_HANDSHAKE
from test_reader import encode
from test_run import KNOWN_DEFECTS_1, REVIEW, STUB_IMPLEMENTATION, RunTestCase

from opentlv_probe import (
    GROUPED_REPORT_SCHEMA,
    SelectionPolicy,
    build_report,
    load_snapshot,
    report_error,
    select,
)
from opentlv_probe.reader import read_report

DEMO_REF_2 = "urn:opentlv:corpus:standard:search"
DEMO_SCHEMA_2 = "urn:opentlv:corpus:schema:search"
FIND = [{"operation": "find", "strictness": "strict", "view": view} for view in ("first", "last", "any")]
FIND_FIRST, FIND_LAST, FIND_ANY = FIND
EMPTY = {"outcome": "accept", "elements": []}
"""The default observation of the stub."""
OTHER = {"outcome": "accept", "elements": [{"tag": "01", "value": ""}]}
VERSION_3 = ("--report-version", "5")
S = "/implementations/0"


def add_editions(snapshot: SnapshotCopy) -> None:
    """Add two checks of edition 1 and, for each of the three requests of edition 2, two checks."""
    snapshot.add_demo_domain()
    registry = snapshot.read(REGISTRY)
    second = copy.deepcopy(next(item for item in registry["standards"] if item["ref"] == DEMO_REF))
    second.update(ref=DEMO_REF_2, title="Search", contract="search/README.md", payload_schema=DEMO_SCHEMA_2)
    vocabulary = second["rules"][0]["requests"][0]
    second["rules"][0]["requests"] = [{**vocabulary, **request} for request in FIND]
    registry["standards"].append(second)
    (namespace,) = (item for item in registry["namespaces"] if item["id"] == "demo.flat")
    namespace["standards"].append({"ref": DEMO_REF_2, "rules": "flat"})
    snapshot.write(REGISTRY, registry)
    schema = snapshot.read("schemas/demo.schema.json")
    snapshot.write("schemas/search.schema.json", schema | {"$id": DEMO_SCHEMA_2})
    for serial in (1, 2):
        snapshot.write_demo_case(serial, [demo_assertion("decode", result=EMPTY)])
    for serial in (3, 4):
        assertions = [demo_assertion(f"find-{request['view']}", request, result=EMPTY) for request in FIND]
        document = demo_case(f"demo.flat.{serial:06d}", assertions)
        document["normative"]["standard"]["ref"] = DEMO_REF_2
        snapshot.write(f"search/cases/demo.flat.{serial:06d}.json", document)


def handshake(**requests: list[dict[str, str]]) -> dict[str, Any]:
    """Declare the given requests of `first` and `second` edition; an absent edition is not declared."""
    document = copy.deepcopy(STUB_HANDSHAKE)
    (standard,) = document["standards"]
    document["standards"] = [
        {**standard, "ref": ref, "request": request}
        for name, ref in (("first", DEMO_REF), ("second", DEMO_REF_2))
        for request in requests.get(name, ())
    ]
    return document


def counts(**changed: int) -> dict[str, int]:
    names = (
        "selected", "attempted", "judged", "pass", "fail", "unsupported", "not_applicable", "error",
        "undeclared_limit", "support_conflict", "known", "unresolved",
    )
    return dict.fromkeys(names, 0) | changed


PASSED = counts(selected=2, attempted=2, judged=2, **{"pass": 2})
UNSUPPORTED = counts(selected=2, unsupported=2)


def combination(ref: str, request: dict[str, str]) -> dict[str, Any]:
    return {"standard": {"ref": ref, "rules": "flat"}, "request": request}


class GroupTestCase(RunTestCase):
    maxDiff = None
    snapshot: SnapshotCopy

    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshot = SnapshotCopy(cls)
        add_editions(cls.snapshot)

    def write(self, name: str, value: Any) -> str:
        path = self.directory / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def run_editions(self, declared: dict[str, Any], *options: str, mode: str = "ok", **parameters: str) -> Any:
        path = self.write("handshake.json", declared)
        return self.run_probe(*options, corpus=self.snapshot.root, mode=mode, handshake=path, **parameters)

    def wrong(self, serial: int, request: dict[str, str]) -> str:
        """Make the stub answer one request with another observation."""
        normative = self.snapshot.read(f"search/cases/demo.flat.{serial:06d}.json")["normative"]
        subject = {name: normative[name] for name in ("standard", "configuration", "input")} | {"request": request}
        # The cases of an edition share their subject, so the answer applies to both of them.
        return self.responses_file([{"subject": subject, "response": {"status": "completed", "observation": OTHER}}])

    def declare(self, *checks: str) -> str:
        loaded = load_snapshot(self.snapshot.root)
        declarations = [
            {
                "finding": f"EX-{index}",
                "implementation": STUB_IMPLEMENTATION,
                "check_id": check,
                "digest": loaded.cases[check.split("/")[0]].digest,
                "snapshot_sha256": loaded.inputs.content,
                "descriptor": list(next(item.descriptor for item in select(loaded).checks if item.check_id == check)),
                "observation": OTHER,
                "review": REVIEW,
                "required": True,
            }
            for index, check in enumerate(checks, start=1)
        ]
        return self.write("known-defects.json", {"schema": KNOWN_DEFECTS_1, "declarations": declarations})


class RunGroupsTest(GroupTestCase):
    def test_an_unsupported_edition_is_visible_in_a_successful_run(self) -> None:
        result = self.run_editions(handshake(first=[SEQUENCE]), *VERSION_3)
        document = self.assertExit(result, 0, schema=GROUPED_REPORT_SCHEMA)
        self.assertEqual(document["ci"], {"result": "success", "exit_code": 0, "reasons": []})
        self.assertIsNone(document["known_defects"])
        (implementation,) = document["implementations"]
        # The views are in ascending order, not in the order of the registry.
        self.assertEqual(
            implementation["groups"],
            [
                combination(DEMO_REF, SEQUENCE) | {"counts": PASSED},
                *(
                    combination(DEMO_REF_2, request) | {"counts": UNSUPPORTED}
                    for request in (FIND_ANY, FIND_FIRST, FIND_LAST)
                ),
            ],
        )
        self.assertEqual(
            implementation["not_judged"],
            [combination(DEMO_REF_2, request) for request in (FIND_ANY, FIND_FIRST, FIND_LAST)],
        )
        self.assertEqual(
            implementation["counts"],
            counts(selected=8, attempted=2, judged=2, unsupported=6, **{"pass": 2}),
        )
        lines = [line for line in result[2].splitlines() if line.startswith("not judged: ")]
        self.assertEqual(
            lines,
            [
                f"not judged: {DEMO_REF_2} flat find strict {view}: 2 selected, 2 unsupported"
                for view in ("any", "first", "last")
            ],
        )

    def test_requests_of_one_edition_with_different_support(self) -> None:
        responses = self.wrong(3, FIND_FIRST)
        result = self.run_editions(handshake(second=[FIND_FIRST, FIND_LAST]), *VERSION_3, responses=responses)
        document = self.assertExit(result, 3, "unresolved-mismatch", schema=GROUPED_REPORT_SCHEMA)
        (implementation,) = document["implementations"]
        self.assertEqual(
            {(item["standard"]["ref"], item["request"]["view"]): item["counts"] for item in implementation["groups"]},
            {
                (DEMO_REF, "sequence"): UNSUPPORTED,
                (DEMO_REF_2, "any"): UNSUPPORTED,
                (DEMO_REF_2, "first"): counts(selected=2, attempted=2, judged=2, fail=2, unresolved=2),
                (DEMO_REF_2, "last"): PASSED,
            },
        )
        self.assertEqual(
            implementation["not_judged"], [combination(DEMO_REF, SEQUENCE), combination(DEMO_REF_2, FIND_ANY)]
        )

    def test_each_check_records_the_standard_of_its_case(self) -> None:
        self.run_editions(handshake(first=[SEQUENCE]), *VERSION_3)
        for check in self.read_report(GROUPED_REPORT_SCHEMA)["implementations"][0]["checks"]:
            case = self.snapshot.read(load_snapshot(self.snapshot.root).cases[check["case_id"]].path)
            self.assertEqual(check["standard"], case["normative"]["standard"])

    def test_known_defects(self) -> None:
        declared, responses = handshake(first=[SEQUENCE], second=[FIND_LAST]), self.wrong(3, FIND_LAST)
        path = self.declare("demo.flat.000003/find-last")
        result = self.run_editions(declared, *VERSION_3, "--known-defects", path, responses=responses)
        document = self.assertExit(result, 3, "unresolved-mismatch", schema=GROUPED_REPORT_SCHEMA)
        self.assertEqual(document["known_defects"]["path"], path)
        (implementation,) = document["implementations"]
        self.assertEqual(implementation["declarations"], [{"index": 0, "outcome": "matched", "cause": None}])
        self.assertEqual(
            implementation["groups"][3]["counts"],
            counts(selected=2, attempted=2, judged=2, fail=2, known=1, unresolved=1),
        )
        self.assertIn("declarations: 1 matched", result[2])

    def test_errors_and_checks_without_a_judged_combination(self) -> None:
        # The first request crashes the adapter, so no combination is judged.
        result = self.run_editions(handshake(first=[SEQUENCE]), *VERSION_3, mode="crash")
        reasons = ("session-failed", "execution-error", "no-judged-checks")
        document = self.assertExit(result, 1, *reasons, schema=GROUPED_REPORT_SCHEMA)
        self.assertEqual(len(document["implementations"][0]["not_judged"]), 4)
        self.assertIn(f"not judged: {DEMO_REF} flat decode strict sequence: 2 selected, 2 errors\n", result[2])

    def test_default_versions_are_unchanged_but_the_summary_is_not(self) -> None:
        line = f"not judged: {DEMO_REF_2} flat find strict any: 2 selected, 2 unsupported\n"
        for options, schema in (
            ((), GROUPED_REPORT_SCHEMA),
            (("--known-defects", self.declare()), GROUPED_REPORT_SCHEMA),
        ):
            with self.subTest(schema):
                result = self.run_editions(handshake(first=[SEQUENCE]), *options)
                (implementation,) = self.assertExit(result, 0, schema=schema)["implementations"]
                self.assertIn("groups", implementation)
                self.assertIn("standard", implementation["checks"][0])
                self.assertIn(line, result[2])

    def test_nothing_is_listed_when_every_combination_is_judged(self) -> None:
        result = self.run_editions(handshake(first=[SEQUENCE], second=FIND), *VERSION_3)
        self.assertEqual(self.assertExit(result, 0, schema=GROUPED_REPORT_SCHEMA)["implementations"][0]["not_judged"], [])
        self.assertNotIn("not judged", result[2])

    def test_other_versions_cannot_be_requested(self) -> None:
        for version in ("1", "2", "3", "4", "x"):
            with self.subTest(version):
                self.assertEqual(self.run_editions(handshake(), "--report-version", version)[0], 2)
                self.assertFalse(self.report.exists())
        snapshot = load_snapshot(self.snapshot.root)
        with self.assertRaises(ValueError):
            build_report(snapshot, SelectionPolicy(), select(snapshot), report_version=2)


class GroupValidationTest(unittest.TestCase):
    """Changed copies of the saved report of version 3, read by `report_error` and by the reader."""

    @classmethod
    def setUpClass(cls) -> None:
        path = Path(__file__).resolve().parent / "data" / "reports" / "report-3.json"
        cls.report = json.loads(path.read_bytes())

    def located(self, change: Callable[[dict[str, Any], dict[str, Any]], Any]) -> tuple[str | None, list[str | None]]:
        """Return the location that `report_error` names first, and those of the reader."""
        document = copy.deepcopy(self.report)
        change(document, document["implementations"][0])
        error = report_error(document)
        return error and error.split(": ")[0], [item.location for item in read_report(encode(document)).diagnostics]

    def test_the_saved_report_is_valid(self) -> None:
        self.assertEqual(self.located(lambda document, session: None), (None, []))

    def test_totals_that_the_groups_do_not_give(self) -> None:
        for name in self.report["implementations"][0]["counts"]:
            with self.subTest(name):
                # The reader also compares the total with the checks, and reports the location once.
                location = f"{S}/counts/{name}"
                found = self.located(lambda document, session: session["counts"].update({name: 99}))
                self.assertEqual(found, (location, [location]))

    def test_counts_of_a_group(self) -> None:
        for name in self.report["implementations"][0]["groups"][2]["counts"]:
            with self.subTest(name):
                location = f"{S}/groups/2/counts/{name}"
                found = self.located(lambda document, session: session["groups"][2]["counts"].update({name: 99}))
                self.assertEqual(found, (location, [location]))

    def test_counts_moved_between_groups(self) -> None:
        # The groups still add up to the totals.
        def change(document: dict[str, Any], session: dict[str, Any]) -> None:
            session["groups"][0]["counts"]["selected"] += 1
            session["groups"][1]["counts"]["selected"] -= 1

        locations = [f"{S}/groups/{index}/counts/selected" for index in (0, 1)]
        self.assertEqual(self.located(change), (locations[0], locations))

    def test_missing_repeated_and_unordered_groups(self) -> None:
        changes: dict[str, Callable[[dict[str, Any], dict[str, Any]], Any]] = {
            "missing": lambda document, session: session["groups"].pop(0),
            "repeated": lambda document, session: session["groups"].insert(0, session["groups"][0]),
            "unordered": lambda document, session: session["groups"].insert(0, session["groups"].pop(1)),
        }
        for name, change in changes.items():
            with self.subTest(name):
                first, found = self.located(change)
                self.assertEqual(first, f"{S}/groups")
                self.assertIn(f"{S}/groups", found)

    def test_combinations_without_a_judged_check(self) -> None:
        location = f"{S}/not_judged"
        for name, change in {
            "missing": lambda document, session: session["not_judged"].pop(),
            "judged": lambda document, session: session["not_judged"].append(
                {member: session["groups"][2][member] for member in ("standard", "request")}
            ),
        }.items():
            with self.subTest(name):
                self.assertEqual(self.located(change), (location, [location]))

    def test_checks_of_one_case_have_one_standard(self) -> None:
        def change(document: dict[str, Any], session: dict[str, Any]) -> None:
            session["checks"][-1]["standard"]["rules"] = "other"

        index = len(self.report["implementations"][0]["checks"]) - 1
        self.assertIn(f"{S}/checks/{index}/standard", self.located(change)[1])

    def test_sessions_have_the_same_standards(self) -> None:
        def change(document: dict[str, Any], session: dict[str, Any]) -> None:
            document["implementations"].append(copy.deepcopy(session))
            document["implementations"][1]["checks"][0]["standard"]["rules"] = "other"

        self.assertIn("/implementations/1/checks/0/standard", self.located(change)[1])

    def test_declarations_need_a_document(self) -> None:
        first, found = self.located(lambda document, session: document.update(known_defects=None))
        self.assertEqual(first, f"{S}/declarations")
        self.assertIn(f"{S}/declarations", found)


if __name__ == "__main__":
    unittest.main()

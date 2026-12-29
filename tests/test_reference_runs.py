# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Compare the CLI and the Python API with the reference runs of the execution boundary.

`reference_runs.py` defines the scenarios and `data/reference-runs.json`
holds the baseline. The expected exit code and reasons of each scenario are
stated in its definition, so a wrong baseline cannot pass on its own.
"""

from __future__ import annotations

import unittest
from typing import Any

from reference_runs import SCENARIOS, Capture, difference, load_baseline

from opentlv_probe import GROUPED_REPORT_SCHEMA, GROUPED_REPORT_SCHEMA


def checks(record: dict[str, Any]) -> list[dict[str, Any]]:
    report = record["report"] or {"implementations": []}
    return [check for implementation in report["implementations"] for check in implementation["checks"]]


class ReferenceRunTest(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.baseline = load_baseline()
        cls.capture = Capture(cls)
        cls.captured = cls.capture.all()

    def test_runs_equal_the_baseline(self) -> None:
        self.assertEqual(list(self.captured["runs"]), list(self.baseline["runs"]))
        for name, record in self.captured["runs"].items():
            with self.subTest(name):
                changes = difference(self.baseline["runs"][name], record)
                self.assertFalse(changes, f"\n{changes}")

    def test_python_api_runs_equal_the_baseline(self) -> None:
        # The CLI and the experimental API share one execution path, so the
        # same baseline holds for both. Only command-line misuse has no API run.
        found = self.capture.all_api()
        misuse = {name for name, record in self.baseline["runs"].items() if record["exit_code"] == 2}
        self.assertEqual(set(found), set(self.baseline["runs"]) - misuse)
        for name, record in found.items():
            with self.subTest(name):
                changes = difference(self.baseline["runs"][name], record)
                self.assertFalse(changes, f"\n{changes}")

    def test_refusals_equal_the_baseline(self) -> None:
        self.assertEqual(self.captured["refusals"], self.baseline["refusals"])
        for name, refusal in self.captured["refusals"].items():
            with self.subTest(name):
                self.assertIsNotNone(refusal["error"])
                self.assertFalse(refusal["adapter_started"])

    def test_results_equal_the_scenario_definitions(self) -> None:
        for scenario in SCENARIOS:
            with self.subTest(scenario.name):
                record = self.baseline["runs"][scenario.name]
                self.assertEqual(record["exit_code"], scenario.code)
                if scenario.code == 2:
                    self.assertIsNone(record["report"])
                    self.assertIsNone(record["adapter_input"])
                    continue
                report = record["report"]
                self.assertEqual(report["ci"]["exit_code"], scenario.code)
                self.assertEqual(report["ci"]["reasons"], list(scenario.reasons))
                schema = GROUPED_REPORT_SCHEMA if scenario.declarations is None else GROUPED_REPORT_SCHEMA
                self.assertEqual(report["schema"], schema)

    def test_scenarios_cover_the_results_that_a_refactor_must_keep(self) -> None:
        records = self.baseline["runs"].values()
        found = [check for record in records for check in checks(record)]
        self.assertEqual({record["exit_code"] for record in records}, {0, 1, 2, 3})
        self.assertEqual(
            {check["verdict"] for check in found}, {"pass", "fail", "unsupported", "not-applicable", "error"}
        )
        self.assertEqual(
            {check["reason_match"] for check in found}, {None, "exact", "ancestor", "mismatch", "unavailable"}
        )
        self.assertEqual({check["disposition"] for check in found}, {None, "known", "unresolved"})
        self.assertEqual(
            {check["execution"]["status"] for check in found},
            {
                "completed", "unsupported", "not-applicable", "bad-request",
                "protocol-error", "crashed", "timeout", "not-run",
            },
        )
        sessions = {
            implementation["session"]["status"]
            for record in records
            if record["report"] is not None
            for implementation in record["report"]["implementations"]
        }
        self.assertEqual(sessions, {"completed", "start-failed", "handshake-failed", "terminated", "exit-failed"})


if __name__ == "__main__":
    unittest.main()

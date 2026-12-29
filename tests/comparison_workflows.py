# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Make the synthetic reports of the comparison guide.

Each run uses the installed `opentlv-probe` with the stub adapter on the
synthetic snapshot of the reference runs. Alpha, Beta, and Gamma are invented
implementations: their identities, observations, platforms, and paths
describe no real library. `docs/comparison-guide.md` compares the reports,
and `test_comparison_guide.py` states what each comparison must find.

Usage, with Probe installed in the running environment:

- `python tests/comparison_workflows.py` makes the reports again, compares
  them with `data/comparisons/workflows/`, and exits with 1 when they differ.
- `python tests/comparison_workflows.py --write` replaces the reports.
"""

from __future__ import annotations

import copy
import hashlib
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from reference_runs import (
    ELEMENT,
    OTHER_ELEMENT,
    REJECT,
    TESTS,
    Capture,
    Scenario,
    build_snapshot,
    case_id,
    check_id,
    dump,
    replace_strings,
)

DIRECTORY = TESTS / "data" / "comparisons" / "workflows"
CASES = (2, 3, 4, 5, 7, 9)
"""An acceptance, three rejections, two permitted results, and a configuration that no run supports."""

V3 = ("--report-version", "5")
ANCESTOR: dict[str, Any] = {"outcome": "reject", "reason": "truncated"}
LIMIT: dict[str, Any] = {"status": "unsupported", "cause": "limit", "limit": "value-length"}

ALPHA_1 = {"name": "Alpha", "version": "1.0"}
ALPHA_2 = {"name": "Alpha", "version": "2.0"}
BETA = {"name": "Beta", "version": "5"}
GAMMA = {"name": "Gamma", "version": "1"}

ALPHA_1_ANSWERS = {check_id(3): ELEMENT, check_id(4): REJECT, check_id(5): REJECT}
ALPHA_2_ANSWERS = {check_id(2): OTHER_ELEMENT, check_id(3): REJECT, check_id(4): ANCESTOR, check_id(5): LIMIT}
BETA_ANSWERS = {check_id(3): ELEMENT, check_id(4): ANCESTOR, check_id(5): REJECT, check_id(7): ELEMENT}


@dataclass(frozen=True)
class Run:
    """One report: who made it, on which platform, and what the stub answers."""

    implementation: dict[str, str]
    platform: str
    scenario: Scenario


RUNS = (
    Run(ALPHA_1, "linux", Scenario("alpha-1-linux", 3, cases=CASES, options=V3, answers=ALPHA_1_ANSWERS)),
    Run(ALPHA_1, "win32", Scenario("alpha-1-windows", 3, cases=CASES, options=V3, answers=ALPHA_1_ANSWERS)),
    # The same evidence with a declaration for its only finding.
    Run(
        ALPHA_1,
        "linux",
        Scenario(
            "alpha-1-known",
            0,
            cases=CASES,
            options=V3,
            answers=ALPHA_1_ANSWERS,
            declarations={check_id(3): {"implementation": ALPHA_1}},
        ),
    ),
    Run(ALPHA_2, "linux", Scenario("alpha-2-linux", 3, cases=CASES, options=V3, answers=ALPHA_2_ANSWERS)),
    # Another implementation, platform, and report version.
    Run(BETA, "darwin", Scenario("beta-macos", 3, cases=CASES, answers=BETA_ANSWERS)),
    # Fewer cases of a Corpus in which the definition of one of them changed.
    Run(BETA, "darwin", Scenario("beta-revised", 0, cases=(2, 6, 7), answers=BETA_ANSWERS, corpus="revised")),
    # The handshake declares support, but the adapter judges nothing.
    Run(GAMMA, "linux", Scenario("gamma-linux", 1, cases=CASES, answers={check_id(n): LIMIT for n in CASES})),
)

SMALL = Run(BETA, "darwin", Scenario("beta-one-case", 0, cases=(7,), answers=BETA_ANSWERS))
"""The source of the refused reports. It is not saved itself."""


class WorkflowCapture(Capture):
    """Runs the scenarios for invented implementations on two revisions of the snapshot."""

    def __init__(self, owner: type[unittest.TestCase]) -> None:
        super().__init__(owner)
        self.implementations = {run.scenario.name: run.implementation for run in (*RUNS, SMALL)}
        revised = build_snapshot(owner)
        path = f"demo/cases/{case_id(2)}.json"
        document = revised.read(path)
        # The request is the same, so only the digest shows the new definition.
        document["normative"]["assertions"][0]["expect"] = {
            "one_of": [ELEMENT, OTHER_ELEMENT],
            "basis": "permitted-alternatives",
        }
        revised.write(path, document)
        self.corpora["revised"] = revised.root

    def write(self, path: Path, value: Any) -> Path:
        if path.name == "handshake.json":
            value = value | {"implementation": self.implementations[path.parent.name]}
        return super().write(path, value)

    def responses(self, scenario: Scenario) -> list[dict[str, Any]]:
        entries = super().responses(scenario)
        for entry in entries:
            answer = entry["response"]["observation"]
            if "status" in answer:
                entry["response"] = answer
        return entries

    def report(self, run: Run) -> dict[str, Any]:
        """Return the report of a run with invented values for everything that depends on the machine."""
        record = self.run(run.scenario)
        if record["exit_code"] != run.scenario.code:
            raise AssertionError(f"{run.scenario.name}: exit code {record['exit_code']}")
        names = {"<work>": "/data/run", "<corpus>": "/data/corpus", "<stub>": "stub_adapter.py", "<python>": "python3"}

        def invent(text: str) -> str:
            for name, value in names.items():
                text = text.replace(name, value)
            return text

        document = replace_strings(record["report"], invent)
        document["probe"]["version"] = "0.1.0"
        document["reproduction"] |= {"python": "3.11.9", "platform": run.platform}
        document["reproduction"]["dependencies"]["jsonschema"] = "4.26.0"
        (session,) = document["implementations"]
        session["session"]["containment"] = "job-object" if run.platform == "win32" else "process-group"
        return document


def example_collection(document: dict[str, Any]) -> None:
    """Construct an example-collection fixture with matching manifest paths."""
    from opentlv_probe import canonicalize

    corpus = document["corpus"]
    corpus.update(collection="example", conformance_evidence=False)
    for entry in corpus["files"]:
        if entry["path"].startswith("demo/cases/"):
            entry["path"] = entry["path"].replace("demo/cases/", "examples/cases/", 1)
    manifest = {entry["path"]: entry["sha256"] for entry in corpus["files"]}
    corpus["snapshot"].update(sha256=hashlib.sha256(canonicalize(manifest).encode()).hexdigest(),
                              commit=None, release=None)


def refused(valid: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return changed copies of a valid report, none of which can be compared with the others."""
    duplicate, sessions, example = (copy.deepcopy(valid) for _ in range(3))
    checks = duplicate["implementations"][0]["checks"]
    checks.insert(1, copy.deepcopy(checks[0]))
    sessions["implementations"].append(copy.deepcopy(sessions["implementations"][0]))
    example_collection(example)
    return {"refused-duplicate": duplicate, "refused-sessions": sessions, "refused-example": example}


def capture(owner: type[unittest.TestCase]) -> dict[str, dict[str, Any]]:
    """Return every report by its name."""
    runs = WorkflowCapture(owner)
    with ThreadPoolExecutor(max_workers=4) as pool:
        *reports, small = pool.map(runs.report, (*RUNS, SMALL))
    return dict(zip((run.scenario.name for run in RUNS), reports, strict=True)) | refused(small)


def differing(reports: dict[str, dict[str, Any]]) -> list[str]:
    """Return the names of the reports that are not saved with the same bytes, and of saved files without a report."""
    saved = {path.stem: path.read_bytes() for path in DIRECTORY.glob("*.json")}
    made = {name: dump(document).encode("utf-8") for name, document in reports.items()}
    return sorted(name for name in saved.keys() | made.keys() if saved.get(name) != made.get(name))


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["--write"]):
        print("usage: comparison_workflows.py [--write]", file=sys.stderr)
        return 2

    class Owner(unittest.TestCase):
        """Owns the temporary directories."""

    try:
        reports = capture(Owner)
    finally:
        Owner.doClassCleanups()
    if arguments:
        DIRECTORY.mkdir(exist_ok=True)
        for name, document in reports.items():
            (DIRECTORY / f"{name}.json").write_bytes(dump(document).encode("utf-8"))
    found = differing(reports)
    for name in found:
        print(f"{name} differs")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

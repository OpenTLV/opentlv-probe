# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Capture the reference runs of the adapter execution boundary.

Each scenario runs the installed `opentlv-probe` with the stub adapter on a
small synthetic snapshot and records the exit code, the exact lines that
the adapter received, and the whole report. The refusals record which
checks `execute` rejects before it starts an adapter. `Capture.all_api`
repeats the scenarios with the experimental Python API, for the test that
compares both routes with the same baseline.
`docs/execution-boundary.md` describes the scenarios and the normalization.

Usage, with Probe installed in the running environment:

- `python tests/reference_runs.py` compares a new capture with
  `data/reference-runs.json` and exits with 1 when they differ.
- `python tests/reference_runs.py --write` replaces the baseline.
"""

from __future__ import annotations

import copy
import dataclasses
import difflib
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from helpers import CONFORMANCE_LOG, DEMO_REF, FIRST, INSTALLED_CLI, REGISTRY, SnapshotCopy, demo_assertion, demo_case
from stub_adapter import HANDSHAKE as STUB_HANDSHAKE

from opentlv_probe import (
    AdapterCommand,
    Check,
    ExecutionControls,
    SelectionPolicy,
    build_report,
    execute,
    load_known_defects,
    load_snapshot,
    report_error,
    select,
)
from opentlv_probe.reader import read_report

TESTS = Path(__file__).resolve().parent
STUB = TESTS / "stub_adapter.py"
BASELINE = TESTS / "data" / "reference-runs.json"
# See test_execution: the stub runs on the base interpreter.
PYTHON = getattr(sys, "_base_executable", sys.executable)

EMPTY: dict[str, Any] = {"outcome": "accept", "elements": []}
ELEMENT: dict[str, Any] = {"outcome": "accept", "elements": [{"tag": "01", "value": "02"}]}
OTHER_ELEMENT: dict[str, Any] = {"outcome": "accept", "elements": [{"tag": "01", "value": "ff"}]}
REJECT: dict[str, Any] = {"outcome": "reject", "reason": "truncated.value"}


def case_id(serial: int) -> str:
    return f"demo.flat.{serial:06d}"


def check_id(serial: int, key: str = "decode") -> str:
    return f"{case_id(serial)}/{key}"


# The snapshot ----------------------------------------------------------------

EXPECTED: dict[int, list[dict[str, Any]]] = {
    # The keys are not in file order, because the selection orders checks by ID.
    1: [demo_assertion("sequence", result=EMPTY), demo_assertion("first", FIRST, result=EMPTY)],
    2: [demo_assertion("decode", result=ELEMENT)],
    **{serial: [demo_assertion("decode", result=REJECT)] for serial in (3, 4, 5, 6)},
    7: [demo_assertion("decode")],
    8: [demo_assertion("decode", requires=["view-first"])],
    9: [demo_assertion("decode")],
    10: [demo_assertion("decode")],
    11: [demo_assertion("decode")],
}
EXPECTED[7][0]["expect"] = {"one_of": [ELEMENT, REJECT], "basis": "permitted-alternatives"}

NOT_APPLICABLE, UNSUPPORTED, DEPRECATED, INVALID = 8, 9, 10, 11
"""The cases with a missing capability, an unsupported configuration, and a state that excludes them."""

ANSWERS: dict[str, dict[str, Any]] = {
    check_id(1, "sequence"): EMPTY,
    check_id(1, "first"): EMPTY,
    check_id(2): ELEMENT,
    check_id(3): REJECT,
    check_id(4): {"outcome": "reject", "reason": "truncated"},
    check_id(5): {"outcome": "reject", "reason": "other"},
    check_id(6): {"outcome": "reject"},
    check_id(7): REJECT,
}
"""Observations that pass every applicable check, with each kind of reason match."""

MISMATCHES: dict[str, dict[str, Any]] = {
    check_id(1, "first"): {"outcome": "reject", "reason": "truncated"},
    check_id(2): OTHER_ELEMENT,
    check_id(3): ELEMENT,
    check_id(7): OTHER_ELEMENT,
}
"""An unexpected rejection, another acceptance, an unexpected acceptance, and no permitted alternative."""


def build_snapshot(owner: type[unittest.TestCase]) -> SnapshotCopy:
    snapshot = SnapshotCopy(owner)
    snapshot.add_demo_domain()
    registry = snapshot.read(REGISTRY)
    registry["namespaces"][-1]["highest_serial"] = max(EXPECTED)
    snapshot.write(REGISTRY, registry)
    for serial, assertions in EXPECTED.items():
        document = demo_case(case_id(serial), assertions)
        document["normative"]["input"]["octets"] = f"{serial:02x}"
        if serial == UNSUPPORTED:
            document["normative"]["configuration"] = {"mode": "packed"}
        snapshot.write(f"demo/cases/{case_id(serial)}.json", document)
    for serial, event, reason in ((DEPRECATED, "deprecate", "retired"), (INVALID, "invalidate", "incorrect")):
        digest = snapshot.digest(f"demo/cases/{case_id(serial)}.json")
        snapshot.append_event(CONFORMANCE_LOG, event=event, case=case_id(serial), digest=digest, reason=reason)
    defects = load_snapshot(snapshot.root).defects
    if defects:
        raise AssertionError(f"the synthetic snapshot has Corpus defects: {defects}")
    return snapshot


def handshake(configurations: Any) -> dict[str, Any]:
    document = copy.deepcopy(STUB_HANDSHAKE)
    (standard,) = document["standards"]
    standard["ref"] = DEMO_REF
    standard["configurations"] = configurations
    document["standards"].append(dict(standard, request=FIRST))
    return document


PLAIN = {"properties": {"mode": {"const": "plain"}}}
UNRESOLVABLE = {"$ref": "#/$defs/missing"}
"""A valid schema that fails only when a support decision applies it."""

# Scenarios -------------------------------------------------------------------


@dataclass(frozen=True)
class Scenario:
    """One run of the CLI, with the result that this file states independently of the baseline.

    `declarations` maps a check to the changed members of its declaration;
    `None` runs without `--known-defects` and so writes report version 1.
    """

    name: str
    code: int
    reasons: tuple[str, ...] = ()
    mode: str = "scripted"
    cases: tuple[int, ...] = ()
    options: tuple[str, ...] = ()
    after: int = 0
    answers: dict[str, dict[str, Any] | None] = field(default_factory=dict)
    configurations: Any = field(default_factory=lambda: PLAIN)
    declarations: dict[str, dict[str, Any]] | None = None
    corpus: str = "corpus"
    program: str | None = None


OPTIONAL = {"required": False}
SHORT = (1, 2, 3)
SESSION_FAILED = ("session-failed", "execution-error")

SCENARIOS = (
    # Judged runs, in both report versions.
    Scenario("success-v1", 0),
    Scenario("success-v2", 0, declarations={}),
    Scenario("mismatch-v1", 3, ("unresolved-mismatch",), answers=MISMATCHES),
    Scenario("known-defects-v2", 0, answers=MISMATCHES, declarations={name: {} for name in MISMATCHES}),
    Scenario(
        "changed-finding-v2",
        3,
        ("unresolved-mismatch",),
        cases=(2, 3),
        answers=MISMATCHES,
        declarations={check_id(2): {"observation": EMPTY, **OPTIONAL}, check_id(3): {}},
    ),
    Scenario(
        "proposed-declaration-v2",
        3,
        ("unresolved-mismatch",),
        cases=(2,),
        answers=MISMATCHES,
        declarations={check_id(2): {"review": {"status": "proposed"}, **OPTIONAL}},
    ),
    Scenario("stale-declaration-v2", 1, ("stale-declaration",), cases=(2,), declarations={check_id(2): {}}),
    # No judged check.
    Scenario("zero-judged-v1", 1, ("no-judged-checks",), cases=(NOT_APPLICABLE, UNSUPPORTED)),
    Scenario(
        "zero-judged-v2",
        1,
        ("no-judged-checks", "missing-evidence"),
        cases=(NOT_APPLICABLE, UNSUPPORTED),
        declarations={check_id(NOT_APPLICABLE): {}},
    ),
    Scenario("empty-selection", 1, ("no-judged-checks",), cases=(DEPRECATED, INVALID)),
    Scenario("unsupported-responses", 1, ("support-conflict", "no-judged-checks"), mode="unsupported", cases=(1, 2)),
    # Execution failures.
    Scenario("start-failed", 1, (*SESSION_FAILED, "no-judged-checks"), cases=(2,), program="missing-adapter"),
    Scenario("handshake-failed", 1, (*SESSION_FAILED, "no-judged-checks"), mode="banner", cases=(2,)),
    Scenario(
        "declaration-not-applicable",
        1,
        (*SESSION_FAILED, "no-judged-checks"),
        cases=(2, NOT_APPLICABLE),
        configurations=UNRESOLVABLE,
    ),
    Scenario("bad-request", 1, ("execution-error",), cases=(2, 3), answers={check_id(2): None}),
    Scenario("protocol-error", 1, SESSION_FAILED, mode="contaminate", cases=SHORT, after=1),
    Scenario("timeout", 1, SESSION_FAILED, mode="hang", cases=SHORT, after=1, options=("--response-timeout", "3")),
    # A failure takes precedence over the mismatch that precedes it.
    Scenario(
        "crash-after-mismatch-v1",
        1,
        (*SESSION_FAILED, "unresolved-mismatch"),
        mode="crash",
        cases=SHORT,
        after=1,
        answers=MISMATCHES,
    ),
    Scenario(
        "crash-after-mismatch-v2",
        1,
        (*SESSION_FAILED, "missing-evidence"),
        mode="crash",
        cases=SHORT,
        after=1,
        answers=MISMATCHES,
        declarations={check_id(1, "first"): {}, check_id(3): {}},
    ),
    Scenario(
        "exit-failed-after-mismatch",
        1,
        ("session-failed", "unresolved-mismatch"),
        mode="exit-nonzero",
        cases=(2,),
        answers=MISMATCHES,
    ),
    # Decided before an adapter starts.
    Scenario(
        "unusable-collection", 1, ("corpus-unusable", "corpus-defect", "no-judged-checks"), corpus="unusable"
    ),
    Scenario("misuse-unknown-case", 2, cases=(99,)),
    Scenario("misuse-known-defects", 2, declarations={check_id(2): {"required": "yes"}}),
)

# Capture ---------------------------------------------------------------------


class Capture:
    """Runs the scenarios on one snapshot and normalizes what they produce."""

    def __init__(self, owner: type[unittest.TestCase]) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-reference-")
        owner.addClassCleanup(directory.cleanup)
        self.directory = Path(directory.name).resolve()
        self.snapshot = build_snapshot(owner)
        unusable = SnapshotCopy(owner)
        unusable.write_bytes(REGISTRY, b"{}")
        self.corpora = {"corpus": self.snapshot.root, "unusable": unusable.root}

    def write(self, path: Path, value: Any) -> Path:
        path.write_bytes(json.dumps(value).encode("utf-8"))
        return path

    def subject(self, check: str) -> dict[str, Any]:
        case, key = check.split("/")
        normative = self.snapshot.read(f"demo/cases/{case}.json")["normative"]
        request = next(item["request"] for item in normative["assertions"] if item["key"] == key)
        return {**{name: normative[name] for name in ("standard", "configuration", "input")}, "request": request}

    def responses(self, scenario: Scenario) -> list[dict[str, Any]]:
        answers = {**ANSWERS, **scenario.answers}
        return [
            {"subject": self.subject(check), "response": {"status": "completed", "observation": observation}}
            for check, observation in answers.items()
            if observation is not None
        ]

    def known_defects(self, scenario: Scenario) -> dict[str, Any]:
        declarations = []
        for index, (check, changes) in enumerate((scenario.declarations or {}).items(), start=1):
            declaration = {
                "finding": f"REF-{index}",
                "implementation": STUB_HANDSHAKE["implementation"],
                "check_id": check,
                "descriptor": [DEMO_REF, "flat", *self.subject(check)["request"].values()],
                "snapshot_sha256": load_snapshot(self.snapshot.root).inputs.content,
                "digest": self.snapshot.digest(f"demo/cases/{check.split('/')[0]}.json"),
                "observation": scenario.answers.get(check) or ANSWERS.get(check, EMPTY),
                "review": {"status": "reviewed", "reviewers": ["reference-reviewer"], "date": "2026-12-28"},
                "required": True,
            }
            declarations.append(declaration | changes)
        return {"schema": "urn:opentlv:probe:schema:known-defects:2", "declarations": declarations}

    def prepare(self, scenario: Scenario, route: str) -> tuple[Path, list[str], list[str]]:
        """Write the files of one run and return its directory, CLI arguments, and adapter command line."""
        work = self.directory / route / scenario.name
        work.mkdir(parents=True)
        report, record = work / "report.json", work / "stdin.jsonl"
        corpus = self.corpora[scenario.corpus]
        arguments = ["run", "--corpus", str(corpus), "--report", str(report), *scenario.options]
        for serial in scenario.cases:
            arguments += ["--case", case_id(serial)]
        if scenario.declarations is not None:
            path = self.write(work / "known-defects.json", self.known_defects(scenario))
            arguments += ["--known-defects", str(path)]
        parameters = {
            "handshake": self.write(work / "handshake.json", handshake(scenario.configurations)),
            "responses": self.write(work / "responses.json", self.responses(scenario)),
            "record": record,
            "after": scenario.after,
        }
        adapter = [PYTHON, "-I", str(STUB), scenario.mode, *(f"{name}={value}" for name, value in parameters.items())]
        if scenario.program is not None:
            adapter = [str(work / scenario.program)]
        return work, arguments, adapter

    def run(self, scenario: Scenario) -> dict[str, Any]:
        """Run one scenario with the installed CLI and return its normalized record."""
        work, arguments, adapter = self.prepare(scenario, "cli")
        result = subprocess.run(
            [INSTALLED_CLI, *arguments, "--", *adapter], cwd=work, capture_output=True, text=True, timeout=90
        )
        report = work / "report.json"
        data = report.read_bytes() if report.exists() else None
        return self.record(scenario, work, result.returncode, data)

    def run_api(self, scenario: Scenario) -> dict[str, Any]:
        """Run one scenario with the experimental Python API and return its normalized record.

        The caller of the API passes the paths and the command line that the
        CLI records, so that the whole report can be compared.
        """
        work, arguments, adapter = self.prepare(scenario, "api")
        corpus = str(self.corpora[scenario.corpus])
        path = work / "known-defects.json"
        known_defects = load_known_defects(path.read_bytes()) if scenario.declarations is not None else None
        snapshot = load_snapshot(corpus)
        policy = SelectionPolicy.of([case_id(serial) for serial in scenario.cases])
        selection, sessions = None, []
        if snapshot.usable:
            selection = select(snapshot, policy)
            options = dict(zip(scenario.options[::2], scenario.options[1::2], strict=True))
            timeouts = {name[2:].replace("-", "_"): float(value) for name, value in options.items()}
            command = AdapterCommand(adapter[0], tuple(adapter[1:]))
            sessions.append(execute(command, snapshot, selection.checks, ExecutionControls(**timeouts)))
        report = build_report(
            snapshot,
            policy,
            selection,
            sessions,
            corpus_path=corpus,
            command=["opentlv-probe", *arguments, "--", *adapter],
            known_defects=known_defects,
            known_defects_path=None if known_defects is None else str(path),
        )
        return self.record(scenario, work, report.exit_code, report.to_json().encode("utf-8"))

    def record(self, scenario: Scenario, work: Path, code: int, data: bytes | None) -> dict[str, Any]:
        """Check and normalize what one run produced."""
        document = None if data is None else json.loads(data)
        corpus, record = self.corpora[scenario.corpus], work / "stdin.jsonl"
        if data is not None:
            error = report_error(document)
            if error is not None:
                raise AssertionError(f"{scenario.name}: invalid report: {error}")
            # The offline reader accepts every report that a run writes.
            for diagnostic in read_report(data).diagnostics:
                raise AssertionError(f"{scenario.name}: the reader refuses the report: {diagnostic}")
        names = {str(work): "<work>", str(corpus.resolve()): "<corpus>", str(corpus): "<corpus>"}
        names |= {str(STUB): "<stub>", str(PYTHON): "<python>"}
        return {
            "exit_code": code,
            # None means that the adapter never read a line; [] cannot occur.
            "adapter_input": record.read_bytes().decode("utf-8").splitlines() if record.exists() else None,
            "report": None if document is None else normalize(document, names),
        }

    def refusals(self) -> dict[str, dict[str, Any]]:
        """Call `execute` with checks that it must reject before it starts the adapter."""
        snapshot = load_snapshot(self.snapshot.root)
        (valid,) = snapshot.cases[case_id(2)].checks()
        (invalid,) = snapshot.cases[case_id(INVALID)].checks()
        refused: dict[str, Check] = {
            "foreign-case": dataclasses.replace(valid, case_id=case_id(99), check_id=check_id(99)),
            "changed-check": dataclasses.replace(valid, digest="sha256:" + "0" * 64),
            "invalid-case": invalid,
        }
        found = {}
        for name, check in refused.items():
            record = self.directory / f"{name}.jsonl"
            command = AdapterCommand(PYTHON, ("-I", str(STUB), "ok", f"record={record}"))
            try:
                # The valid check comes first, so that a refusal after the start would leave a record.
                execute(command, snapshot, [valid, check])
                error = None
            except ValueError as raised:
                error = str(raised)
            found[name] = {"error": error, "adapter_started": record.exists()}
        return found

    def all(self) -> dict[str, Any]:
        with ThreadPoolExecutor(max_workers=4) as pool:
            records = list(pool.map(self.run, SCENARIOS))
        runs = {scenario.name: record for scenario, record in zip(SCENARIOS, records, strict=True)}
        return {"refusals": self.refusals(), "runs": runs}

    def all_api(self) -> dict[str, Any]:
        """Run every scenario except the misuse of the command line."""
        scenarios = [scenario for scenario in SCENARIOS if scenario.code != 2]
        with ThreadPoolExecutor(max_workers=4) as pool:
            records = list(pool.map(self.run_api, scenarios))
        return {scenario.name: record for scenario, record in zip(scenarios, records, strict=True)}


def replace_strings(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, dict):
        return {name: replace_strings(item, change) for name, item in value.items()}
    if isinstance(value, list):
        return [replace_strings(item, change) for item in value]
    return change(value) if isinstance(value, str) else value


def normalize(document: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """Replace only what depends on the machine, the platform, or the Probe version."""

    def change(text: str) -> str:
        found = False
        for path in sorted(names, key=len, reverse=True):
            found = found or path in text
            text = text.replace(path, names[path])
        return text.replace("\\", "/") if found else text

    document = replace_strings(document, change)
    document["probe"]["version"] = "<version>"
    document["reproduction"] |= {"python": "<version>", "platform": "<platform>"}
    document["reproduction"]["dependencies"]["jsonschema"] = "<version>"
    for implementation in document["implementations"]:
        session = implementation["session"]
        session["containment"] = "<containment>"
        text = session["stderr"]["text"].replace("\r\n", "\n")
        session["stderr"] |= {"text": text, "size": session["stderr"]["size"] - session["stderr"]["text"].count("\r\n")}
        if session["status"] == "start-failed":
            # The rest of the message comes from the operating system.
            prefix = "cannot start the adapter: "
            for item in (session, *(check["execution"] for check in implementation["checks"])):
                assert item["detail"].startswith(prefix)
                item["detail"] = prefix + "<error>"
    return document


def dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def load_baseline() -> dict[str, Any]:
    return json.loads(BASELINE.read_bytes())


def difference(expected: Any, found: Any) -> str:
    """Return a unified diff of two records, empty when they are equal, including the member order."""
    return "".join(
        difflib.unified_diff(
            dump(expected).splitlines(keepends=True), dump(found).splitlines(keepends=True), "baseline", "captured"
        )
    )


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["--write"]):
        print("usage: reference_runs.py [--write]", file=sys.stderr)
        return 2

    class Owner(unittest.TestCase):
        """Owns the temporary directories."""

    try:
        captured = Capture(Owner).all()
    finally:
        Owner.doClassCleanups()
    if arguments:
        BASELINE.write_bytes(dump(captured).encode("utf-8"))
        return 0
    changes = difference(load_baseline(), captured)
    sys.stdout.write(changes)
    return 1 if changes else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

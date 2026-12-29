# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Verify the known-defect policy through the installed console script.

Each scenario runs the installed `opentlv-probe` on the 18 pinned Fixed
checks with the scripted stub adapter, twice: without declarations and
with `--known-defects`. The stub's implementation has no real defects. The
observations in `data/known-defect-responses.json` contain three synthetic
mismatches, and `data/known-defects.json` declares exactly those. A
scenario changes a temporary copy of either file. The tests check the exit
code, the reasons, and the report, and that the declarations change
neither the requests nor the evidence of any check.
"""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path
from typing import Any, NamedTuple

from jsonschema import Draft202012Validator

from helpers import INSTALLED_CLI, SNAPSHOT

from opentlv_probe import load_snapshot, report_error

TESTS = Path(__file__).resolve().parent
STUB = TESTS / "stub_adapter.py"
PYTHON = getattr(sys, "_base_executable", sys.executable)
DATA = TESTS / "data"
RESPONSES = DATA / "known-defect-responses.json"
"""The phase 1 observations with three synthetic mismatches."""
DECLARATIONS = DATA / "known-defects.json"
"""Exact, reviewed, required declarations of the three synthetic mismatches."""
PASSING = DATA / "phase-1-responses.json"
"""The phase 1 observations, which pass every check."""

REPORT_1 = "urn:opentlv:probe:schema:report:5"
REPORT_2 = "urn:opentlv:probe:schema:report:5"
DECLARED = {"fixed.flat.000003/decode": 0, "fixed.flat.000005/decode": 1, "fixed.flat.000016/decode": 2}
"""The checks with a synthetic mismatch and the index of their declaration."""
CHECK_IDS = [f"fixed.flat.{serial:06d}/decode" for serial in range(1, 19)]
UNSUPPORTED = {"status": "unsupported", "cause": "limit", "limit": "value-length"}
"""A response for a limit that the stub's handshake declares: no evidence, and no support conflict."""


def validator(version: int) -> Draft202012Validator:
    schema = files("opentlv_probe") / "report" / "schemas" / f"report-{version}.schema.json"
    return Draft202012Validator(json.loads(schema.read_bytes()), format_checker=Draft202012Validator.FORMAT_CHECKER)


VALIDATORS = {REPORT_1: validator(5)}


class Run(NamedTuple):
    code: int
    stderr: str
    report: dict[str, Any]
    wire: bytes


def load(path: Path) -> Any:
    value = json.loads(path.read_bytes())
    return value


class KnownDefectCliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # The CLI guide exercises the declarations against the full pin. These
        # policy variations use the 18-case projection and its own content hash.
        directory = tempfile.TemporaryDirectory(prefix="probe-policy-fixture-")
        cls.addClassCleanup(directory.cleanup)
        cls.fixture_declarations = Path(directory.name) / "known-defects.json"
        snapshot = load_snapshot(SNAPSHOT)
        assert snapshot.usable and snapshot.inputs
        document = load(DECLARATIONS)
        for declaration in document["declarations"]:
            declaration["snapshot_sha256"] = snapshot.inputs.content
        cls.fixture_declarations.write_bytes(json.dumps(document, indent=2).encode())

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-known-defects-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def write(self, name: str, value: Any) -> Path:
        path = self.directory / name
        path.write_text(json.dumps(value, indent=2), encoding="utf-8")
        return path

    def responses(self, changes: dict[str, dict[str, Any] | None]) -> Path:
        """Copy the synthetic responses; a check maps to a new response or, with None, to no entry."""
        entries = []
        for check_id, entry in zip(CHECK_IDS, load(RESPONSES), strict=True):
            if check_id in changes:
                if changes[check_id] is None:
                    continue
                entry = dict(entry, response=changes[check_id])
            entries.append(entry)
        return self.write("responses.json", entries)

    def declarations(self, **members: Any) -> tuple[Path, dict[str, Any]]:
        """Copy the declarations with the given members replaced in each of them."""
        document = load(self.fixture_declarations)
        for declaration in document["declarations"]:
            declaration.update(copy.deepcopy(members))
        return self.write("declarations.json", document), document

    def run_cli(self, responses: Path, known_defects: Path | None, mode: str, options: tuple[str, ...]) -> Run:
        report = self.directory / "report.json"
        record = self.directory / "stdin.jsonl"
        declared = () if known_defects is None else ("--known-defects", str(known_defects))
        stub = [PYTHON, "-I", str(STUB), mode, f"responses={responses}", f"record={record}"]
        args = ["run", "--corpus", str(SNAPSHOT), "--report", str(report), *options, *declared, "--", *stub]
        run = subprocess.run([INSTALLED_CLI, *args], cwd=self.directory, capture_output=True, text=True, timeout=90)
        document = load(report)
        wire = record.read_bytes()
        report.unlink()
        record.unlink()

        VALIDATORS[document["schema"]].validate(document)
        self.assertIsNone(report_error(document))
        self.assertEqual(document["schema"], REPORT_1 if known_defects is None else REPORT_2)
        self.assertEqual(document["reproduction"]["command"], ["opentlv-probe", *args])
        self.assertEqual(document["ci"]["exit_code"], run.returncode, run.stderr)
        reasons = ", ".join(document["ci"]["reasons"]) or "none"
        self.assertIn(f"(exit code {run.returncode}); reasons: {reasons}", run.stderr)
        return Run(run.returncode, run.stderr, document, wire)

    def policy(
        self,
        responses: Path,
        known_defects: Path,
        *,
        mode: str = "scripted",
        options: tuple[str, ...] = (),
    ) -> tuple[Run, Run]:
        """Run without and with the declarations and check that only the policy differs."""
        plain = self.run_cli(responses, None, mode, options)
        declared = self.run_cli(responses, known_defects, mode, options)
        self.assertEqual(plain.wire, declared.wire)
        for document in load(known_defects)["declarations"]:
            self.assertNotIn(document["finding"].encode(), declared.wire)

        recorded = declared.report["known_defects"]
        self.assertEqual(recorded["path"], str(known_defects))
        self.assertEqual(recorded["schema"], "urn:opentlv:probe:schema:known-defects:2")
        self.assertEqual(recorded["sha256"], hashlib.sha256(known_defects.read_bytes()).hexdigest())
        self.assertEqual(recorded["declarations"], load(known_defects)["declarations"])
        for name in ("corpus", "selection"):
            self.assertEqual(plain.report[name], declared.report[name])
        for old, new in zip(plain.report["implementations"], declared.report["implementations"], strict=True):
            for name in ("adapter", "implementation", "command", "session", "handshake"):
                self.assertEqual(old[name], new[name])
            counts = {name: value for name, value in new["counts"].items() if name not in ("known", "unresolved")}
            self.assertEqual({name: old["counts"][name] for name in counts}, counts)
            for before, after in zip(old["checks"], new["checks"], strict=True):
                self.assertEqual(
                    {name: value for name, value in before.items() if name not in ("disposition", "declaration")},
                    {name: value for name, value in after.items() if name not in ("disposition", "declaration")},
                )
        return plain, declared

    def assertResult(self, run: Run, code: int, *reasons: str) -> dict[str, Any]:
        self.assertEqual(run.code, code, run.stderr)
        self.assertEqual(run.report["ci"]["reasons"], list(reasons))
        (implementation,) = run.report["implementations"]
        self.assertEqual(implementation["implementation"], {"name": "stub-implementation", "version": "0"})
        self.assertEqual([check["check_id"] for check in implementation["checks"]], CHECK_IDS)
        return implementation

    def assertOutcomes(self, implementation: dict[str, Any], *outcomes: tuple[str, str | None]) -> None:
        found = [(item["outcome"], item["cause"]) for item in implementation["declarations"]]
        self.assertEqual(found, list(outcomes))
        self.assertEqual([item["index"] for item in implementation["declarations"]], list(range(len(outcomes))))
        for check in implementation["checks"]:
            self.assertEqual(check["declaration"], DECLARED.get(check["check_id"]))

    def dispositions(self, implementation: dict[str, Any]) -> dict[str, str | None]:
        checks = implementation["checks"]
        return {check["check_id"]: check["disposition"] for check in checks if check["check_id"] in DECLARED}

    def test_inputs_declare_the_synthetic_mismatches_exactly(self) -> None:
        passing, synthetic, document = load(PASSING), load(RESPONSES), load(self.fixture_declarations)
        changed = [
            check_id
            for check_id, old, new in zip(CHECK_IDS, passing, synthetic, strict=True)
            if old["subject"] != new["subject"] or old["response"] != new["response"]
        ]
        self.assertEqual(changed, list(DECLARED))
        for declaration in document["declarations"]:
            index = CHECK_IDS.index(declaration["check_id"])
            self.assertEqual(passing[index]["subject"], synthetic[index]["subject"])
            response = {"status": "completed", "observation": declaration["observation"]}
            self.assertEqual(synthetic[index]["response"], response)
            self.assertEqual(declaration["implementation"], {"name": "stub-implementation", "version": "0"})
            self.assertEqual((declaration["review"]["status"], declaration["required"]), ("reviewed", True))

    def test_synthetic_mismatches_are_known_with_exact_reviewed_declarations(self) -> None:
        plain, declared = self.policy(RESPONSES, self.fixture_declarations)
        implementation = self.assertResult(plain, 3, "unresolved-mismatch")
        verdicts = {check["check_id"]: check["verdict"] for check in implementation["checks"]}
        self.assertEqual([check_id for check_id, verdict in verdicts.items() if verdict == "fail"], list(DECLARED))
        self.assertEqual(set(self.dispositions(implementation).values()), {"unresolved"})

        implementation = self.assertResult(declared, 0)
        self.assertOutcomes(implementation, *[("matched", None)] * 3)
        self.assertEqual(set(self.dispositions(implementation).values()), {"known"})
        observations = [load(self.fixture_declarations)["declarations"][index]["observation"] for index in DECLARED.values()]
        checks = [check for check in implementation["checks"] if check["check_id"] in DECLARED]
        self.assertEqual([check["response"]["observation"] for check in checks], observations)
        self.assertEqual({check["verdict"] for check in checks}, {"fail"})
        self.assertNotEqual(checks[0]["differences"], [])
        counts = implementation["counts"]
        names = ("judged", "pass", "fail", "known", "unresolved")
        self.assertEqual([counts[name] for name in names], [18, 15, 3, 3, 0])
        summary = "18 judged, 15 passed, 3 failed, 0 unsupported, 0 not applicable, 0 errors, 3 known, 0 unresolved"
        self.assertIn(summary, declared.stderr)
        self.assertIn("declarations: 3 matched, 0 stale, 0 missing evidence, 0 out of scope", declared.stderr)
        self.assertNotIn("declaration: ", declared.stderr)

    def test_member_order_does_not_change_an_exact_match(self) -> None:
        document = load(self.fixture_declarations)
        for declaration in document["declarations"]:
            for name in ("observation", "implementation"):
                declaration[name] = dict(reversed(declaration[name].items()))
        reordered = {"declarations": [dict(reversed(item.items())) for item in document["declarations"]]}
        reordered["schema"] = document["schema"]
        _, declared = self.policy(RESPONSES, self.write("reordered.json", reordered))
        self.assertOutcomes(self.assertResult(declared, 0), *[("matched", None)] * 3)

    def test_proposed_declarations_leave_the_findings_unresolved(self) -> None:
        path, _ = self.declarations(review={"status": "proposed"}, required=False)
        _, declared = self.policy(RESPONSES, path)
        implementation = self.assertResult(declared, 3, "unresolved-mismatch")
        self.assertOutcomes(implementation, *[("matched", None)] * 3)
        self.assertEqual(set(self.dispositions(implementation).values()), {"unresolved"})
        self.assertEqual([implementation["counts"][name] for name in ("known", "unresolved")], [0, 3])

    def test_fixed_defects_make_the_declarations_stale(self) -> None:
        for required, code, reasons in ((True, 1, ("stale-declaration",)), (False, 0, ())):
            with self.subTest(required=required):
                path, document = self.declarations(required=required)
                plain, declared = self.policy(PASSING, path)
                self.assertResult(plain, 0)
                implementation = self.assertResult(declared, code, *reasons)
                self.assertOutcomes(implementation, *[("stale", "passed")] * 3)
                self.assertEqual({check["verdict"] for check in implementation["checks"]}, {"pass"})
                self.assertEqual(set(self.dispositions(implementation).values()), {None})
                label = "required" if required else "not required"
                for index, declaration in enumerate(document["declarations"]):
                    named = f"{index}: {declaration['finding']}: {declaration['check_id']}"
                    self.assertIn(f"declaration: {named}: stale (passed), {label}", declared.stderr)

    def test_changed_observations_are_unresolved_mismatches(self) -> None:
        changes = {
            "a rejection in place of an acceptance": (
                "fixed.flat.000003/decode",
                {"outcome": "reject", "reason": "truncated.value"},
            ),
            "a rejection without its reason": ("fixed.flat.000005/decode", {"outcome": "reject"}),
            "another acceptance": (
                "fixed.flat.000016/decode",
                {"outcome": "accept", "elements": [{"tag": "10", "value": "ab"}, {"tag": "30", "value": "cd"}]},
            ),
        }
        for name, (check_id, observation) in changes.items():
            responses = self.responses({check_id: {"status": "completed", "observation": observation}})
            for required, code, reasons in (
                (True, 1, ("stale-declaration", "unresolved-mismatch")),
                (False, 3, ("unresolved-mismatch",)),
            ):
                with self.subTest(name, required=required):
                    path, _ = self.declarations(required=required)
                    plain, declared = self.policy(responses, path)
                    self.assertResult(plain, 3, "unresolved-mismatch")
                    implementation = self.assertResult(declared, code, *reasons)
                    expected = [("matched", None)] * 3
                    expected[DECLARED[check_id]] = ("stale", "observation-changed")
                    self.assertOutcomes(implementation, *expected)
                    dispositions = self.dispositions(implementation)
                    self.assertEqual(dispositions.pop(check_id), "unresolved")
                    self.assertEqual(set(dispositions.values()), {"known"})
                    check = implementation["checks"][CHECK_IDS.index(check_id)]
                    self.assertEqual((check["verdict"], check["response"]["observation"]), ("fail", observation))

    def test_a_revised_definition_makes_a_declaration_stale(self) -> None:
        document = load(self.fixture_declarations)
        document["declarations"][0]["digest"] = "sha256:" + "0" * 64
        _, declared = self.policy(RESPONSES, self.write("revised.json", document))
        implementation = self.assertResult(declared, 1, "stale-declaration", "unresolved-mismatch")
        self.assertOutcomes(implementation, ("stale", "digest-changed"), ("matched", None), ("matched", None))
        self.assertEqual(list(self.dispositions(implementation).values()), ["unresolved", "known", "known"])
        line = "declaration: 0: SYN-001: fixed.flat.000003/decode: stale (digest-changed), required"
        self.assertIn(line, declared.stderr)

    def test_unsupported_checks_are_missing_evidence(self) -> None:
        responses = self.responses({"fixed.flat.000005/decode": UNSUPPORTED})
        for required, code, reasons in ((True, 1, ("missing-evidence",)), (False, 0, ())):
            with self.subTest(required=required):
                path, _ = self.declarations(required=required)
                plain, declared = self.policy(responses, path)
                self.assertResult(plain, 3, "unresolved-mismatch")
                implementation = self.assertResult(declared, code, *reasons)
                self.assertOutcomes(implementation, ("matched", None), ("missing-evidence", None), ("matched", None))
                check = implementation["checks"][4]
                found = (check["verdict"], check["disposition"], check["support_conflict"])
                self.assertEqual(found, ("unsupported", None, False))
                self.assertEqual(implementation["counts"]["judged"], 17)

    def test_execution_faults_are_never_tolerated(self) -> None:
        # Without an entry for a subject, the scripted stub answers bad-request and the session continues.
        bad_request = self.responses({"fixed.flat.000005/decode": None})
        session_failed = ("session-failed", "execution-error", "no-judged-checks")
        faults = {
            "bad-request": (
                bad_request, "scripted", (), ("execution-error",), ["matched", "missing-evidence", "matched"]
            ),
            "crash": (RESPONSES, "crash", (), session_failed, ["missing-evidence"] * 3),
            "timeout": (RESPONSES, "hang", ("--response-timeout", "0.5"), session_failed, ["missing-evidence"] * 3),
        }
        for name, (responses, mode, options, failures, outcomes) in faults.items():
            for required in (True, False):
                with self.subTest(name, required=required):
                    path, _ = self.declarations(required=required)
                    plain, declared = self.policy(responses, path, mode=mode, options=options)
                    reasons = failures + (("missing-evidence",) if required else ())
                    implementation = self.assertResult(declared, 1, *reasons)
                    self.assertOutcomes(implementation, *[(outcome, None) for outcome in outcomes])
                    self.assertEqual(implementation["counts"]["known"], outcomes.count("matched"))
                    errors = [check for check in implementation["checks"] if check["verdict"] == "error"]
                    self.assertNotEqual(errors, [])
                    self.assertEqual({check["disposition"] for check in errors}, {None})
                    self.assertEqual(plain.report["ci"]["exit_code"], 1)
                    self.assertTrue(set(failures) <= set(plain.report["ci"]["reasons"]))


if __name__ == "__main__":
    unittest.main()

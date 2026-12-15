# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Run the installed console script against the reviewed phase 1 snapshot."""

import json
import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path

from jsonschema import Draft202012Validator

from helpers import CORPUS_REVISION, SNAPSHOT


class PhaseOneTest(unittest.TestCase):
    def test_checkout_contains_the_reviewed_inputs(self) -> None:
        # A checkout may have unrelated documentation changes. Compare all
        # consumed paths with the pin, including files added to case directories.
        paths = ["registry.json", "lifecycle.json", "schemas", "fixed/cases", "examples/cases", "examples/lifecycle.json"]
        tracked = subprocess.run(
            ["git", "diff", "--exit-code", "--name-only", CORPUS_REVISION, "--", *paths],
            cwd=SNAPSHOT, capture_output=True, text=True,
        )
        self.assertEqual(tracked.returncode, 0, tracked.stderr or tracked.stdout)
        extra = subprocess.check_output(["git", "ls-files", "--others", "--", *paths], cwd=SNAPSHOT, text=True)
        self.assertEqual(extra, "")

    def test_pinned_conformance_run(self) -> None:
        scripts = Path(sysconfig.get_path("scripts"))
        cli = scripts / ("opentlv-probe.exe" if os.name == "nt" else "opentlv-probe")
        tests = Path(__file__).resolve().parent
        responses = tests / "data" / "phase-1-responses.json"
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "report.json"
            record = Path(directory) / "requests.jsonl"
            args = [
                "run", "--corpus", str(SNAPSHOT), "--report", str(report), "--",
                getattr(sys, "_base_executable", sys.executable), "-I", str(tests / "stub_adapter.py"),
                "scripted", f"responses={responses}", f"record={record}",
            ]
            run = subprocess.run([cli, *args], cwd=directory, capture_output=True, text=True, timeout=90)
            self.assertEqual(run.returncode, 0, run.stderr)
            document = json.loads(report.read_bytes())
            wire = [json.loads(line) for line in record.read_bytes().splitlines()]

        schema = files("opentlv_probe") / "report" / "schemas" / "report-1.schema.json"
        validator = Draft202012Validator(json.loads(schema.read_bytes()), format_checker=Draft202012Validator.FORMAT_CHECKER)
        validator.validate(document)
        self.assertEqual(document["schema"], "urn:opentlv:probe:schema:report:1")
        self.assertTrue(document["corpus"]["conformance_evidence"])
        self.assertEqual(document["corpus"]["defects"], [])
        self.assertEqual(document["reproduction"]["command"], ["opentlv-probe", *args])
        self.assertEqual(document["ci"], {"result": "success", "exit_code": 0, "reasons": []})
        (implementation,) = document["implementations"]
        self.assertEqual(implementation["session"]["protocol"]["selected"], 1)
        self.assertEqual(implementation["implementation"]["name"], "stub-implementation")
        counts = implementation["counts"]
        self.assertEqual([counts[key] for key in ("selected", "attempted", "judged", "pass")], [18] * 4)
        checks = implementation["checks"]
        self.assertEqual([c["check_id"] for c in checks], [f"fixed.flat.{i:06d}/decode" for i in range(1, 19)])
        self.assertEqual([c["reason_match"] for c in checks[11:]], ["exact"] * 7)
        self.assertEqual(wire[0], {"type": "hello", "versions": [1]})
        observations = json.loads(responses.read_bytes())
        for check, request, entry in zip(checks, wire[1:], observations, strict=True):
            with self.subTest(check=check["check_id"]):
                self.assertEqual(check["state"], "active")
                self.assertEqual(check["verdict"], "pass")
                self.assertRegex(check["digest"], r"^sha256:[0-9a-f]{64}$")
                self.assertEqual(request, {"type": "request", "id": check["request_id"], **entry["subject"]})
                self.assertEqual(check["response"]["observation"], entry["response"]["observation"])

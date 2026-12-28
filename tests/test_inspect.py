# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The `validate` and `inspect` commands on saved reports, without a Corpus or an adapter.

`data/reports/` holds one report of each version with its expected views.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

from test_reader import DATA, REPORTS, S, encode, session

from opentlv_probe.cli import main

SAVED = DATA / "reports"
CHECKS = {1: "demo.flat.000001/first", 2: "demo.flat.000002/decode"}

# Refuses connections and child processes before the command line runs.
OFFLINE = """\
import sys
def refuse(event, arguments):
    if event.startswith("socket.") or event in ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn"):
        raise SystemExit(f"not offline: {event}")
    if event == "open" and isinstance(arguments[1], str) and set(arguments[1]) & set("wax+"):
        raise SystemExit(f"opened for writing: {arguments[0]}")
from opentlv_probe.cli import main
sys.addaudithook(refuse)
raise SystemExit(main())
"""


def run(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(list(arguments), out, err)
    return code, out.getvalue(), err.getvalue()


class InspectTestCase(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-inspect-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def write(self, document: Any) -> str:
        path = self.directory / "report.json"
        path.write_bytes(encode(document))
        return str(path)


class SavedReportTest(InspectTestCase):
    def test_views_equal_the_expected_output(self) -> None:
        # Real processes, so that the encoding and the line endings are checked too.
        environment = {name: value for name, value in os.environ.items() if name != "OPENTLV_CORPUS"}
        for version, check_id in CHECKS.items():
            source = SAVED / f"report-{version}.json"
            path = self.directory / source.name
            shutil.copyfile(source, path)
            before = path.stat()
            for name, options in (("run", []), ("check", ["--check", check_id])):
                with self.subTest(version=version, view=name):
                    result = subprocess.run(
                        [sys.executable, "-c", OFFLINE, "inspect", path.name, *options],
                        cwd=self.directory,
                        env=environment,
                        capture_output=True,
                        timeout=60,
                    )
                    self.assertEqual((result.returncode, result.stderr), (0, b""))
                    expected = (SAVED / f"report-{version}.{name}.txt").read_bytes()
                    self.assertEqual(result.stdout.decode("utf-8"), expected.decode("utf-8"))
            self.assertEqual(path.read_bytes(), source.read_bytes())
            self.assertEqual(path.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(sorted(item.name for item in self.directory.iterdir()), ["report-1.json", "report-2.json"])

    def test_the_exit_code_is_not_the_recorded_result(self) -> None:
        for name, document in REPORTS.items():
            with self.subTest(name):
                path, ci = self.write(document), document["ci"]
                code, out, err = run("validate", path)
                self.assertEqual((code, err), (0, ""))
                version = document["schema"][-1]
                self.assertEqual(
                    out,
                    f"valid: report version {version}, recorded CI result {ci['result']} (exit code {ci['exit_code']})\n",
                )
                code, out, err = run("inspect", path)
                self.assertEqual((code, err), (0, ""))
                self.assertIn(f"\n  result: {ci['result']}\n  exit_code: {ci['exit_code']}\n", out)

    def test_every_check_has_a_view(self) -> None:
        for name, document in REPORTS.items():
            path = self.write(document)
            for item in (check for part in document["implementations"] for check in part["checks"]):
                with self.subTest(report=name, check=item["check_id"]):
                    code, out, err = run("inspect", path, "--check", item["check_id"])
                    self.assertEqual((code, err), (0, ""))
                    self.assertIn(f"\n  execution status: {item['execution']['status']}\n", out)
                    self.assertIn(f"\n  verdict: {item['verdict']}\n", out)


class ViewTest(InspectTestCase):
    def view(self, document: Any, *options: str) -> str:
        code, out, err = run("inspect", self.write(document), *options)
        self.assertEqual((code, err), (0, ""))
        return out

    def test_absent_information_is_not_zero(self) -> None:
        first, second = self.view(REPORTS["success-v1"]), self.view(REPORTS["success-v2"])
        self.assertIn("\n    known: not recorded\n    unresolved: not recorded\n", first)
        self.assertIn("\n  known findings: not recorded\n", first)
        self.assertIn("\nDeclarations: not recorded\n", first)
        self.assertIn("\n    known: 0\n    unresolved: 0\n", second)
        self.assertIn("\n  known findings: []\n", second)
        self.assertIn("\n    judged: 0\n", self.view(REPORTS["zero-judged-v1"]))
        self.assertIn("\n  exit_status: null (the adapter did not start)\n", self.view(REPORTS["start-failed"]))
        timeout = self.view(REPORTS["timeout"])
        self.assertIn("\n  exit_status: null (Probe terminated the adapter)\n", timeout)

    def test_a_report_without_a_session(self) -> None:
        out = self.view(REPORTS["unusable-collection"])
        self.assertIn("\nSessions: []\n", out)
        self.assertNotIn("judged:", out)

    def test_known_findings_explain_a_successful_result(self) -> None:
        out = self.view(REPORTS["known-defects-v2"])
        self.assertIn(f'    {S}/checks/0: "demo.flat.000001/first", verdict fail, disposition known, declaration 0\n', out)

    def test_text_of_the_report_cannot_imitate_a_field(self) -> None:
        document = json.loads(json.dumps(REPORTS["success-v1"]))
        session(document)["session"]["detail"] = "x\n  result: success\u202e\x1b[2J"
        out = self.view(document)
        self.assertIn('    detail: "x\\n  result: success\\u202e\\u001b[2J"\n', out)
        self.assertEqual(out.count("\n  result: "), 1)


class ExitCodeTest(InspectTestCase):
    def test_invalid_report(self) -> None:
        document = json.loads(json.dumps(REPORTS["success-v1"]))
        session(document)["counts"]["judged"] = 7
        path = self.write(document)
        # An invalid report takes precedence over an unknown check.
        for arguments in (["validate", path], ["inspect", path], ["inspect", path, "--check", "demo.flat.000099/x"]):
            code, out, err = run(*arguments)
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(
                err,
                f"{path}: report.count: {S}/counts/judged: "
                "recorded 7, but 8 checks have the verdict pass or fail\n",
            )

    def test_unsupported_report(self) -> None:
        path = self.write({"schema": "urn:opentlv:probe:schema:report:3"})
        code, out, err = run("validate", path)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("report.unsupported: /schema: ", err)

    def test_misuse(self) -> None:
        path = self.write(REPORTS["success-v1"])
        for arguments in (
            ["validate"],
            ["inspect"],
            ["validate", str(self.directory)],
            ["validate", str(self.directory / "missing.json")],
            ["validate", path, "--check", CHECKS[1]],
            ["inspect", path, "--check", "demo.flat.000001"],
            ["inspect", path, "--check", "demo.flat.000001/first\n"],
            ["inspect", path, "--check", "demo.flat.000099/decode"],
        ):
            with self.subTest(arguments), unittest.mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(run(*arguments)[:2], (2, ""))

    def test_output_that_cannot_be_written(self) -> None:
        class Full(io.StringIO):
            def write(self, text: str) -> int:
                raise OSError("no space left")

        err = io.StringIO()
        path = self.write(REPORTS["success-v1"])
        for command in ("validate", "inspect"):
            self.assertEqual(main([command, path], Full(), err), 1)
        self.assertIn("cannot write the output: no space left", err.getvalue())

    def test_a_closed_pipe(self) -> None:
        # The exit code must survive the flush of the interpreter at its exit.
        path = self.write(REPORTS["success-v1"])
        reading, writing = os.pipe()
        os.close(reading)
        try:
            result = subprocess.run(
                [sys.executable, "-m", "opentlv_probe", "inspect", path],
                stdout=writing,
                stderr=subprocess.PIPE,
                timeout=60,
            )
        finally:
            os.close(writing)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"cannot write the output", result.stderr)


if __name__ == "__main__":
    unittest.main()

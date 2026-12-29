# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The `validate` and `inspect` commands on saved reports, without a Corpus or an adapter.

`data/reports/` holds one report of each version, and one with special
characters, with their expected views.
"""

from __future__ import annotations

import io
import json
import os
import re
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
from opentlv_probe.reader import read_report
from opentlv_probe.views import check_view, run_view

SAVED = DATA / "reports"
CHECKS = {1: "demo.flat.000001/first", 2: "demo.flat.000002/decode", 3: "demo.flat.000003/find-last", 4: "demo.flat.000002/decode"}
SPECIAL = "demo.flat.000009/decode"
"""A check of `report-special.json`, whose text contains Markdown, HTML, and control characters."""

MARKDOWN = ("--format", "markdown")
# A code span that neither contains a backtick nor touches another one.
CODE = re.compile(r"(?<!`)`[^`]+`(?!`)")
# What the views write outside of code spans: headings, list items, table rows, and labels.
STRUCTURE = re.compile(r"(#{1,3} |(  )*- |\| )?[A-Za-z0-9_.,:()\[\] |-]*")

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
        for version, check_id in {**CHECKS, "special": SPECIAL}.items():
            source = SAVED / f"report-{version}.json"
            path = self.directory / source.name
            shutil.copyfile(source, path)
            before = path.stat()
            views = {"run.md": [*MARKDOWN], "check.md": ["--check", check_id, *MARKDOWN]}
            if version != "special":
                views |= {"run.txt": [], "check.txt": ["--check", check_id]}
            for name, options in views.items():
                with self.subTest(version=version, view=name):
                    result = subprocess.run(
                        [sys.executable, "-c", OFFLINE, "inspect", path.name, *options],
                        cwd=self.directory,
                        env=environment,
                        capture_output=True,
                        timeout=60,
                    )
                    self.assertEqual((result.returncode, result.stderr), (0, b""))
                    expected = (SAVED / f"report-{version}.{name}").read_bytes()
                    self.assertEqual(result.stdout.decode("utf-8"), expected.decode("utf-8"))
            self.assertEqual(path.read_bytes(), source.read_bytes())
            self.assertEqual(path.stat().st_mtime_ns, before.st_mtime_ns)
        names = ["report-1.json", "report-2.json", "report-3.json", "report-4.json", "report-special.json"]
        self.assertEqual(sorted(item.name for item in self.directory.iterdir()), names)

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

    def test_groups_are_shown_only_where_they_are_recorded(self) -> None:
        for name in ("success-v1", "success-v2"):
            out = self.view(REPORTS[name])
            self.assertIn("\n  groups: not recorded\n  not_judged: not recorded\n", out)
            check_id = session(REPORTS[name])["checks"][0]["check_id"]
            self.assertIn("\n  standard: not recorded\n", self.view(REPORTS[name], "--check", check_id))
        document = json.loads(json.dumps(REPORTS["editions-v3"]))
        session(document).update(checks=[], groups=[], not_judged=[])
        session(document)["counts"] = dict.fromkeys(session(document)["counts"], 0)
        session(document)["declarations"] = []
        document["known_defects"] = None
        document["selection"]["checks"] = 0
        document["ci"] = {"result": "failure", "exit_code": 1, "reasons": ["no-judged-checks"]}
        out = self.view(document)
        self.assertIn("\nDeclarations: null (no known-defect document was given)\n", out)
        self.assertIn("\n  groups: []\n  not_judged: []\n  checks: []\n", out)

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


class MarkdownTest(InspectTestCase):
    views: list[tuple[dict[str, Any], str | None, str, str]]
    """Each report and check with its text view and its Markdown view."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.views = []
        special = json.loads((SAVED / "report-special.json").read_bytes())
        for document in (*REPORTS.values(), special):
            report = read_report(encode(document))
            cls.views.append((document, None, run_view(report), run_view(report, markdown=True)))
            for item in document["implementations"][0]["checks"] if document["implementations"] else []:
                check_id = item["check_id"]
                text, markdown = check_view(report, check_id), check_view(report, check_id, markdown=True)
                cls.views.append((document, check_id, text, markdown))

    def test_text_of_the_report_is_only_in_code_spans(self) -> None:
        for *_, markdown in self.views:
            for line in markdown.split("\n"):
                rest = CODE.sub("", line)
                self.assertIsNotNone(STRUCTURE.fullmatch(rest), line)
                if line.startswith("|"):
                    self.assertNotIn("|", "".join(CODE.findall(line)))

    def test_markdown_has_the_values_of_the_text_view_in_order(self) -> None:
        for *_, text, markdown in self.views:
            # Only Markdown says why checks were not judged.
            added = r"### Checks not judged\n.*?\n(?=## )|- checks not judged: `[^\n]*\n"
            shared = re.sub(added, "", markdown, flags=re.DOTALL)
            self.assertNotIn("not judged", shared)
            position = 0
            for value in CODE.findall(shared):
                value = value[1:-1].replace("\\u0060", "`").replace("\\u007c", "|")
                found = text.find(value, position)
                self.assertGreaterEqual(found, 0, value)
                position = found + len(value)

    def test_checks_not_judged(self) -> None:
        for document, check_id, _, markdown in self.views:
            if check_id is not None:
                continue
            sections = markdown.split("### Checks not judged\n")[1:]
            expected = [
                [f'`"{item["check_id"]}"`' for item in part["checks"] if item["verdict"] not in ("pass", "fail")]
                for part in document["implementations"]
            ]
            found = [re.findall(r"^\| (`\S+`) ", section, re.MULTILINE) for section in sections]
            self.assertEqual(found, [checks for checks in expected if checks])
        out = run("inspect", self.write(REPORTS["unsupported-responses"]), *MARKDOWN)[1]
        for item in session(REPORTS["unsupported-responses"])["checks"]:
            limit = f'"{item["response"]["limit"]}"' if "limit" in item["response"] else "not recorded"
            cause = item["response"]["cause"]
            row = f'| `"{item["check_id"]}"` | `unsupported` | `applicable` | `"{cause}"` | `{limit}` |\n'
            self.assertIn(row, out)


class ExitCodeTest(InspectTestCase):
    def test_invalid_report(self) -> None:
        document = json.loads(json.dumps(REPORTS["success-v1"]))
        session(document)["counts"]["judged"] = 7
        path = self.write(document)
        # An invalid report takes precedence over an unknown check.
        for arguments in (
            ["validate", path],
            ["inspect", path],
            ["inspect", path, *MARKDOWN],
            ["inspect", path, "--check", "demo.flat.000099/x"],
        ):
            code, out, err = run(*arguments)
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(
                err,
                f"{path}: report.count: {S}/counts/judged: "
                "recorded 7, but 8 checks have the verdict pass or fail\n",
            )

    def test_unsupported_report(self) -> None:
        path = self.write({"schema": "urn:opentlv:probe:schema:report:5"})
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
            ["validate", path, *MARKDOWN],
            ["inspect", path, "--format", "html"],
            ["inspect", path, "--check", "demo.flat.000099/decode", *MARKDOWN],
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

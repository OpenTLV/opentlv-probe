# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Run every example of `docs/comparison-guide.md` with the installed command on the saved workflow reports.

The test takes the commands, the exit codes, and the quoted output from the
guide. `EXPECTED` states what each comparison must find, independently of
the implementation. The examples of the section about TestLab use invented
report names and are not run.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import comparison_workflows
from helpers import INSTALLED_CLI

from opentlv_probe.compare import comparison_error
from opentlv_probe.reader import read_report
from opentlv_probe.views import comparison_view

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "docs" / "comparison-guide.md").read_text(encoding="utf-8")
GUIDE = TEXT.split("\n## Use in TestLab\n")[0]
EXAMPLE = re.compile(
    r"^```(sh|python)\n(.*?)^```\n\n(?:Exit code (\d)|It prints:)(.*?)(?=^```(?:sh|python)$|^## |\Z)",
    re.MULTILINE | re.DOTALL,
)
QUOTED = re.compile(r"^```text\n(.*?)^```", re.MULTILINE | re.DOTALL)
WORKFLOWS = "tests/data/comparisons/workflows"

# The verdict, observation, reason match, and disposition of a shared judged check.
SAME = ("all-pass", "identical", None, None)
SAME_REASON = ("all-pass", "identical", "same", None)
SAME_FINDING = ("all-fail", "identical", None, "same")
NOW_KNOWN = ("all-fail", "identical", None, "different")
LESS_SPECIFIC = ("all-pass", "reason-only", "different", None)
ALTERNATIVES = ("all-pass", "different", None, None)
MIXED = ("mixed", "different", None, None)
# The matching and the support of every other entry.
UNSUPPORTED = ("common", "same")
SUPPORT = ("common", "different")
CHANGED = ("definition-changed", None)
PARTIAL = ("partial", None)

EXPECTED: dict[str, list[tuple[int, tuple[str | None, ...]]]] = {
    "platforms": [
        (2, SAME), (3, SAME_FINDING), (4, SAME_REASON), (5, SAME_REASON), (7, SAME_REASON), (9, UNSUPPORTED),
    ],
    "implementations": [
        (2, SAME), (3, SAME_FINDING), (4, LESS_SPECIFIC), (5, SAME_REASON), (7, ALTERNATIVES), (9, UNSUPPORTED),
    ],
    "versions": [(2, MIXED), (3, MIXED), (4, LESS_SPECIFIC), (5, SUPPORT), (7, SAME_REASON), (9, UNSUPPORTED)],
    "policy": [
        (2, SAME), (3, NOW_KNOWN), (4, SAME_REASON), (5, SAME_REASON), (7, SAME_REASON), (9, UNSUPPORTED),
    ],
    "overlap": [
        (2, CHANGED), (2, CHANGED), (3, PARTIAL), (4, PARTIAL), (5, PARTIAL), (6, PARTIAL), (7, SAME), (9, PARTIAL),
    ],
    "nothing": [(2, SUPPORT), (3, SUPPORT), (4, SUPPORT), (5, SUPPORT), (7, SUPPORT), (9, UNSUPPORTED)],
    "three": [(2, MIXED), (3, MIXED), (4, LESS_SPECIFIC), (5, SUPPORT), (7, ALTERNATIVES), (9, UNSUPPORTED)],
}
"""What the reviewed comparisons must find for each entry, by the number of its case."""

CHANGES: dict[str, list[tuple[str | None, ...]]] = {
    "versions": [
        ("regression", None, None),
        ("improvement", None, None),
        ("unchanged", "less-specific", None),
        ("support-lost", None, None),
        ("unchanged", None, None),
        ("not-judged", None, None),
    ],
    "policy": [
        ("unchanged", None, None),
        ("unchanged", None, "now-known"),
        ("unchanged", None, None),
        ("unchanged", None, None),
        ("unchanged", None, None),
        ("not-judged", None, None),
    ],
}
"""The change, and the changes of the reason match and the disposition, of each entry."""

REFUSED = {
    "refused-duplicate": "report.identity: /implementations/0/checks/1/check_id",
    "refused-sessions": "the report has 2 sessions",
    "refused-example": "the report has the collection example",
}


class ComparisonGuideTest(unittest.TestCase):
    directory: Path
    commands: dict[str, list[str]]
    results: dict[str, tuple[subprocess.CompletedProcess[str], str, str]]
    """Each result with the stated exit code and the text after the example, by the name of the output."""

    @classmethod
    def setUpClass(cls) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-comparison-guide-")
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        shutil.copytree(ROOT / WORKFLOWS, cls.directory / WORKFLOWS)
        cls.commands, cls.results = {}, {}
        for language, text, stated, after in EXAMPLE.findall(GUIDE):
            if language == "python":
                name, stated, command = "python", "0", [sys.executable, "-c", text]
            else:
                program, *arguments = shlex.split(text)
                assert program == "opentlv-probe", text
                name = Path(arguments[arguments.index("--json") + 1]).stem
                command = [str(INSTALLED_CLI), *arguments]
            assert name not in cls.results, f"two examples write {name}"
            result = cls.execute(command)
            cls.commands[name], cls.results[name] = command, (result, stated, after)

    @classmethod
    def execute(cls, command: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(command, cwd=cls.directory, capture_output=True, text=True, encoding="utf-8", timeout=90)

    def artifact(self, name: str) -> dict[str, Any]:
        return json.loads((self.directory / f"{name}.json").read_bytes())

    def test_every_example_has_the_stated_exit_code_and_output(self) -> None:
        self.assertEqual(self.results.keys(), {*EXPECTED, *REFUSED, "python"})
        self.assertEqual(len(self.results), len(re.findall(r"^```(?:sh|python)$", GUIDE, re.MULTILINE)))
        for name, (result, stated, after) in self.results.items():
            with self.subTest(name):
                self.assertEqual(str(result.returncode), stated, result.stderr)
                quoted = QUOTED.findall(after)
                if name in REFUSED:
                    self.assertEqual(quoted, [])
                    self.assertIn(REFUSED[name], result.stderr)
                    self.assertIn(f"`{REFUSED[name]}`", after)
                    self.assertFalse((self.directory / f"{name}.json").exists())
                else:
                    self.assertEqual(quoted, [result.stdout if name == "python" else result.stderr])

    def test_each_comparison_finds_what_was_reviewed(self) -> None:
        for name, expected in EXPECTED.items():
            with self.subTest(name):
                found = []
                for entry in self.artifact(name)["entries"]:
                    shared = entry["shared"]
                    members = ("verdict", "observation", "reason_match", "disposition")
                    values = (
                        (entry["matching"], entry["support"])
                        if shared is None
                        else tuple(shared[member] for member in members)
                    )
                    found.append((int(entry["check_id"].split("/")[0][-6:]), values))
                self.assertEqual(found, expected)
        for name, changes in CHANGES.items():
            with self.subTest(name):
                members = ("change", "reason_match", "disposition")
                entries = self.artifact(name)["entries"]
                self.assertEqual([tuple(entry["change"][member] for member in members) for entry in entries], changes)

    def test_the_table_of_changes(self) -> None:
        section = GUIDE.split("\n## Two versions\n")[1].split("\n## ")[0]
        rows = re.findall(r"^\| `demo\.flat\.\d+/decode` \| (.*?) \|", section, re.MULTILINE)
        self.assertEqual(rows, [", ".join(f"`{value}`" for value in row if value) for row in CHANGES["versions"]])

    def test_artifact_summary_and_source_reports_agree(self) -> None:
        for name in EXPECTED:
            with self.subTest(name):
                document = self.artifact(name)
                self.assertIsNone(comparison_error(document))
                markdown = (self.directory / f"{name}.md").read_text(encoding="utf-8")
                self.assertEqual(markdown, comparison_view(document))
                for index, run in enumerate(document["runs"]):
                    source = json.loads((self.directory / run["report"]["path"]).read_bytes())
                    (session,) = source["implementations"]
                    self.assertEqual(run["counts"], session["counts"])
                    self.assertEqual(run["reproduction"]["platform"], source["reproduction"]["platform"])
                    records = [(entry, entry["runs"][index]) for entry in document["entries"]]
                    records = [(entry, record) for entry, record in records if record["state"] == "present"]
                    self.assertEqual(len(records), len(session["checks"]))
                    for (entry, record), check in zip(records, session["checks"], strict=True):
                        self.assertEqual((entry["check_id"], entry["digest"]), (check["check_id"], check["digest"]))
                        self.assertEqual(record["verdict"], check["verdict"])
                        if "observation" in record:
                            self.assertEqual(record["observation"], check["response"]["observation"])

    def test_the_order_of_peers_has_no_effect(self) -> None:
        for name, command in self.commands.items():
            if name not in EXPECTED or "--peers" not in command:
                continue
            with self.subTest(name):
                first, last = command.index("--peers") + 1, command.index("--json")
                reordered = [*command[:first], *command[first:last][::-1], "--json", "-"]
                result = subprocess.run(reordered, cwd=self.directory, capture_output=True, timeout=90)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, (self.directory / f"{name}.json").read_bytes())

    def test_groups_of_three_runs(self) -> None:
        document = self.artifact("three")
        identities = [f"{run['implementation']['name']} {run['implementation']['version']}" for run in document["runs"]]
        self.assertEqual(identities, ["Alpha 1.0", "Alpha 2.0", "Beta 5"])
        entry = document["entries"][1]
        self.assertEqual(entry["check_id"], "demo.flat.000003/decode")
        self.assertEqual(entry["shared"]["groups"], [[0, 2], [1]])
        self.assertEqual([run["verdict"] for run in entry["runs"]], ["fail", "pass", "fail"])

    def test_runs_differ_as_the_guide_states(self) -> None:
        def ci(name: str) -> list[str]:
            return [run["ci"]["result"] for run in self.artifact(name)["runs"]]

        self.assertEqual(ci("versions"), ["mismatch", "mismatch"])
        self.assertEqual(ci("policy"), ["mismatch", "success"])
        platforms = [run["reproduction"]["platform"] for run in self.artifact("platforms")["runs"]]
        self.assertEqual(sorted(platforms), ["linux", "win32"])
        versions = [run["report"]["schema"][-1] for run in self.artifact("implementations")["runs"]]
        self.assertEqual(versions, ["3", "1"])
        first, second, *_ = self.artifact("overlap")["entries"]
        verdicts = {run["verdict"] for entry in (first, second) for run in entry["runs"] if run["state"] == "present"}
        self.assertEqual(verdicts, {"pass"})


class SavedWorkflowTest(unittest.TestCase):
    def test_the_saved_reports_come_from_real_runs(self) -> None:
        self.assertEqual(comparison_workflows.differing(comparison_workflows.capture(type(self))), [])

    def test_the_guide_lists_every_valid_report(self) -> None:
        listed = set(re.findall(r"^\| `([a-z0-9-]+)\.json` \|", GUIDE, re.MULTILINE))
        names = {path.stem for path in comparison_workflows.DIRECTORY.glob("*.json")}
        self.assertEqual(names, listed | REFUSED.keys())
        for name in listed:
            with self.subTest(name):
                data = (comparison_workflows.DIRECTORY / f"{name}.json").read_bytes()
                self.assertEqual(read_report(data).diagnostics, ())


if __name__ == "__main__":
    unittest.main()

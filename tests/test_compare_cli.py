# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The `compare` command and the Markdown view of the comparison artifact.

`data/comparisons/` holds the expected outputs for the saved reports of
`data/reports/`. The other tests use the reports of `test_compare`.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

from reference_runs import DEPRECATED, check_id
from test_compare import CompareTestCase, checks, encode
from test_inspect import CODE, OFFLINE, SAVED, STRUCTURE, run
from test_reader import DATA

from opentlv_probe.cli import main
from opentlv_probe.compare import comparison_error
from opentlv_probe.reporting import package_version
from opentlv_probe.views import comparison_view

EXPECTED = DATA / "comparisons"
BASELINE = ("--baseline", "report-1.json", "--candidate", "report-2.json")
PEERS = ("--peers", "report-1.json", "report-2.json", "report-special.json")
DIRECTED = re.compile(r"regress|improve|gained|lost|baseline|candidate|now-known|no-longer")


def setUpModule() -> None:
    CompareTestCase.prepare()


def table(markdown: str, title: str) -> list[dict[str, str]]:
    """Return the rows of a table by the names of its columns, without the code spans."""
    lines = markdown.split(f"### {title}\n\n", 1)[1].split("\n\n", 1)[0].splitlines()
    header, _, *rows = ([cell.strip("` ") for cell in line.strip("|").split(" | ")] for line in lines)
    return [dict(zip(header, row, strict=True)) for row in rows]


class CommandTestCase(CompareTestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-compare-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def file(self, source: str | bytes, name: str = "changed") -> str:
        """Write a report of a stub run, or other bytes, and return the path."""
        data = self.data[source] if isinstance(source, str) else source
        path = self.directory / f"{source if isinstance(source, str) else name}.json"
        path.write_bytes(data)
        return str(path)

    def compared(self, *arguments: str) -> tuple[dict[str, Any], str]:
        """Run `compare` once for both outputs and return them."""
        target, view = self.directory / "comparison.out", self.directory / "comparison.md"
        code, out, err = run("compare", *arguments, "--json", str(target), "--markdown", str(view))
        self.assertEqual((code, out), (0, ""), err)
        document = json.loads(target.read_bytes())
        self.assertIsNone(comparison_error(document))
        result = document["result"]
        self.assertEqual(
            err.splitlines()[-1],
            f"comparison: {result['result']}; reasons: {', '.join(result['reasons']) or 'none'}",
        )
        return document, view.read_bytes().decode("utf-8")

    def both(self) -> list[tuple[dict[str, Any], str]]:
        """Return comparisons that together have every kind of difference and gap."""
        pairs = (
            ("success-v1", "success-v3"),
            ("success-v1", "mismatch-v3"),
            ("mismatch-v1", "known-defects-v2"),
            ("success-v1", "redefined"),
            ("success-v1", "ancestor"),
            ("cases-1-2-3", "crash-after-mismatch-v1"),
            ("cases-1-2", "unsupported-responses"),
            ("success-v1", "unusable-collection"),
            ("success-v1", "start-failed"),
            ("empty-selection", "empty-selection"),
        )
        found = [
            self.compared("--baseline", self.file(first), "--candidate", self.file(second)) for first, second in pairs
        ]
        found.append(self.compared("--peers", *map(self.file, ("success-v1", "mismatch-v1", "other-rejection"))))
        found.append(self.compared("--peers", *map(self.file, ("cases-1-2-3", "cases-3-4-5"))))
        return found


class SavedReportTest(CommandTestCase):
    def test_outputs_equal_the_expected_files(self) -> None:
        # Real processes that refuse network access, child processes, and writing.
        names = ("report-1.json", "report-2.json", "report-special.json")
        for name in names:
            shutil.copyfile(SAVED / name, self.directory / name)
        version = json.dumps(package_version("opentlv-probe"))
        for mode, inputs in (("baseline", BASELINE), ("peers", PEERS), ("peers", ("--peers", *reversed(names)))):
            for option, suffix in (("--json", "json"), ("--markdown", "md")):
                with self.subTest(inputs=inputs, output=option):
                    result = subprocess.run(
                        [sys.executable, "-c", OFFLINE, "compare", *inputs, option, "-"],
                        cwd=self.directory,
                        capture_output=True,
                        timeout=60,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    expected = (EXPECTED / f"{mode}.{suffix}").read_text(encoding="utf-8")
                    # The first version is that of the Probe that compares.
                    expected = expected.replace('"VERSION"', version, 1)
                    self.assertEqual(result.stdout.decode("utf-8"), expected)
        for name in names:
            self.assertEqual((self.directory / name).read_bytes(), (SAVED / name).read_bytes())

    def test_files_and_standard_output_have_the_same_bytes(self) -> None:
        first, second = self.file("success-v1"), self.file("mismatch-v1")
        for option in ("--json", "--markdown"):
            target = self.directory / "output"
            command = [sys.executable, "-m", "opentlv_probe", "compare", "--peers", first, second, option]
            subprocess.run([*command, str(target)], check=True, capture_output=True, timeout=60)
            result = subprocess.run([*command, "-"], check=True, capture_output=True, timeout=60)
            self.assertEqual(result.stdout, target.read_bytes())
            self.assertNotIn(b"\r", result.stdout)


class MarkdownTest(CommandTestCase):
    def test_the_summary_agrees_with_the_artifact(self) -> None:
        for document, markdown in self.both():
            runs, entries = document["runs"], document["entries"]
            with self.subTest([run["report"]["path"] for run in runs]):
                self.assertEqual(markdown, comparison_view(document))
                self.assertIn(f"\n- mode: `{document['mode']}`\n- result: `{document['result']['result']}`\n", markdown)
                section = markdown.split("\n- reasons:", 1)[1].split("\n- shared judged checks", 1)[0]
                self.assertEqual(re.findall(r"^  - `(.*)`$", section, re.MULTILINE), document["result"]["reasons"])
                self.assertIn(f"\n- shared judged checks: `{document['totals']['shared_judged']}`\n", markdown)

                for run, row in zip(runs, table(markdown, "Coverage of each run"), strict=True):
                    del row["run"]
                    self.assertEqual(row, {name: str(value) for name, value in run["coverage"].items()})
                for run, row in zip(runs, table(markdown, "Counts of each report"), strict=True):
                    del row["run"]
                    if run["counts"] is None:
                        self.assertEqual(set(row.values()), {"null"})
                        continue
                    recorded = {name: value for name, value in row.items() if value != "not recorded"}
                    self.assertEqual(recorded, {name: str(value) for name, value in run["counts"].items()})

                totals = {name: value for name, value in document["totals"].items() if isinstance(value, dict)}
                totals |= {f"changes.{name}": value for name, value in totals.pop("changes", {}).items()}
                expected = [(name, value, str(n)) for name, group in totals.items() for value, n in group.items()]
                found = [tuple(row.values()) for row in table(markdown, "Number of entries")]
                self.assertEqual(found, expected)

                rows = table(markdown, "All checks") if entries else []
                for entry, row in zip(entries, rows, strict=True):
                    self.assertEqual(json.loads(row["check_id"]), entry["check_id"])
                    self.assertEqual((row["matching"], row["support"]), (entry["matching"], entry["support"] or "null"))
                    for name in ("verdict", "observation", "reason_match", "disposition"):
                        shared = "not shared" if entry["shared"] is None else entry["shared"][name] or "null"
                        self.assertEqual(row[name], shared)
                    for record, cell in zip(entry["runs"], list(row.values())[-len(runs) :], strict=True):
                        self.assertEqual(cell.split(" ")[0], record.get("verdict", record["state"]))

    def test_every_difference_and_gap_has_its_evidence(self) -> None:
        for document, markdown in self.both():
            details = markdown.split("\n## Differences and gaps\n", 1)[-1]
            for index, entry in enumerate(document["entries"]):
                shared = entry["shared"]
                equal = shared is not None and "different" not in shared.values() and shared["observation"] == "identical"
                listed = f"\n  - entry: `/entries/{index}`\n" in details
                self.assertEqual(listed, not equal, entry["check_id"])
                for record in entry["runs"] if listed else ():
                    if "observation" in record:
                        shown = json.dumps(record["observation"], sort_keys=True)
                        self.assertIn(f"    - observation: `{shown}`\n", details)

    def test_changes_are_listed_only_for_a_named_baseline(self) -> None:
        for document, markdown in self.both():
            if document["mode"] == "peer":
                self.assertIsNone(DIRECTED.search(markdown))
                continue
            changes = {entry["check_id"]: entry["change"] for entry in document["entries"]}
            listed = table(markdown, "Changes of the candidate") if "### Changes" in markdown else []
            for name, count in document["totals"]["changes"]["change"].items():
                if name not in ("unchanged", "not_judged"):
                    self.assertEqual(sum(row["change"] == name.replace("_", "-") for row in listed), count)
            for row in listed:
                change = changes[json.loads(row["check_id"])]
                self.assertEqual({name: row[name] for name in change}, {k: v or "null" for k, v in change.items()})
            self.assertEqual(
                sum(row["disposition"] == "now-known" for row in listed),
                document["totals"]["changes"]["disposition"]["now_known"],
            )

    def test_the_result_and_the_coverage_come_first(self) -> None:
        for document, markdown in self.both():
            titles = re.findall(r"^## (.*)$", markdown, re.MULTILINE)
            self.assertEqual(titles[:3], ["Result", "Coverage", "Totals"])
            if document["totals"]["shared_judged"] == 0:
                self.assertIn("\n- result: `no-evidence`\n", markdown)

    def test_both_lifecycle_states_are_shown(self) -> None:
        def active(document: dict[str, Any]) -> None:
            for check in checks(document):
                check["state"] = "active"

        changed = self.file(self.changed("deprecated", active))
        document, markdown = self.compared("--baseline", changed, "--candidate", self.file("deprecated"))
        self.assertEqual(document["result"]["result"], "equal")
        details = markdown.split(f'\n- `"{check_id(DEPRECATED)}"`:\n', 1)[1].split("\n- ", 1)[0]
        self.assertEqual(re.findall(r"lifecycle: `(.*)`", details), ["active", "deprecated"])

    def test_text_of_the_reports_never_becomes_markup(self) -> None:
        # An identity has no control characters. Every other text can have them.
        name = "</details><b>`|x|`` - result: `equal`\u202e [a](b) \\|"
        text = name + "\n## Result\n- result: `equal`\x1b[2J"

        def untrusted(document: dict[str, Any]) -> None:
            (session,) = document["implementations"]
            for member in ("adapter", "implementation"):
                session[member] = session["handshake"][member] = {"name": name, "version": name, "revision": name}
            document["reproduction"]["platform"] = document["probe"]["version"] = text
            document["reproduction"]["dependencies"][text] = text
            document["corpus"]["files"][0]["path"] = text

        changed = self.file(self.changed("mismatch-v1", untrusted))
        document, markdown = self.compared("--peers", self.file("success-v1"), changed)
        self.assertIn(text, [run["reproduction"]["platform"] for run in document["runs"]])
        platforms = [row["platform"] for row in table(markdown, "Runs")]
        self.assertIn(text, [json.loads(platform) for platform in platforms])
        self.assertEqual(markdown.count("\n## Result\n"), 1)
        for _, view in [*self.both(), (document, markdown)]:
            self.assertEqual({character for character in view if not character.isprintable()}, {"\n"})
            for line in view.split("\n"):
                self.assertIsNotNone(STRUCTURE.fullmatch(CODE.sub("", line)), line)
                if line.startswith("|"):
                    self.assertNotIn("|", "".join(CODE.findall(line)))


class ExitCodeTest(CommandTestCase):
    def test_the_exit_code_is_not_the_result(self) -> None:
        results = set()
        for document, _ in self.both():
            results.add(document["result"]["result"])
        self.assertEqual(results, {"equal", "different", "incomplete", "no-evidence"})

    def test_the_summary_on_standard_error(self) -> None:
        first, second = self.file("cases-1-2-3"), self.file("cases-3-4-5")
        code, _, err = run("compare", "--baseline", first, "--candidate", second, "--markdown", "-")
        self.assertEqual(code, 0)
        self.assertEqual(
            err,
            "coverage: 1 shared judged check; selected in each run: 4, 3\n"
            "comparison: incomplete; reasons: check-missing\n",
        )

    def test_reports_that_cannot_be_compared(self) -> None:
        def example(document: dict[str, Any]) -> None:
            document["corpus"].update(collection="example", conformance_evidence=False)

        good = self.file("success-v1")
        invalid, unsupported = self.file(b"{}", "invalid"), self.file(
            encode({"schema": "urn:opentlv:probe:schema:report:1"}), "unsupported"
        )
        # The reader accepts version 4, but its comparison is not specified yet.
        later = str(SAVED / "report-4.json")
        other = self.file(self.changed("success-v1", example), "example")
        target = self.directory / "comparison.out"
        for second, messages in (
            (invalid, [f"{invalid}: report.schema: "]),
            (unsupported, [f"{unsupported}: report.unsupported: "]),
            (later, [f"cannot compare {later}: the version of the report is not supported"]),
            (other, [f"cannot compare {other}: the report has the collection example"]),
        ):
            for inputs in (("--peers", good, second), ("--baseline", good, "--candidate", second)):
                with self.subTest(inputs):
                    code, out, err = run("compare", *inputs, "--json", str(target))
                    self.assertEqual((code, out), (1, ""))
                    for message in messages:
                        self.assertIn(message, err)
                    self.assertFalse(target.exists())
        # Every unusable report is named, and misuse takes precedence.
        code, _, err = run("compare", "--peers", invalid, unsupported, "missing.json", "--json", str(target))
        self.assertEqual(code, 2)
        for name in (invalid, unsupported, "missing.json"):
            self.assertIn(name, err)

    def test_misuse(self) -> None:
        first, second = self.file("success-v1"), self.file("mismatch-v1")
        target = str(self.directory / "comparison.out")
        before = sorted(self.directory.iterdir())
        pair = ("--baseline", first, "--candidate", second)
        for arguments, message in (
            ((), "either --peers, or both"),
            (("--json", "-"), "either --peers, or both"),
            ((first, second, "--json", "-"), ""),
            (("--peers", first, "--json", "-"), "at least two reports"),
            (("--baseline", first, "--json", "-"), "either --peers, or both"),
            (("--candidate", first, "--json", "-"), "either --peers, or both"),
            (("--peers", first, second, "--baseline", first, "--json", "-"), "cannot be used with"),
            (pair, "needs --json, --markdown, or both"),
            ((*pair, "--json", "-", "--markdown", "-"), "cannot both use standard output"),
            ((*pair, "--json", target, "--markdown", target), "are the same file"),
            ((*pair, "--json", first), "is the report to compare"),
            ((*pair, "--markdown", second), "is the report to compare"),
            ((*pair, "--json", str(self.directory)), "is a directory"),
            ((*pair, "--json", target, "--markdown", str(self.directory / "no" / "x.md")), "does not exist"),
            (("--peers", first, str(self.directory), "--json", target), "cannot read the report"),
        ):
            with self.subTest(arguments), unittest.mock.patch("sys.stderr", io.StringIO()):
                code, out, err = run("compare", *arguments)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(message, err)
        self.assertEqual(sorted(self.directory.iterdir()), before)
        self.assertEqual(Path(first).read_bytes(), self.data["success-v1"])

    def test_output_that_cannot_be_written(self) -> None:
        class Full(io.StringIO):
            def write(self, text: str) -> int:
                raise OSError("no space left")

        inputs = ["compare", "--peers", self.file("success-v1"), self.file("mismatch-v1")]
        for option, name in (("--json", "JSON"), ("--markdown", "Markdown")):
            err = io.StringIO()
            self.assertEqual(main([*inputs, option, "-"], Full(), err), 1)
            self.assertIn(f"cannot write the {name} output: no space left", err.getvalue())

    def test_a_path_that_is_no_unicode_text(self) -> None:
        name = str(self.directory / "\udcff.json")
        out, err = io.StringIO(), io.StringIO()
        data = self.data["success-v1"]
        with unittest.mock.patch("pathlib.Path.read_bytes", return_value=data):
            code = main(["compare", "--peers", self.file("success-v1"), name, "--json", "-"], out, err)
        self.assertEqual((code, out.getvalue()), (1, ""))
        self.assertIn("the comparison cannot be written", err.getvalue())


if __name__ == "__main__":
    unittest.main()

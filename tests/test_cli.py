# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The installed command-line interface."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import DIGEST_COMPLETE, DIGEST_EXAMPLE_2, EXAMPLE_2, SNAPSHOT, SnapshotCopy

import opentlv_probe
from opentlv_probe.cli import main

# Raises if run or imported, and leaves a marker next to itself.
TRAP = """\
from pathlib import Path
Path(__file__).with_name("integrity-ran").write_text("ran", encoding="utf-8")
raise SystemExit(99)
"""


def run(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(arguments), out, err)
    return code, out.getvalue(), err.getvalue()


def run_module(*arguments: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    package_root = str(Path(opentlv_probe.__file__).resolve().parent.parent)
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [package_root, environment.get("PYTHONPATH")]))
    return subprocess.run(
        [sys.executable, "-m", "opentlv_probe", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=cwd,
        env=environment,
        check=False,
        timeout=120,
    )


class SelectCommandTest(unittest.TestCase):
    def test_lists_the_selected_checks(self) -> None:
        code, out, err = run("select", "--corpus", str(SNAPSHOT), "--collection", "example")
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out.splitlines(),
            [
                f"example.case.000001/decode\t{DIGEST_COMPLETE}\tactive",
                f"example.case.000002/decode\t{DIGEST_EXAMPLE_2}\tactive",
            ],
        )
        self.assertIn("excluded: example.case.000003: deprecated:", err)
        self.assertIn("summary: selected 2 checks of 2 cases from the example collection", err)
        self.assertIn("never conformance evidence", err)

    def test_include_deprecated_and_named_cases(self) -> None:
        code, out, _ = run(
            "select",
            "--corpus",
            str(SNAPSHOT),
            "--collection",
            "example",
            "--case",
            "example.case.000003",
            "--include-deprecated",
        )
        self.assertEqual(code, 0)
        self.assertEqual([line.split("\t")[0] for line in out.splitlines()], ["example.case.000003/decode"])

    def test_named_deprecated_case_without_inclusion_selects_nothing(self) -> None:
        code, out, err = run(
            "select", "--corpus", str(SNAPSHOT), "--collection", "example", "--case", "example.case.000003"
        )
        self.assertEqual((code, out), (1, ""))
        self.assertIn("excluded: example.case.000003: deprecated:", err)

    def test_empty_selection_fails(self) -> None:
        code, out, err = run("select", "--corpus", str(SnapshotCopy(self).root))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("selected 0 checks of 0 cases from the conformance collection", err)

    def test_corpus_defect_fails(self) -> None:
        copy = SnapshotCopy(self)
        copy.write_bytes(EXAMPLE_2, b'{"schema": 1.5}')
        code, out, err = run("select", "--corpus", str(copy.root), "--collection", "example")
        self.assertEqual(code, 1)
        self.assertEqual(len(out.splitlines()), 1)
        self.assertIn(f"defect: {EXAMPLE_2}: json.number:", err)
        self.assertIn("excluded: example.case.000002: corpus-defect:", err)

    def test_unusable_collection_fails(self) -> None:
        copy = SnapshotCopy(self)
        copy.write_bytes("registry.json", b"{}")
        code, out, err = run("select", "--corpus", str(copy.root), "--case", "fixed.flat.000001")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("defect: registry.json: registry.schema:", err)
        self.assertIn("the conformance collection cannot be used", err)


class UsageTest(unittest.TestCase):
    def assert_usage_error(self, *arguments: str) -> str:
        code, out, err = run(*arguments)
        self.assertEqual((code, out), (2, ""))
        return err

    def test_unknown_case(self) -> None:
        err = self.assert_usage_error("select", "--corpus", str(SNAPSHOT), "--case", "fixed.flat.000019")
        self.assertIn("has no case fixed.flat.000019", err)

    def test_malformed_case_id(self) -> None:
        self.assertIn("is not a case ID", self.assert_usage_error("select", "--corpus", str(SNAPSHOT), "--case", "x"))

    def test_missing_snapshot_directory(self) -> None:
        self.assertIn("is not a directory", self.assert_usage_error("select", "--corpus", str(SNAPSHOT / "missing")))

    def test_missing_arguments(self) -> None:
        self.assert_usage_error()
        self.assert_usage_error("select")
        self.assert_usage_error("select", "--corpus", str(SNAPSHOT), "--collection", "fixtures")
        self.assert_usage_error("run")

    def test_version(self) -> None:
        code, out, _ = run("--version")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"^opentlv-probe \S+\n$")


class ModuleTest(unittest.TestCase):
    def test_python_module_entry_point(self) -> None:
        completed = run_module("select", "--corpus", str(SNAPSHOT), "--collection", "example")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(len(completed.stdout.splitlines()), 2)
        self.assertEqual(run_module("select").returncode, 2)

    def test_no_corpus_contributor_tooling_is_used(self) -> None:
        copy = SnapshotCopy(self)
        trap = copy.path("scripts/integrity.py")
        copy.write_bytes("scripts/integrity.py", TRAP.encode("utf-8"))
        copy.write_bytes("scripts/__init__.py", TRAP.encode("utf-8"))
        completed = run_module("select", "--corpus", str(copy.root), "--collection", "example", cwd=copy.root)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        code, _, _ = run("select", "--corpus", str(copy.root), "--collection", "example")
        self.assertEqual(code, 0)
        self.assertFalse(trap.with_name("integrity-ran").exists())
        self.assertFalse([name for name in sys.modules if name == "scripts" or name.startswith(("scripts.", "integrity"))])


if __name__ == "__main__":
    unittest.main()

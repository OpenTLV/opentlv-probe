# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Run every example of `docs/energy-guide.md` with the installed command on the saved synthetic evidence.

The test takes the commands, the exit codes, and the quoted output from the
guide. `data/energy-comparison.json` and `.md` are the expected outputs.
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

import energy_workflows
from helpers import INSTALLED_CLI, PINNED
from test_comparison_guide import EXAMPLE, QUOTED
from test_inspect import OFFLINE

from opentlv_probe import file_digest
from opentlv_probe.reporting import package_version

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "docs" / "energy-guide.md").read_text(encoding="utf-8")
EVIDENCE = "tests/data/energy"


class EnergyGuideTest(unittest.TestCase):
    directory: Path
    commands: dict[str, list[str]]

    @classmethod
    def setUpClass(cls) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-energy-guide-")
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        shutil.copytree(ROOT / EVIDENCE, cls.directory / EVIDENCE)
        cls.commands, cls.outputs = {}, {}
        for language, text, stated, after in EXAMPLE.findall(GUIDE):
            if language == "python":
                name, stated, command = "python", "0", [sys.executable, "-c", text]
            else:
                program, *arguments = shlex.split(text)
                assert program == "opentlv-probe", text
                name = Path(arguments[arguments.index("--json") + 1]).stem
                command = [str(INSTALLED_CLI), *arguments]
            result = subprocess.run(
                command, cwd=cls.directory, capture_output=True, text=True, encoding="utf-8", timeout=90
            )
            cls.commands[name], cls.outputs[name] = command, (result, stated, QUOTED.findall(after))

    def test_every_example_has_the_stated_exit_code_and_output(self) -> None:
        self.assertEqual(list(self.outputs), ["python", "counts", "comparison"])
        self.assertEqual(len(self.outputs), len(re.findall(r"^```(?:sh|python)$", GUIDE, re.MULTILINE)))
        for name, (result, stated, quoted) in self.outputs.items():
            with self.subTest(name):
                self.assertEqual(str(result.returncode), stated, result.stderr)
                self.assertEqual(quoted, [result.stdout if name == "python" else result.stderr])

    def test_outputs_equal_the_expected_files(self) -> None:
        version = json.dumps(package_version("opentlv-probe"))
        for suffix in ("json", "md"):
            with self.subTest(suffix):
                expected = (ROOT / "tests" / "data" / f"energy-comparison.{suffix}").read_text(encoding="utf-8")
                found = (self.directory / f"comparison.{suffix}").read_bytes().decode("utf-8")
                self.assertEqual(found, expected.replace('"VERSION"', version, 1))

    def test_a_process_without_network_children_and_writing_gives_the_same_bytes(self) -> None:
        _, *arguments = self.commands["comparison"]
        inputs = arguments[: arguments.index("--json")]
        for option, suffix in (("--json", "json"), ("--markdown", "md")):
            command = [sys.executable, "-c", OFFLINE, *inputs, option, "-"]
            result = subprocess.run(command, cwd=self.directory, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, (self.directory / f"comparison.{suffix}").read_bytes())
        for path in (ROOT / EVIDENCE).iterdir():
            self.assertEqual((self.directory / EVIDENCE / path.name).read_bytes(), path.read_bytes())

    def test_the_tables_agree_with_the_artifact(self) -> None:
        document = json.loads((self.directory / "comparison.json").read_bytes())
        results = re.findall(r"^\| [A-Z][^|]* \| `([a-z-]+)` \|", GUIDE, re.MULTILINE)
        self.assertEqual(results, [item["result"] for item in document["comparisons"]])
        listed = re.findall(r"^\| `([a-z0-9.-]+\.json)` \|", GUIDE, re.MULTILINE)
        self.assertEqual(sorted(listed), sorted(path.name for path in (ROOT / EVIDENCE).glob("*.json")))
        difference = document["comparisons"][1]["difference"]
        low, high = difference["high"].lstrip("-"), difference["low"].lstrip("-")
        self.assertIn(f"a saving of {low} J to {high} J per million", GUIDE)


class SavedEvidenceTest(unittest.TestCase):
    def test_the_saved_files_can_be_made_again(self) -> None:
        self.assertEqual(energy_workflows.differing(), [])

    def test_the_messages_are_those_of_the_pinned_corpus(self) -> None:
        for serial, octets, width, digest in energy_workflows.CASES:
            with self.subTest(serial):
                data = (PINNED / "fixed" / "cases" / f"fixed.flat.{serial}.json").read_bytes()
                normative = json.loads(data)["normative"]
                self.assertEqual(file_digest(data), digest)
                self.assertEqual(normative["input"]["octets"], octets)
                field = {"width": width, "byte_order": "big-endian"}
                self.assertEqual(normative["configuration"], {"tag": field, "length": field})
                (decode,) = [item for item in normative["assertions"] if item["key"] == "decode"]
                self.assertEqual(decode["expect"]["result"]["outcome"], "accept")
                operation = energy_workflows.workload(1)["definition"]["operation"]
                self.assertEqual((normative["standard"], decode["request"]), (operation["standard"], operation["request"]))


if __name__ == "__main__":
    unittest.main()

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Run every Probe command of `README.md` with the installed command and the pinned Corpus.

The test takes the commands, the exit codes, and the output from the README, so
the first run that it shows cannot differ from the behavior. It only replaces
the Corpus directory, the interpreter, and the paths of the checkout, and writes
to a temporary directory.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import CORPUS_RELEASE, INSTALLED_CLI, PINNED

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
# See test_execution: the stub runs on the base interpreter.
PYTHON = getattr(sys, "_base_executable", sys.executable)
EXAMPLE = re.compile(r"^```sh\n(opentlv-probe [^\n]*)\n```\n\nExit code (\d)(.*?)^```text\n(.*?)^```\n", re.MULTILINE | re.DOTALL)


def local(text: str) -> str:
    """Return an argument with the paths of this machine."""
    text = text.replace("../opentlv-corpus", PINNED.as_posix())
    return re.sub(r"\btests/", f"{ROOT.as_posix()}/tests/", text)


def lines(text: str) -> list[str]:
    """Return the lines with the tabs of `select` as the two spaces that the README shows."""
    return text.replace("\t", "  ").splitlines()


def anchors(path: Path) -> set[str]:
    """Return the anchors that GitHub makes for the headings of a document."""
    text = re.sub(r"^```.*?^```$", "", path.read_text(encoding="utf-8"), flags=re.MULTILINE | re.DOTALL)
    headings = re.findall(r"^#+ (.+)$", text, re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


class ReadmeTest(unittest.TestCase):
    def test_every_command_has_the_stated_exit_code_and_output(self) -> None:
        text = README.read_text(encoding="utf-8")
        examples = EXAMPLE.findall(text)
        self.assertEqual(len(examples), len(re.findall(r"^opentlv-probe ", text, re.MULTILINE)))
        with tempfile.TemporaryDirectory(prefix="probe-readme-") as directory:
            for example, code, stated, quoted in examples:
                arguments = [PYTHON if part == "python" else local(part) for part in shlex.split(example)[1:]]
                result = subprocess.run(
                    [str(INSTALLED_CLI), *arguments], cwd=directory, capture_output=True, text=True, timeout=90
                )
                with self.subTest(example):
                    self.assertEqual(str(result.returncode), code, result.stderr)
                    shown, output = lines(quoted), lines(result.stdout + result.stderr)
                    if "extract" in stated:
                        # Every quoted line is a line of the output, in this order.
                        rest = iter(output)
                        self.assertEqual([line for line in shown if line not in rest], [])
                    elif "last lines" in stated:
                        self.assertEqual(shown, output[-len(shown):])
                    else:
                        self.assertEqual(shown, output)

    def test_the_corpus_release_is_the_tested_one(self) -> None:
        text = README.read_text(encoding="utf-8")
        cloned = re.findall(r"^git clone --branch (\S+) https://github\.com/OpenTLV/opentlv-corpus\.git$", text, re.MULTILINE)
        self.assertEqual(cloned, [CORPUS_RELEASE])
        linked = re.findall(r"/opentlv-corpus/(?:blob|tree)/([^/\s)]+)", text)
        self.assertEqual(set(linked), {CORPUS_RELEASE})

    def test_relative_links_and_anchors_exist(self) -> None:
        text = README.read_text(encoding="utf-8")
        targets = [target for target in re.findall(r"\]\(([^)\s]+)\)", text) if not target.startswith("https://")]
        self.assertTrue(targets)
        for target in targets:
            name, _, anchor = target.partition("#")
            path = ROOT / name if name else README
            with self.subTest(target):
                self.assertTrue(path.exists())
                if anchor:
                    self.assertIn(anchor, anchors(path))


if __name__ == "__main__":
    unittest.main()

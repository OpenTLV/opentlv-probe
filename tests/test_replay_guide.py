# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Run every example of `docs/replay-guide.md` with the installed command and the pinned Corpus.

The test takes the commands and the exit codes from the guide, so the guide
cannot differ from the behavior. It only replaces the Corpus directory, the
interpreter, and the paths of the checkout, and writes to a temporary
directory.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from helpers import INSTALLED_CLI, SNAPSHOT

from opentlv_probe.reader import read_report
from opentlv_probe.replay import record_error

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "replay-guide.md"
# See test_execution: the stub runs on the base interpreter.
PYTHON = getattr(sys, "_base_executable", sys.executable)
EXAMPLE = re.compile(r"^```(sh|python)\n(.*?)^```\n(?:\n(?:Exit code (\d))?)?", re.MULTILINE | re.DOTALL)
FINDINGS = {f"fixed.flat.{serial:06d}/decode" for serial in (3, 5, 16)}


def local(text: str) -> str:
    """Return a part of an example with the paths of this machine."""
    text = text.replace("../opentlv-corpus", SNAPSHOT.as_posix())
    return re.sub(r"\btests/", f"{ROOT.as_posix()}/tests/", text)


class ReplayGuideTest(unittest.TestCase):
    directory: Path
    results: dict[str, tuple[int, str, str]]
    """The exit code, the stated exit code, and standard error by the name of the output, in the order of the guide."""

    @classmethod
    def setUpClass(cls) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-guide-")
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        cls.results = {}
        for language, text, stated in EXAMPLE.findall(GUIDE.read_text(encoding="utf-8")):
            if language == "python":
                name, stated = "python", "0"
                code = local(text).replace('"python"', repr(Path(PYTHON).as_posix()))
                command = [sys.executable, "-c", code]
            else:
                program, *arguments = shlex.split(text)
                assert program == "opentlv-probe", text
                name = arguments[arguments.index("--report") + 1] if "--report" in arguments else arguments[0]
                command = [str(INSTALLED_CLI)]
                command += [PYTHON if argument == "python" else local(argument) for argument in arguments]
            assert name not in cls.results, f"two examples write {name}"
            sources = {path: path.read_bytes() for path in cls.directory.glob("*.json")}
            result = subprocess.run(command, cwd=cls.directory, capture_output=True, text=True, timeout=90)
            # No example changes the output of an earlier one.
            assert all(path.read_bytes() == data for path, data in sources.items()), name
            cls.results[name] = (result.returncode, stated, result.stderr)

    def document(self, name: str) -> dict[str, Any]:
        return json.loads((self.directory / name).read_bytes())

    def record(self, name: str) -> dict[str, Any]:
        record = self.document(name.replace(".json", "-record.json"))
        self.assertIsNone(record_error(record))
        return record

    def changed(self, name: str) -> set[str]:
        return {check["check_id"] for check in self.record(name)["checks"] if check["comparison"] == "changed"}

    def test_every_example_has_the_stated_exit_code(self) -> None:
        text = GUIDE.read_text(encoding="utf-8")
        self.assertEqual(len(self.results), len(re.findall(r"^```(?:sh|python)$", text, re.MULTILINE)))
        for name, (code, stated, err) in self.results.items():
            with self.subTest(name):
                self.assertEqual(str(code), stated, err)

    def test_source_and_new_reports_have_every_version(self) -> None:
        for name, version in (
            ("source-1", 1), ("full-1", 1), ("source-2", 2), ("full-2", 2), ("focused-2", 2),
            ("source-3", 3), ("focused-3", 3), ("changed-3", 3), ("source-api", 3), ("api", 3),
        ):
            with self.subTest(name):
                data = (self.directory / f"{name}.json").read_bytes()
                self.assertEqual(read_report(data).diagnostics, ())
                self.assertEqual(json.loads(data)["schema"], f"urn:opentlv:probe:schema:report:{version}")

    def test_the_quoted_output(self) -> None:
        (quoted,) = re.findall(r"^```text\n(.*?)^```", GUIDE.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL)
        self.assertTrue(self.results["full-1.json"][2].endswith("\n" + quoted))
        self.assertIn("\ncheck: fixed.flat.000003/decode: changed (response, verdict)\n", self.results["changed-3.json"][2])

    def test_reproduced_findings_keep_their_verdict(self) -> None:
        for name in ("full-1.json", "full-2.json"):
            (implementation,) = self.document(name)["implementations"]
            failed = {check["check_id"] for check in implementation["checks"] if check["verdict"] == "fail"}
            self.assertEqual(failed, FINDINGS)
        (implementation,) = self.document("focused-2.json")["implementations"]
        self.assertEqual([check["verdict"] for check in implementation["checks"]], ["fail"])
        self.assertEqual(
            sorted(item["outcome"] for item in implementation["declarations"]), ["matched", "out-of-scope", "out-of-scope"]
        )
        self.assertEqual(self.changed("changed-3.json"), FINDINGS)

    def test_refused_replays_write_only_a_record(self) -> None:
        for name, reason in (("refused-1.json", "input-changed"), ("refused-2.json", "input-missing")):
            record = self.record(name)
            self.assertIsNone(record["fresh"])
            self.assertEqual(record["result"]["reasons"], [reason])
            self.assertFalse((self.directory / name).exists())
        self.assertEqual(list(self.directory.glob("none*")), [])

    def test_the_session_example(self) -> None:
        self.assertEqual(self.changed("session-focused.json"), {"fixed.flat.000002/decode"})
        self.assertEqual(self.record("session-full.json")["result"]["result"], "reproduced")

    def test_the_report_of_the_python_api(self) -> None:
        items = {item["name"]: item["state"] for item in self.record("api.json")["items"]}
        self.assertEqual(items["source-command"], "unavailable")


if __name__ == "__main__":
    unittest.main()

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Run every example of `docs/performance-guide.md` with the installed command on the saved synthetic evidence.

The test takes the commands, the exit codes, and the quoted output from the
guide. `data/performance-readers.json` and `.md` are the expected outputs of
its main example.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from typing import Any

import companion_rules
import energy_workflows
import performance_workflows
from helpers import INSTALLED_CLI, PINNED
from test_comparison_guide import EXAMPLE, QUOTED
from test_inspect import OFFLINE, run

from opentlv_probe import Collection, file_digest, load_snapshot
from opentlv_probe.reporting import package_version

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "docs" / "performance-guide.md").read_text(encoding="utf-8")
EVIDENCE = ("tests/data/performance", "tests/data/energy")
COMPARED = ("readers", "releases", "incomplete", "refused", "rejected")


def saved(name: str) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((ROOT / EVIDENCE[0] / name).read_bytes())
    return document


class PerformanceGuideTest(unittest.TestCase):
    directory: Path
    commands: dict[str, list[str]]
    documents: dict[str, dict[str, Any]]

    @classmethod
    def setUpClass(cls) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-performance-guide-")
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        for evidence in EVIDENCE:
            shutil.copytree(ROOT / evidence, cls.directory / evidence)
        cls.commands, cls.outputs = {}, {}
        for index, (language, text, stated, after) in enumerate(EXAMPLE.findall(GUIDE)):
            if language == "python":
                name, stated, command = f"python-{index}", "0", [sys.executable, "-c", text]
            else:
                program, *arguments = shlex.split(text)
                assert program == "opentlv-probe", text
                name = Path(arguments[arguments.index("--json") + 1]).stem
                command = [str(INSTALLED_CLI), *arguments]
            assert name not in cls.commands, f"two examples write {name}"
            result = subprocess.run(
                command, cwd=cls.directory, capture_output=True, text=True, encoding="utf-8", timeout=90
            )
            cls.commands[name], cls.outputs[name] = command, (result, stated, QUOTED.findall(after))
        cls.documents = {name: json.loads((cls.directory / f"{name}.json").read_bytes()) for name in COMPARED}

    def results(self, name: str) -> list[str]:
        return [item["result"] for item in self.documents[name]["metrics"]]

    def test_every_example_has_the_stated_exit_code_and_output(self) -> None:
        names = ["python-0", "readers", "releases", "incomplete", "refused", "mixed", "rejected", "python-7"]
        self.assertEqual(list(self.outputs), names)
        self.assertEqual(len(names), len(re.findall(r"^```(?:sh|python)$", GUIDE, re.MULTILINE)))
        for name, (result, stated, quoted) in self.outputs.items():
            with self.subTest(name):
                self.assertEqual(str(result.returncode), stated, result.stderr)
                self.assertEqual(quoted, [result.stdout if name.startswith("python") else result.stderr])
        self.assertFalse((self.directory / "mixed.json").exists())

    def test_outputs_equal_the_expected_files(self) -> None:
        version = json.dumps(package_version("opentlv-probe"))
        for suffix in ("json", "md"):
            with self.subTest(suffix):
                expected = (ROOT / "tests" / "data" / f"performance-readers.{suffix}").read_text(encoding="utf-8")
                found = (self.directory / f"readers.{suffix}").read_bytes().decode("utf-8")
                self.assertEqual(found, expected.replace('"VERSION"', version, 1))

    def test_a_process_without_network_children_and_writing_gives_the_same_bytes(self) -> None:
        for name in COMPARED:
            _, *arguments = self.commands[name]
            inputs = arguments[: arguments.index("--json")]
            for option, suffix in (("--json", "json"), ("--markdown", "md")):
                with self.subTest(name, suffix=suffix):
                    command = [sys.executable, "-c", OFFLINE, *inputs, option, "-"]
                    result = subprocess.run(command, cwd=self.directory, capture_output=True, timeout=60)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, (self.directory / f"{name}.{suffix}").read_bytes())
        for evidence in EVIDENCE:
            for path in (ROOT / evidence).iterdir():
                self.assertEqual((self.directory / evidence / path.name).read_bytes(), path.read_bytes())

    def test_differences_are_shown_only_for_comparable_evidence(self) -> None:
        self.assertEqual(self.results("readers"), ["improvement"] * 2 + ["regression"] * 3 + ["inconclusive"])
        self.assertEqual(self.results("releases")[:2], ["inconclusive"] * 2)
        self.assertEqual(self.results("refused"), ["incompatible"] * 2 + ["unavailable"] * 4)
        for name, document in self.documents.items():
            for item in document["metrics"]:
                with self.subTest(name, quantity=item["quantity"]):
                    refused = item["result"] in ("incompatible", "unavailable")
                    self.assertEqual(item["difference"] is None, refused)
        sides = [self.documents["refused"][side]["workload"]["digest"] for side in ("baseline", "candidate")]
        self.assertEqual(len(set(sides)), 2)

    def test_the_results_follow_from_the_raw_output(self) -> None:
        def times(name: str) -> list[Fraction]:
            lines = (ROOT / EVIDENCE[0] / f"{name}.timing.txt").read_text(encoding="utf-8").splitlines()[1:]
            return [Fraction(int(line.split("elapsed_ns=")[1])) for line in lines]

        for name in ("readers", "releases", "incomplete", "rejected"):
            document = self.documents[name]
            paths = [document[side]["measurements"][0]["path"] for side in ("baseline", "candidate")]
            first, second = (times(Path(path).name.removesuffix(".timing.json")) for path in paths)
            with self.subTest(name):
                item = document["metrics"][0]
                self.assertEqual(item["result"], companion_rules.separation(first, second, False))
                operations = document["baseline"]["workload"]["definition"]["operations"]
                for side, values in (("baseline", first), ("candidate", second)):
                    self.assertEqual(Fraction(item[side]["median"]), statistics.median(values) / operations)

    def test_accepted_and_rejected_messages_are_never_compared(self) -> None:
        names = [str(ROOT / EVIDENCE[0] / f"alpha-1.0{suffix}.timing.json") for suffix in ("", "-reject")]
        code, out, _ = run("performance", "--baseline", names[0], "--candidate", names[1], "--json", "-")
        document = json.loads(out)
        outcomes = [document[side]["workload"]["definition"]["outcome"] for side in ("baseline", "candidate")]
        self.assertEqual((code, outcomes), (0, ["accept", "reject"]))
        self.assertEqual([item["result"] for item in document["metrics"][:2]], ["incompatible"] * 2)

    def test_the_tables_agree_with_the_artifact(self) -> None:
        listed = re.findall(r"^\| `([a-z0-9.-]+\.json)` \|", GUIDE, re.MULTILINE)
        self.assertEqual(sorted(listed), sorted(path.name for path in (ROOT / EVIDENCE[0]).glob("*.json")))
        rows = re.findall(r"^\| [A-Z][^|]* \| (.+) \| (.+) \| (\S+) % \| `([a-z]+)` \|$", GUIDE, re.MULTILINE)
        expected = [
            (
                f"{item['baseline']['median']} {item['unit']}",
                f"{item['candidate']['median']} {item['unit']}",
                item["difference"]["relative_percent"],
                item["result"],
            )
            for item in self.documents["readers"]["metrics"]
        ]
        self.assertEqual(rows, expected)
        change = Fraction(self.documents["releases"]["metrics"][0]["difference"]["relative_percent"])
        self.assertEqual(round(change, 2), Fraction("-1.94"))
        for side, median in (("baseline", "900"), ("candidate", "1200")):
            self.assertEqual(self.documents["rejected"]["metrics"][0][side]["median"], median)

    def test_the_digest_connects_time_memory_and_energy_without_an_estimate(self) -> None:
        inputs = [f"tests/data/energy/{name}.json" for name in ("alpha-1.0", "beta-2.0")]
        command = [str(INSTALLED_CLI), "energy", *inputs, "--json", "-"]
        result = subprocess.run(command, cwd=self.directory, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        energy, performance = json.loads(result.stdout), self.documents["readers"]
        self.assertEqual({item["result"] for item in energy["comparisons"]}, {"counts-only"})
        for profiled, side in zip(energy["runs"], ("baseline", "candidate"), strict=True):
            self.assertEqual(profiled["workload"]["digest"], performance[side]["workload"]["digest"])
            self.assertEqual(profiled["implementation"], performance[side]["implementation"])


class SavedEvidenceTest(unittest.TestCase):
    def test_the_saved_files_can_be_made_again(self) -> None:
        self.assertEqual(performance_workflows.differing(), [])

    def test_all_evidence_is_synthetic_and_names_its_exclusions(self) -> None:
        for path in (ROOT / EVIDENCE[0]).glob("*.json"):
            with self.subTest(path.name):
                document = saved(path.name)
                self.assertEqual(document["evidence"], "synthetic")
                mix = [item["check"] for item in document["workload"]["definition"]["inputs"]]
                excluded = [item["check"] for item in document["source"]["selection"]["excluded"]]
                cases = (*energy_workflows.CASES, *performance_workflows.REJECTED)
                selected = {(f"fixed.flat.{serial}/decode", digest) for serial, _, _, digest in cases}
                self.assertEqual({(item["check_id"], item["digest"]) for item in (*mix, *excluded)}, selected)

    def test_the_rejected_messages_are_those_of_the_pinned_corpus(self) -> None:
        for serial, octets, width, digest in performance_workflows.REJECTED:
            with self.subTest(serial):
                data = (PINNED / "fixed" / "cases" / f"fixed.flat.{serial}.json").read_bytes()
                normative = json.loads(data)["normative"]
                self.assertEqual(file_digest(data), digest)
                self.assertEqual(normative["input"]["octets"], octets)
                field = {"width": width, "byte_order": "big-endian"}
                self.assertEqual(normative["configuration"], {"tag": field, "length": field})
                (decode,) = [item for item in normative["assertions"] if item["key"] == "decode"]
                self.assertEqual(decode["expect"]["result"]["outcome"], "reject")
                operation = performance_workflows.workload("alpha-1.0-reject")["definition"]["operation"]
                self.assertEqual(normative["standard"], operation["standard"])
                self.assertEqual(decode["request"], operation["request"])

    def test_the_selection_names_the_pinned_snapshot(self) -> None:
        inputs = load_snapshot(PINNED, Collection.CONFORMANCE).inputs
        assert inputs is not None
        self.assertEqual(inputs.source["sha256"], performance_workflows.SNAPSHOT)


if __name__ == "__main__":
    unittest.main()

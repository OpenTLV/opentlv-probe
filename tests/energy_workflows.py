# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Make the synthetic evidence of the energy guide.

The workload decodes real messages of the Fixed Corpus cases. Everything
that a collector would measure is invented: the implementations, their
Callgrind output, the target, and the native readings, which are those of
the published example `two-events.json`. The calibration is therefore
marked `synthetic`, and no file here describes a real library or computer.

- `python tests/energy_workflows.py` compares the saved files with new ones.
- `python tests/energy_workflows.py --write` replaces the files.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from companion_rules import workload_digest
from test_companion import valid

DIRECTORY = Path(__file__).resolve().parent / "data" / "energy"

STANDARD = {"ref": "urn:opentlv:corpus:standard:fixed", "rules": "flat"}
CASES = (
    ("000002", "2a03a1b2c3", 1, "sha256:0fdd7f6a7543f546a524a2b8f272bbd27a3d25e9807d19ca597a701af8332545"),
    ("000003", "01020002aabb03040001cc05060003ddeeff", 2, "sha256:620ddbb1b649797d923e85e4693e1bc79ffb61940e18aef845ad5641a6b56604"),
    ("000004", "1001aa1001bb2001cc1001dd", 1, "sha256:55a669072d47aabd244086b015f8c056106f040061a41ddbe9b3852fe5b65090"),
    ("000006", "01000202eeff0300", 1, "sha256:205310cb073b24923f6087a0747bc0d478fd24e9e886a27a515aa58bae97fe03"),
    ("000007", "1001aa00002001bb", 1, "sha256:3bb0770897e2dbc72141680257a30b6a3f1b15cbe725f5141d1214c1f32f308e"),
)
"""Accepted Fixed messages: the case, its octets, the width of both big-endian fields, and its definition digest."""

REPETITIONS = 100_000

# The Callgrind events with their count for one operation. Every count of a build is a multiple of one input mix.
COUNTS: dict[str, dict[str, int]] = {
    "alpha-1.0": {"Ir": 20_000, "Dr": 5_000, "Dw": 1_000, "Bc": 2_500, "Bcm": 20, "Bi": 40, "Bim": 1},
    "alpha-1.1": {"Ir": 19_600, "Dr": 4_900, "Dw": 1_000, "Bc": 2_400, "Bcm": 20, "Bi": 40, "Bim": 1},
    "beta-2.0": {"Ir": 14_000, "Dr": 3_500, "Dw": 700, "Bc": 1_500, "Bcm": 15, "Bi": 0, "Bim": 0},
    "gamma-3.2": {"Ir": 17_000, "Dw": 900, "Bc": 2_000, "Bcm": 18, "Bi": 10, "Bim": 1},
    "beta-2.0-short": {"Ir": 14_000, "Dr": 3_500, "Dw": 700, "Bc": 1_500, "Bcm": 15, "Bi": 0, "Bim": 0},
}
"""The profiles. The output of `gamma-3.2` has no `Dr`, and `beta-2.0-short` has half of the repetitions."""

MISSES = {"I1mr": 40, "D1mr": 900, "D1mw": 300, "ILmr": 38, "DLmr": 700, "DLmw": 250}
"""The misses of the whole region, which are the same in every profile."""


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def workload(repetitions: int, cases: Sequence[tuple[str, str, int, str]] = CASES) -> dict[str, Any]:
    """The decode of the mix, in the form that `docs/workload.md` specifies."""
    document = valid("workload", "corpus-accept.json")
    definition = document["definition"]
    inputs = []
    for serial, octets, width, digest in cases:
        data, field = bytes.fromhex(octets), {"width": width, "byte_order": "big-endian"}
        inputs.append(
            {
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "configuration": {"tag": field, "length": field},
                "check": {"check_id": f"fixed.flat.{serial}/decode", "digest": digest},
            }
        )
    definition |= {
        "inputs": inputs,
        "repetitions": repetitions,
        "operations": len(inputs) * repetitions,
        "bytes": sum(item["bytes"] for item in inputs) * repetitions,
    }
    document["name"] = "Fixed decode, accepted messages"
    document["digest"] = workload_digest(document)
    return document


def callgrind_output(name: str, operations: int, version: str) -> str:
    """The output that Callgrind would write for the counts, with its settings in `desc:` lines."""
    counts = {event: count * operations for event, count in COUNTS[name].items()}
    order = ("Ir", "Dr", "Dw", *MISSES, "Bc", "Bcm", "Bi", "Bim")
    counts = {event: (counts | MISSES)[event] for event in order if event in counts | MISSES}
    names, totals = " ".join(counts), " ".join(map(str, counts.values()))
    return (
        "# callgrind format\n"
        f"version: 1\ncreator: callgrind-{version}\ncmd: ./driver {name}\npart: 1\n\n"
        "desc: I1 cache: 32768 B, 64 B, 8-way associative\n"
        "desc: D1 cache: 32768 B, 64 B, 8-way associative\n"
        "desc: LL cache: 8388608 B, 64 B, 16-way associative\n\n"
        f"positions: line\nevents: {names}\n\nfn=(1) decode_region\n1 {totals}\n\ntotals: {totals}\n"
    )


def profile(name: str, output: str, calibration: dict[str, Any]) -> dict[str, Any]:
    """The profile that a collector would write for the output."""
    implementation, version = name.removesuffix("-short").split("-")
    lines = dict(line.split(": ", 1) for line in output.splitlines() if line.startswith(("events", "totals")))
    counted = dict(zip(lines["events"].split(), map(int, lines["totals"].split()), strict=True))
    document = valid("callgrind-profile", "all-events.json")
    document["workload"] = workload(REPETITIONS // 2 if name.endswith("-short") else REPETITIONS)
    document["source"] |= {"run": f"example-{name}", "raw_sha256": sha256(output), "report": None}
    document["implementation"] = {"name": implementation.capitalize(), "version": version}
    document["build"]["sha256"] = sha256(f"invented build of {implementation} {version}")
    document["platform"], document["valgrind"] = calibration["target"]["platform"], calibration["valgrind"]
    document["events"] = {
        event: {"status": "counted", "count": counted[event]} if event in counted else {"status": "not-recorded"}
        for event in document["events"]
    }
    return document


def calibration() -> dict[str, Any]:
    """The published synthetic calibration, for the decode of Fixed messages."""
    document = valid("energy-calibration", "two-events.json")
    document["id"] = "example-fixed-decode-package"
    for entry in document["domain"]:
        entry["operation"]["standard"] = STANDARD
    for sample in document["samples"]:
        measured = sample["profile"]["workload"]
        measured["definition"]["operation"]["standard"] = STANDARD
        measured["digest"] = workload_digest(measured)
    return document


def files() -> dict[str, bytes]:
    """Return the bytes of every file by its name."""
    model = calibration()
    documents, made = {"calibration": model}, {}
    for name in COUNTS:
        operations = len(CASES) * (REPETITIONS // 2 if name.endswith("-short") else REPETITIONS)
        output = callgrind_output(name, operations, model["valgrind"]["version"])
        made[f"{name}.callgrind.out"] = output.encode("utf-8")
        documents[name] = profile(name, output, model)
    for name, document in documents.items():
        made[f"{name}.json"] = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return made


def differing() -> list[str]:
    """Return the names of files that are not saved with the same bytes, and of saved files that are not made."""
    saved = {path.name: path.read_bytes() for path in DIRECTORY.iterdir()}
    made = files()
    return sorted(name for name in saved.keys() | made.keys() if saved.get(name) != made.get(name))


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["--write"]):
        print("usage: energy_workflows.py [--write]", file=sys.stderr)
        return 2
    if arguments:
        DIRECTORY.mkdir(exist_ok=True)
        for name, data in files().items():
            (DIRECTORY / name).write_bytes(data)
    found = differing()
    for name in found:
        print(f"{name} differs")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

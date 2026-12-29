# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Make the synthetic evidence of the performance guide.

The workload of the accepted messages is the one of `energy_workflows.py`,
so both kinds of evidence have the same digest. The rejected messages are
those of three other Fixed Corpus cases. Everything that a collector would
measure is invented: the implementations, the environment, and all samples.
Every measurement is therefore marked `synthetic`, and no file here
describes a real library or computer.

- `python tests/performance_workflows.py` compares the saved files with new ones.
- `python tests/performance_workflows.py --write` replaces the files.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import energy_workflows
from companion_rules import workload_digest
from energy_workflows import REPETITIONS, sha256
from test_companion import valid

DIRECTORY = Path(__file__).resolve().parent / "data" / "performance"

SNAPSHOT = "2e30ad1ce2bd0596019718ac2a226f7b674182c43242f9c25e91e9e0e2cdae5f"
"""`corpus.snapshot.sha256` of a report on the pinned Corpus."""

REJECTED = (
    ("000014", "1001ab20", 1, "sha256:cf30501a6b308845002e148885900ee51aacfb38c7f7f2ba3c7137a8ea6b691d"),
    ("000016", "1001ab3002cd", 1, "sha256:58db053d873d95d40e3750aba7ebac4614b3da6932e2ed2e42caf0c2333e373d"),
    ("000017", "12340003", 2, "sha256:f6cf3637e0ebac9e97da859d6e937ef022c22f9cd7a39719d911afe192b03f29"),
)
"""Rejected Fixed messages, in the form of `energy_workflows.CASES`."""

MS, PAGE = 1_000_000, 4096
NOT_RECORDED = None

# The elapsed time of each sample in ms. One operation of the accepted mix is 1/500,000 of it.
TIMES: dict[str, tuple[int, ...]] = {
    "alpha-1.0": (2_498, 2_510, 2_495, 2_502, 2_530, 2_499, 2_505, 2_491, 2_501, 2_496),
    "alpha-1.1": (2_452, 2_515, 2_440, 2_449, 2_508, 2_455, 2_438, 2_522, 2_451, 2_447),
    "beta-2.0": (1_801, 1_796, 1_808, 1_799, 2_640, 1_803, 1_794, 1_800, 1_805, 1_798),
    "beta-2.0-short": (901, 898, 904, 900, 902, 899, 897, 903, 900, 901),
    "gamma-3.2": (2_101, 2_096, 2_108, 2_099, 2_103),
    "alpha-1.0-reject": (270, 272, 269, 271, 270, 273, 268, 270, 271, 269),
    "beta-2.0-reject": (360, 358, 363, 361, 359, 360, 362, 357, 360, 361),
}
"""`beta-2.0` has one sample that other load disturbed, and `gamma-3.2` has only five samples."""

ALLOCATIONS: dict[str, tuple[tuple[int, int, int | None], ...]] = {
    "alpha-1.0": ((1, 64, 64),) * 6,
    "beta-2.0": ((3, 160, 96),) * 6,
    "gamma-3.2": (*((1, 80, 80),) * 5, (1, 80, NOT_RECORDED)),
}
"""Allocations and bytes of one operation, and the peak of live bytes, which a sample of `gamma-3.2` lacks."""

PEAK_PAGES: dict[str, tuple[int, ...]] = {
    "alpha-1.0": (768, 771, 769, 768, 773, 770),
    "beta-2.0": (770, 774, 769, 772, 771, 775),
}
"""The peak resident set of the process in pages."""


def workload(name: str) -> dict[str, Any]:
    """The workload of the profile with the same name in `energy_workflows.py`, or the one of the rejected messages."""
    if not name.endswith("-reject"):
        return energy_workflows.workload(REPETITIONS // 2 if name.endswith("-short") else REPETITIONS)
    document = energy_workflows.workload(REPETITIONS, REJECTED)
    document["definition"]["outcome"] = "reject"
    document["definition"]["operation"]["semantics"] = valid("workload", "corpus-reject.json")["definition"][
        "operation"
    ]["semantics"]
    document["name"] = "Fixed decode, rejected messages"
    document["digest"] = workload_digest(document)
    return document


def selection(rejected: bool) -> dict[str, Any]:
    """The checks of both mixes were selected, so each measurement lists those of the other mix as excluded."""
    cases, reason = (
        (energy_workflows.CASES, "accepted messages are measured in another workload")
        if rejected
        else (REJECTED, "rejected messages are measured in another workload")
    )
    excluded = [
        {"check": {"check_id": f"fixed.flat.{serial}/decode", "digest": digest}, "reason": reason}
        for serial, _, _, digest in cases
    ]
    return {"snapshot_sha256": SNAPSHOT, "excluded": excluded}


def rows(name: str, kind: str, operations: int) -> list[dict[str, int | None]]:
    """The values of every sample, where `None` is a value that was not recorded."""
    if kind == "timing":
        return [{"elapsed_ns": time * MS} for time in TIMES[name]]
    if kind == "process-memory":
        return [{"peak_process_bytes": pages * PAGE} for pages in PEAK_PAGES[name]]
    return [
        {"allocations": count * operations, "allocated_bytes": size * operations, "peak_live_bytes": peak}
        for count, size, peak in ALLOCATIONS[name]
    ]


def raw_output(name: str, kind: str, values: list[dict[str, int | None]]) -> str:
    """The output that the tool would write: one line for each sample."""
    lines = [
        " ".join([f"sample-{index}", *(f"{key}={'-' if value is None else value}" for key, value in row.items())])
        for index, row in enumerate(values, 1)
    ]
    return "\n".join([f"invented {kind} output: {name}", *lines]) + "\n"


def measurement(name: str, kind: str, output: str, values: list[dict[str, int | None]]) -> dict[str, Any]:
    """The measurement that a collector would write for the output."""
    implementation, version = name.split("-")[:2]
    document = valid("performance-measurement", f"{kind}.json")
    document["workload"] = workload(name)
    document["source"] |= {
        "run": f"example-{name}-{kind}",
        "raw_sha256": sha256(output),
        "selection": selection(name.endswith("-reject")),
    }
    document["implementation"] = {"name": implementation.capitalize(), "version": version}
    # The build of the profile, which counts nothing itself.
    document["build"]["sha256"] = sha256(f"invented build of {implementation} {version}")
    document["samples"] = [
        {"id": f"sample-{index}"}
        | {
            key: value
            if key == "elapsed_ns"
            else {"status": "not-recorded"}
            if value is None
            else {"status": "counted", "value": value}
            for key, value in row.items()
        }
        for index, row in enumerate(values, 1)
    ]
    return document


def files() -> dict[str, bytes]:
    """Return the bytes of every file by its name."""
    made = {}
    for kind, names in (("timing", TIMES), ("allocation", ALLOCATIONS), ("process-memory", PEAK_PAGES)):
        for name in names:
            values = rows(name, kind, workload(name)["definition"]["operations"])
            output = raw_output(name, kind, values)
            document = measurement(name, kind, output, values)
            made[f"{name}.{kind}.txt"] = output.encode("utf-8")
            made[f"{name}.{kind}.json"] = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return made


def differing() -> list[str]:
    """Return the names of files that are not saved with the same bytes, and of saved files that are not made."""
    saved = {path.name: path.read_bytes() for path in DIRECTORY.iterdir()}
    made = files()
    return sorted(name for name in saved.keys() | made.keys() if saved.get(name) != made.get(name))


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["--write"]):
        print("usage: performance_workflows.py [--write]", file=sys.stderr)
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

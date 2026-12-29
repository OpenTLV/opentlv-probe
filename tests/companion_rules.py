# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The rules of the companion artifacts that a JSON Schema cannot express.

A plain transcription of `docs/workload.md` and `docs/energy-evidence.md`
that checks the published examples. It is not part of the package and expects
documents that are valid against their schemas. All arithmetic is exact.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Iterator, Sequence
from fractions import Fraction
from typing import Any

from opentlv_probe import canonicalize

Violation = tuple[str, str]
"""The code of the violated rule and the JSON Pointer of the contradiction."""

CACHE_EVENTS = ("Dr", "Dw", "I1mr", "D1mr", "D1mw", "ILmr", "DLmr", "DLmw")
BRANCH_EVENTS = ("Bc", "Bcm", "Bi", "Bim")
# Each miss and the event that it can never exceed.
BOUNDS = (
    ("I1mr", "Ir"),
    ("ILmr", "I1mr"),
    ("D1mr", "Dr"),
    ("DLmr", "D1mr"),
    ("D1mw", "Dw"),
    ("DLmw", "D1mw"),
    ("Bcm", "Bc"),
    ("Bim", "Bi"),
)


def decimal(value: Fraction, places: int, *, up: bool = False) -> str:
    """Write a number with at most `places` decimal places, rounded half to even or up."""
    scaled = value * 10**places
    units = math.ceil(scaled) if up else round(scaled)
    whole, rest = divmod(units, 10**places)
    digits = str(rest).zfill(places).rstrip("0")
    return f"{whole}.{digits}" if digits else str(whole)


# Workloads


def workload_digest(workload: Any) -> str:
    covered = {name: workload[name] for name in ("schema", "definition")}
    return "sha256:" + hashlib.sha256(canonicalize(covered).encode("utf-8")).hexdigest()


def workload_violations(workload: Any, at: str = "") -> Iterator[Violation]:
    definition = workload["definition"]
    inputs, repetitions = definition["inputs"], definition["repetitions"]
    if definition["operations"] != len(inputs) * repetitions:
        yield "workload.count", f"{at}/definition/operations"
    if definition["bytes"] != sum(item["bytes"] for item in inputs) * repetitions:
        yield "workload.count", f"{at}/definition/bytes"
    if workload["digest"] != workload_digest(workload):
        yield "workload.digest", f"{at}/digest"


# Profiles


def count(profile: Any, event: str) -> int | None:
    value = profile["events"][event].get("count")
    assert value is None or isinstance(value, int)
    return value


def profile_violations(profile: Any, at: str = "") -> Iterator[Violation]:
    yield from workload_violations(profile["workload"], f"{at}/workload")
    settings = profile["valgrind"]
    for events, enabled in (
        (CACHE_EVENTS, settings["cache_simulation"] is not None),
        (BRANCH_EVENTS, settings["branch_simulation"]),
    ):
        for event in events:
            if (profile["events"][event]["status"] == "disabled") is enabled:
                yield "profile.event", f"{at}/events/{event}"
    for event, bound in BOUNDS:
        misses, limit = count(profile, event), count(profile, bound)
        if misses is not None and limit is not None and misses > limit:
            yield "profile.count", f"{at}/events/{event}"


# Calibrations


def kind(workload: Any) -> str:
    """The kind of a workload, which an entry of a calibration domain names."""
    return canonicalize({name: workload["definition"][name] for name in ("operation", "outcome", "region")})


def per_operation(profile: Any, event: str) -> Fraction:
    value = count(profile, event)
    assert value is not None
    return Fraction(value, profile["workload"]["definition"]["operations"])


def net(reading: Any) -> int:
    value = reading["energy_uj"] - (reading["idle_uj"] or 0)
    assert isinstance(value, int)
    return value


def measured(sample: Any, readings: Sequence[Any]) -> Fraction:
    """The native energy of one operation in nanojoules, over all given readings."""
    operations = sample["profile"]["workload"]["definition"]["operations"]
    return Fraction(1000 * sum(map(net, readings)), operations * sum(item["executions"] for item in readings))


def energy(profile: Any, coefficients: dict[str, str]) -> Fraction:
    """The energy of one operation in nanojoules, as the model gives it."""
    return sum((Fraction(value) * per_operation(profile, event) for event, value in coefficients.items()), Fraction())


def with_role(calibration: Any, role: str) -> list[Any]:
    return [sample for sample in calibration["samples"] if sample["role"] == role]


def fit(samples: Sequence[Any], events: Sequence[str]) -> list[Fraction] | None:
    """Solve the normal equations of the relative least squares, or return `None`."""
    rows = [[per_operation(s["profile"], event) / measured(s, s["readings"]) for event in events] for s in samples]
    size = len(events)
    matrix = [[sum((r[i] * r[j] for r in rows), Fraction()) for j in range(size)] for i in range(size)]
    for i, line in enumerate(matrix):
        line.append(sum((r[i] for r in rows), Fraction()))
    for i in range(size):
        pivot = next((r for r in range(i, size) if matrix[r][i]), None)
        if pivot is None:
            return None
        matrix[i], matrix[pivot] = matrix[pivot], matrix[i]
        matrix[i] = [value / matrix[i][i] for value in matrix[i]]
        for r in range(size):
            if r != i:
                matrix[r] = [a - matrix[r][i] * b for a, b in zip(matrix[r], matrix[i], strict=True)]
    return [line[-1] for line in matrix]


def max_error(samples: Sequence[Any], coefficients: dict[str, str]) -> str:
    """The largest relative error of a single reading."""
    errors = []
    for sample in samples:
        predicted = energy(sample["profile"], coefficients)
        errors += [abs(measured(sample, [reading]) - predicted) / predicted for reading in sample["readings"]]
    return decimal(max(errors), 4, up=True)


def calibration_violations(calibration: Any) -> Iterator[Violation]:
    samples = calibration["samples"]
    for i, sample in enumerate(samples):
        yield from profile_violations(sample["profile"], f"/samples/{i}/profile")

    coefficients = calibration["model"]["coefficients"]
    domain = {canonicalize(entry) for entry in calibration["domain"]}
    seen: set[tuple[str, str]] = set()
    usable = True
    for i, sample in enumerate(samples):
        profile, at = sample["profile"], f"/samples/{i}/profile"
        key = (profile["workload"]["digest"], profile["build"]["sha256"])
        found = [
            (key in seen, at),
            (profile["platform"] != calibration["target"]["platform"], f"{at}/platform"),
            (canonicalize(profile["valgrind"]) != canonicalize(calibration["valgrind"]), f"{at}/valgrind"),
            (kind(profile["workload"]) not in domain, f"{at}/workload/definition"),
            *((count(profile, event) is None, f"{at}/events/{event}") for event in coefficients),
        ]
        seen.add(key)
        for violated, pointer in found:
            if violated:
                usable = False
                yield "calibration.sample", pointer

    def inputs(sample: Any) -> set[str]:
        return {item["sha256"] for item in sample["profile"]["workload"]["definition"]["inputs"]}

    trained = set().union(*(inputs(sample) for sample in with_role(calibration, "training")))
    for i, sample in enumerate(samples):
        if sample["role"] == "holdout" and inputs(sample) & trained:
            yield "calibration.split", f"/samples/{i}"

    subtracted = calibration["measurement"]["idle"] == "subtracted"
    for i, sample in enumerate(samples):
        for j, reading in enumerate(sample["readings"]):
            if (reading["idle_uj"] is not None) is not subtracted or net(reading) <= 0:
                usable = False
                yield "calibration.reading", f"/samples/{i}/readings/{j}/idle_uj"
    if not usable:
        return

    training, holdout = with_role(calibration, "training"), with_role(calibration, "holdout")
    baseline = {"Ir": calibration["baseline"]["coefficient"]}
    for recorded, pointer in ((coefficients, "/model/coefficients"), (baseline, "/baseline/coefficient")):
        solution = fit(training, list(recorded))
        if solution is None or [decimal(max(c, Fraction()), 12) for c in solution] != list(recorded.values()):
            yield "calibration.fit", pointer
    for recorded, member in ((coefficients, "model"), (baseline, "baseline")):
        if max_error(holdout, recorded) != calibration[member]["max_error"]:
            yield "calibration.validation", f"/{member}/max_error"


def insufficient(calibration: Any) -> list[str]:
    """The conditions of the minimum standard that a valid calibration does not meet."""
    training, holdout = with_role(calibration, "training"), with_role(calibration, "holdout")
    model = calibration["model"]
    events = len(model["coefficients"])
    readings = [reading for sample in calibration["samples"] for reading in sample["readings"]]

    def workloads(samples: Sequence[Any]) -> int:
        return len({sample["profile"]["workload"]["digest"] for sample in samples})

    conditions = {
        "training-workloads": workloads(training) >= max(4, 2 * events),
        "holdout-workloads": workloads(holdout) >= 3,
        "holdout-implementations": len({canonicalize(s["profile"]["implementation"]) for s in holdout}) >= 2,
        "domain-coverage": {canonicalize(entry) for entry in calibration["domain"]}
        <= {kind(sample["profile"]["workload"]) for sample in holdout},
        "readings": all(len(sample["readings"]) >= 5 for sample in calibration["samples"]),
        "resolution": all(net(r) >= 100 * calibration["measurement"]["resolution_uj"] for r in readings),
        "error": Fraction(model["max_error"]) <= Fraction(1, 4),
        "baseline": events == 1 or Fraction(model["max_error"]) < Fraction(calibration["baseline"]["max_error"]),
    }
    return [name for name, met in conditions.items() if not met]


# Compatibility


def comparison_refusals(first: Any, second: Any) -> list[str]:
    """Why the counts of two valid profiles cannot be compared."""
    conditions = {
        "workload": first["workload"]["digest"] == second["workload"]["digest"],
        "platform": first["platform"] == second["platform"],
        "valgrind-version": first["valgrind"]["version"] == second["valgrind"]["version"],
        "simulation-settings": _settings(first) == _settings(second),
    }
    return [name for name, met in conditions.items() if not met]


def _settings(document: Any) -> str:
    return canonicalize({name: value for name, value in document["valgrind"].items() if name != "version"})


def estimate_refusals(profile: Any, calibration: Any) -> list[str]:
    """Why a valid calibration gives no energy for a valid profile."""
    events = list(calibration["model"]["coefficients"])
    available = all(count(profile, event) is not None for event in events)
    conditions = {
        "calibration-insufficient": not insufficient(calibration),
        "platform": profile["platform"] == calibration["target"]["platform"],
        "valgrind-version": profile["valgrind"]["version"] == calibration["valgrind"]["version"],
        "simulation-settings": _settings(profile) == _settings(calibration),
        "event-unavailable": available,
        "workload-domain": kind(profile["workload"]) in {canonicalize(entry) for entry in calibration["domain"]},
        "workload-range": not available or _in_range(profile, calibration, events),
    }
    return [name for name, met in conditions.items() if not met]


def _in_range(profile: Any, calibration: Any, events: Sequence[str]) -> bool:
    def features(item: Any) -> list[Fraction]:
        instructions = per_operation(item, "Ir")
        return [instructions, *(per_operation(item, event) / instructions for event in events if event != "Ir")]

    ranges = zip(*(features(sample["profile"]) for sample in with_role(calibration, "holdout")), strict=True)
    return all(min(r) <= value <= max(r) for value, r in zip(features(profile), ranges, strict=True))

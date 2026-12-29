# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline import of saved time and memory measurements, their normalized values, and their compatibility.

`read_measurement` validates the bytes of a measurement, and `normalize`
returns the exact values of each sample in comparable units, each with the
place of the raw value that it comes from. `incompatibilities` returns why
a metric of two measurements cannot be compared.
`docs/performance-evidence.md` specifies the rules, the codes, and the units.

Nothing here runs a benchmark, an adapter, or a profiler, or uses the
network. No sample is left out, averaged, or repaired, and a value that is
not available is never read as zero. A document has samples of one kind, so
a time never comes from the instrumented run that counted allocations.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Any

from .reader import Diagnostic, json_text
from .workload import SavedDocument, read_document, workload_contradiction

MEASUREMENT_SCHEMA = "urn:opentlv:probe:schema:performance-measurement:1"
"""The schema identity of the measurement that Probe reads."""

_ALLOCATION_COUNTERS = ("allocations", "allocated_bytes", "peak_live_bytes")
_COUNTERS = {"timing": (), "allocation": _ALLOCATION_COUNTERS, "process-memory": ("peak_process_bytes",)}
"""The counters in the samples of each kind. A time is no counter, because it is never missing."""

RESOLUTIONS = 100
"""The shortest comparable time, as a multiple of the resolution of its clock."""


# Measurement -----------------------------------------------------------------


def read_measurement(data: bytes) -> SavedDocument:
    """Validate the bytes of a measurement, in the order of `docs/performance-evidence.md`."""
    return read_document(data, MEASUREMENT_SCHEMA, "measurement", measurement_contradiction)


def measurement_contradiction(measurement: dict[str, Any]) -> Diagnostic | None:
    """Return the first contradiction in a measurement that is valid against its schema."""
    return (
        workload_contradiction(measurement["workload"], "/workload")
        or _selection_contradiction(measurement)
        or _sample_contradiction(measurement)
    )


def _selection_contradiction(measurement: dict[str, Any]) -> Diagnostic | None:
    selection = measurement["source"]["selection"]
    inputs = measurement["workload"]["definition"]["inputs"]
    mix = {item["check"]["check_id"] for item in inputs if item["check"] is not None}
    if selection is None:
        if not mix:
            return None
        message = "inputs have a check, but there is no selection"
        return Diagnostic("measurement.selection", message, "/source/selection")
    if not mix:
        message = "there is a selection, but no input has a check"
        return Diagnostic("measurement.selection", message, "/source/selection")
    excluded: set[str] = set()
    for index, item in enumerate(selection["excluded"]):
        check = item["check"]["check_id"]
        if check in mix or check in excluded:
            message = f"the excluded check {check} is {'in the input mix' if check in mix else 'already listed'}"
            return Diagnostic("measurement.selection", message, f"/source/selection/excluded/{index}")
        excluded.add(check)
    return None


def _sample_contradiction(measurement: dict[str, Any]) -> Diagnostic | None:
    method, samples = measurement["method"], measurement["samples"]
    if method.get("window") == "process-lifetime" and method["process"] != "fresh":
        message = "the peak of a process lifetime needs a fresh process for each sample"
        return Diagnostic("measurement.method", message, "/method/process")

    places: dict[str, int] = {}
    for index, sample in enumerate(samples):
        first = places.setdefault(sample["id"], index)
        if first != index:
            return Diagnostic("measurement.sample", f"the sample {first} has the same id", f"/samples/{index}/id")

    counters = _COUNTERS[measurement["kind"]]
    for index, sample in enumerate(samples):
        for name in counters:
            status, expected = sample[name]["status"], samples[0][name]["status"]
            if (status == Missing.UNSUPPORTED) is not (expected == Missing.UNSUPPORTED):
                message = f"the counter is {status}, but {expected} in the first sample"
                return Diagnostic("measurement.counter", message, f"/samples/{index}/{name}")

    if measurement["kind"] == "allocation":
        for index, sample in enumerate(samples):
            allocations, cumulative, peak = (sample[name].get("value") for name in _ALLOCATION_COUNTERS)
            for name, value in (("allocated_bytes", cumulative), ("peak_live_bytes", peak)):
                if allocations == 0 and value:
                    message = f"{value} bytes without an allocation"
                    return Diagnostic("measurement.count", message, f"/samples/{index}/{name}")
            if peak is not None and cumulative is not None and peak > cumulative:
                message = f"{peak} is more than the {cumulative} of allocated_bytes"
                return Diagnostic("measurement.count", message, f"/samples/{index}/peak_live_bytes")
    return None


# Normalized values -----------------------------------------------------------


class Quantity(StrEnum):
    """What a normalized value states. No quantity replaces another."""

    TIME = "time-per-operation"
    THROUGHPUT = "throughput"
    ALLOCATIONS = "allocations-per-operation"
    ALLOCATED_BYTES = "allocated-bytes-per-operation"
    PEAK_LIVE_BYTES = "peak-live-bytes"
    PEAK_PROCESS_BYTES = "peak-process-bytes"


UNITS = {
    Quantity.TIME: "ns/op",
    Quantity.THROUGHPUT: "MB/s",
    Quantity.ALLOCATIONS: "allocations/op",
    Quantity.ALLOCATED_BYTES: "bytes/op",
    Quantity.PEAK_LIVE_BYTES: "bytes",
    Quantity.PEAK_PROCESS_BYTES: "bytes",
}
"""The unit of each quantity, where 1 MB is 1,000,000 bytes."""

METRICS = {
    Quantity.TIME: "elapsed_ns",
    Quantity.THROUGHPUT: "elapsed_ns",
    Quantity.ALLOCATIONS: "allocations",
    Quantity.ALLOCATED_BYTES: "allocated_bytes",
    Quantity.PEAK_LIVE_BYTES: "peak_live_bytes",
    Quantity.PEAK_PROCESS_BYTES: "peak_process_bytes",
}
"""The metric that each quantity follows from, which is its member in a sample."""


class Missing(StrEnum):
    """Why a sample has no value for a quantity."""

    UNSUPPORTED = "unsupported"
    NOT_RECORDED = "not-recorded"
    NO_BYTES = "no-bytes"
    """The workload has 0 message bytes, so there is no throughput."""


@dataclass(frozen=True, slots=True)
class Value:
    """One quantity of one sample.

    `source` is the JSON Pointer of the raw value in the measurement, and
    `raw` that value, or `None` when it was not counted. Exactly one of
    `value`, which is exact and in the unit of the quantity, and `missing`
    is present. A counted 0 is a value.
    """

    source: str
    raw: int | None
    value: Fraction | None = None
    missing: Missing | None = None


@dataclass(frozen=True, slots=True)
class NormalizedSample:
    """The quantities of one sample. `id` is unique in its measurement."""

    id: str
    values: dict[Quantity, Value]


@dataclass(frozen=True, slots=True)
class NormalizedMeasurement:
    """The samples of a valid measurement in comparable units, with their evidence.

    `measurement` is the unchanged source with its SHA-256, which also has
    the scope of a peak in its method. `samples` has every sample in the
    order of measurement, each with the same quantities. `operations` and
    `bytes` are those of the workload.
    """

    measurement: SavedDocument
    operations: int
    bytes: int
    samples: tuple[NormalizedSample, ...]


def normalize(measurement: SavedDocument) -> NormalizedMeasurement:
    """Return the exact values of every sample. Raises `ValueError` when the measurement is not valid."""
    document = measurement.document
    if document is None or document["schema"] != MEASUREMENT_SCHEMA:
        raise ValueError("not a valid measurement")
    definition = document["workload"]["definition"]
    operations, size = definition["operations"], definition["bytes"]
    values = {"timing": _timing, "allocation": _allocation, "process-memory": _process_memory}[document["kind"]]
    samples = tuple(
        NormalizedSample(sample["id"], values(sample, f"/samples/{index}", operations, size))
        for index, sample in enumerate(document["samples"])
    )
    return NormalizedMeasurement(measurement, operations, size, samples)


def _timing(sample: dict[str, Any], at: str, operations: int, size: int) -> dict[Quantity, Value]:
    elapsed, source = sample["elapsed_ns"], f"{at}/elapsed_ns"
    # Bytes per ns are GB/s.
    throughput = (
        Value(source, elapsed, Fraction(size * 1000, elapsed))
        if size
        else Value(source, elapsed, missing=Missing.NO_BYTES)
    )
    return {Quantity.TIME: Value(source, elapsed, Fraction(elapsed, operations)), Quantity.THROUGHPUT: throughput}


def _allocation(sample: dict[str, Any], at: str, operations: int, size: int) -> dict[Quantity, Value]:
    return {
        Quantity.ALLOCATIONS: _counter(sample, at, "allocations", lambda count: Fraction(count, operations)),
        Quantity.ALLOCATED_BYTES: _counter(sample, at, "allocated_bytes", lambda count: Fraction(count, operations)),
        Quantity.PEAK_LIVE_BYTES: _counter(sample, at, "peak_live_bytes", Fraction),
    }


def _process_memory(sample: dict[str, Any], at: str, operations: int, size: int) -> dict[Quantity, Value]:
    return {Quantity.PEAK_PROCESS_BYTES: _counter(sample, at, "peak_process_bytes", Fraction)}


def _counter(sample: dict[str, Any], at: str, name: str, convert: Callable[[int], Fraction]) -> Value:
    counter, source = sample[name], f"{at}/{name}"
    if counter["status"] != "counted":
        return Value(source, None, missing=Missing(counter["status"]))
    return Value(source, counter["value"], convert(counter["value"]))


# Compatibility ---------------------------------------------------------------


class Incompatibility(StrEnum):
    """Why a metric of two valid measurements cannot be compared, in the order of the contract."""

    METRIC = "metric"
    EVIDENCE = "evidence"
    WORKLOAD = "workload"
    PLATFORM = "platform"
    ENVIRONMENT = "environment"
    TOOL = "tool"
    METHOD = "method"
    BYTE_BASIS = "byte-basis"
    SAMPLE_PROCESS = "sample-process"
    TIMER_RESOLUTION = "timer-resolution"
    COUNTER_UNAVAILABLE = "counter-unavailable"


_ENVIRONMENT = ("/environment/cpu", "/environment/system_version", "/environment/configuration")
_EQUAL: dict[str, tuple[tuple[Incompatibility, tuple[str, ...]], ...]] = {
    "timing": (
        (Incompatibility.ENVIRONMENT, _ENVIRONMENT),
        (Incompatibility.METHOD, ("/method/clock/name",)),
        (Incompatibility.SAMPLE_PROCESS, ("/method/process",)),
    ),
    "allocation": (
        (Incompatibility.TOOL, ("/method/tool",)),
        (Incompatibility.METHOD, ("/method/technique", "/method/threads")),
        (Incompatibility.BYTE_BASIS, ("/method/byte_basis",)),
        (Incompatibility.SAMPLE_PROCESS, ("/method/process",)),
    ),
    "process-memory": (
        (Incompatibility.ENVIRONMENT, _ENVIRONMENT),
        (Incompatibility.METHOD, ("/method/quantity", "/method/processes", "/method/window")),
        (Incompatibility.SAMPLE_PROCESS, ("/method/process",)),
    ),
}
"""The members of each kind that must be equal, by the reason that a difference gives."""


def incompatibilities(baseline: SavedDocument, candidate: SavedDocument, metric: str) -> tuple[Diagnostic, ...]:
    """Return every reason why a metric of two valid measurements cannot be compared.

    `metric` is one of the values of `METRICS`. A reason has one entry for
    each member that differs. Raises `ValueError` when a measurement is not
    valid.
    """
    first, second = baseline.document, candidate.document
    if any(item is None or item["schema"] != MEASUREMENT_SCHEMA for item in (first, second)):
        raise ValueError("not a valid measurement")
    assert first is not None and second is not None
    sides = (("baseline", first), ("candidate", second))
    lacking = [name for name, item in sides if metric not in (_COUNTERS[item["kind"]] or ("elapsed_ns",))]
    if lacking:
        message = f"no {metric} in the kind of the {' and the '.join(lacking)}"
        return (Diagnostic(Incompatibility.METRIC.value, message, "/kind"),)

    found = []
    rules = (
        (Incompatibility.EVIDENCE, ("/evidence",)),
        (Incompatibility.WORKLOAD, ("/workload/digest",)),
        (Incompatibility.PLATFORM, ("/platform",)),
        *_EQUAL[first["kind"]],
    )
    for reason, locations in rules:
        if reason is Incompatibility.BYTE_BASIS and metric == "allocations":
            continue
        for location in locations:
            expected, value = _member(first, location), _member(second, location)
            if expected != value:
                message = f"the baseline has {json_text(expected)}, and the candidate has {json_text(value)}"
                found.append(Diagnostic(reason.value, message, location))
    for name, item in sides:
        if metric == "elapsed_ns":
            shortest = RESOLUTIONS * item["method"]["clock"]["resolution_ns"]
            affected = [index for index, sample in enumerate(item["samples"]) if sample[metric] < shortest]
            reason, what = Incompatibility.TIMER_RESOLUTION, f"are shorter than {shortest} ns"
        else:
            affected = [i for i, sample in enumerate(item["samples"]) if sample[metric]["status"] != "counted"]
            reason, what = Incompatibility.COUNTER_UNAVAILABLE, "have no value"
        if affected:
            message = f"{len(affected)} of the {len(item['samples'])} samples of the {name} {what}"
            found.append(Diagnostic(reason.value, message, f"/samples/{affected[0]}/{metric}"))
    return tuple(found)


def _member(document: dict[str, Any], location: str) -> Any:
    value: Any = document
    for name in location.split("/")[1:]:
        value = value[name]
    return value

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline comparison of saved time and memory measurements with an explicit baseline, and its artifact.

`compare_performance` summarizes the repeated samples of each quantity and
compares a candidate with a baseline. It returns the performance comparison
artifact, whose schema is published with the package.
`performance_comparison_text` returns the exact text to write.
`docs/performance-evidence.md` specifies both, with the policy for noise.

A quantity has a result of its own, and nothing is combined into a score.
Only a clear separation of the samples is an improvement or a regression.
Every decision depends only on the order of exact values. Only the text of
a number is rounded, and the bounds of a range are rounded outward.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from functools import lru_cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from referencing import Registry

from .decimals import decimal_text
from .performance import (
    METRICS,
    UNITS,
    Incompatibility,
    Missing,
    NormalizedMeasurement,
    Quantity,
    incompatibilities,
    normalize,
)
from .reader import Diagnostic, json_text
from .reporting import package_version
from .schemas import shorten
from .strictjson import parse
from .workload import SavedDocument

PERFORMANCE_COMPARISON_SCHEMA = "urn:opentlv:probe:schema:performance-comparison:1"
"""The schema identity of the performance comparison artifact."""

MINIMUM_SAMPLES = 6
"""The fewest samples of each side from which a difference can be concluded."""

NO_MEASUREMENT = "no-measurement"
"""The reason when a side has no measurement of the kind with the quantity."""

TOO_FEW_SAMPLES = "too-few-samples"
"""The reason when a side has fewer than `MINIMUM_SAMPLES` samples."""

OVERLAP = "overlap"
"""The reason when the central ranges of both sides overlap."""

_KINDS = {
    Quantity.TIME: "timing",
    Quantity.THROUGHPUT: "timing",
    Quantity.ALLOCATIONS: "allocation",
    Quantity.ALLOCATED_BYTES: "allocation",
    Quantity.PEAK_LIVE_BYTES: "allocation",
    Quantity.PEAK_PROCESS_BYTES: "process-memory",
}
_SIDES = ("baseline", "candidate")
_SCHEMA_FILE = files("opentlv_probe") / "comparison" / "schemas" / "performance-comparison-1.schema.json"


class PerformanceResult(StrEnum):
    """What the comparison of one quantity found."""

    UNAVAILABLE = "unavailable"
    """A side has no complete values. That is never a value of zero."""
    INCOMPATIBLE = "incompatible"
    """The work, the conditions, or the methods differ, so nothing is compared."""
    INCONCLUSIVE = "inconclusive"
    """There are too few samples, or they overlap."""
    EQUAL = "equal"
    """Every sample of both sides has the same value."""
    IMPROVEMENT = "improvement"
    REGRESSION = "regression"


class ContradictorySide(ValueError):
    """The measurements of one side do not belong together."""


@dataclass(frozen=True, slots=True)
class PerformanceInput:
    """A saved measurement with the path to record for it."""

    path: str
    saved: SavedDocument


# Samples ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Summary:
    """The available values of one quantity in one measurement, in ascending order, and why others are missing.

    `rank` is that of the lower bound of the central range, counted from 1,
    or `None` when there are too few values for one.
    """

    values: tuple[Fraction, ...]
    missing: dict[Missing, int]
    rank: int | None

    @property
    def median(self) -> Fraction:
        middle = len(self.values) // 2
        return (self.values[middle] + self.values[-middle - 1]) / 2

    @property
    def central(self) -> tuple[Fraction, Fraction] | None:
        """The range from the value with the rank to the one with the same rank from the other end."""
        return None if self.rank is None else (self.values[self.rank - 1], self.values[-self.rank])


def central_rank(count: int) -> int | None:
    """Return the rank of the lower bound of the central range of a number of samples.

    The range has at least the middle half of the samples, and all of them
    when they are few.
    """
    if count < MINIMUM_SAMPLES:
        return None
    return min(count // 3 - 1, -(-count // 4))


def summarize(measurement: NormalizedMeasurement, quantity: Quantity) -> Summary:
    """Summarize a quantity that the kind of the measurement has."""
    found = [sample.values[quantity] for sample in measurement.samples]
    values = sorted(item.value for item in found if item.value is not None)
    missing = Counter(item.missing for item in found if item.missing is not None)
    return Summary(
        tuple(values), {reason: missing[reason] for reason in Missing if missing[reason]}, central_rank(len(values))
    )


# Artifact --------------------------------------------------------------------


def _diagnostics(reasons: Sequence[Diagnostic]) -> list[dict[str, Any]]:
    return [{"code": item.code, "location": item.location, "message": item.message} for item in reasons]


def _summary(summary: Summary, index: int) -> dict[str, Any]:
    central = summary.central
    return {
        "measurement": index,
        "samples": len(summary.values) + sum(summary.missing.values()),
        "available": len(summary.values),
        "missing": {reason.value: count for reason, count in summary.missing.items()},
        "median": decimal_text(summary.median) if summary.values else None,
        "minimum": decimal_text(summary.values[0], -1) if summary.values else None,
        "maximum": decimal_text(summary.values[-1], 1) if summary.values else None,
        "central_range": None
        if central is None
        else {"rank": summary.rank, "low": decimal_text(central[0], -1), "high": decimal_text(central[1], 1)},
    }


def _difference(baseline: Summary, candidate: Summary) -> dict[str, Any]:
    difference = candidate.median - baseline.median
    first, second = baseline.central, candidate.central
    return {
        "absolute": decimal_text(difference),
        "low": None if first is None or second is None else decimal_text(second[0] - first[1], -1),
        "high": None if first is None or second is None else decimal_text(second[1] - first[0], 1),
        # A share of zero does not exist. It is neither 0 nor 100 percent.
        "relative_percent": decimal_text(100 * difference / baseline.median) if baseline.median else None,
    }


def _decide(
    baseline: Summary, candidate: Summary, higher_is_better: bool, locations: Sequence[str]
) -> tuple[PerformanceResult, tuple[Diagnostic, ...]]:
    """Apply the policy for noise to two complete summaries."""
    few = tuple(
        Diagnostic(TOO_FEW_SAMPLES, f"{len(side.values)} samples, and at least {MINIMUM_SAMPLES} are needed", location)
        for side, location in zip((baseline, candidate), locations, strict=True)
        if side.rank is None
    )
    first, second = baseline.central, candidate.central
    if first is None or second is None:
        return PerformanceResult.INCONCLUSIVE, few
    if baseline.values[0] == baseline.values[-1] == candidate.values[0] == candidate.values[-1]:
        return PerformanceResult.EQUAL, ()
    # Ranges that share only a bound also overlap.
    if second[0] <= first[1] and first[0] <= second[1]:
        return PerformanceResult.INCONCLUSIVE, (Diagnostic(OVERLAP, "the central ranges overlap", None),)
    better = (second[0] > first[1]) is higher_is_better
    return (PerformanceResult.IMPROVEMENT if better else PerformanceResult.REGRESSION), ()


def _metric(quantity: Quantity, sides: Sequence[Sequence[NormalizedMeasurement]]) -> dict[str, Any]:
    kind = _KINDS[quantity]
    places: list[int | None] = []
    for side in sides:
        kinds = [item.measurement.document["kind"] for item in side if item.measurement.document is not None]
        places.append(kinds.index(kind) if kind in kinds else None)
    summaries = [
        None if index is None else summarize(side[index], quantity) for side, index in zip(sides, places, strict=True)
    ]
    difference = None
    higher_is_better = quantity is Quantity.THROUGHPUT
    baseline, candidate = summaries
    first, second = places
    if baseline is None or candidate is None or first is None or second is None:
        result = PerformanceResult.UNAVAILABLE
        reasons = tuple(
            Diagnostic(NO_MEASUREMENT, f"no {kind} measurement was given", f"/{name}/measurements")
            for name, index in zip(_SIDES, places, strict=True)
            if index is None
        )
    else:
        reasons = incompatibilities(sides[0][first].measurement, sides[1][second].measurement, METRICS[quantity])
        if any(item.code != Incompatibility.COUNTER_UNAVAILABLE for item in reasons):
            result = PerformanceResult.INCOMPATIBLE
        elif reasons:
            result = PerformanceResult.UNAVAILABLE
        elif Missing.NO_BYTES in baseline.missing:
            # The workloads are equal, so neither side has a throughput.
            result = PerformanceResult.UNAVAILABLE
            message = "the workload has 0 bytes, so there is no throughput"
            reasons = (Diagnostic(Missing.NO_BYTES.value, message, "/workload/definition/bytes"),)
        else:
            locations = [f"/{name}/measurements/{index}" for name, index in zip(_SIDES, places, strict=True)]
            result, reasons = _decide(baseline, candidate, higher_is_better, locations)
            difference = _difference(baseline, candidate)
    return {
        "quantity": quantity.value,
        "unit": UNITS[quantity],
        "source": METRICS[quantity],
        "better": "higher" if higher_is_better else "lower",
        **{
            name: None if summary is None or index is None else _summary(summary, index)
            for name, summary, index in zip(_SIDES, summaries, places, strict=True)
        },
        "result": result.value,
        "reasons": _diagnostics(reasons),
        "difference": difference,
    }


def _side(name: str, inputs: Sequence[PerformanceInput]) -> dict[str, Any]:
    documents = []
    for item in inputs:
        assert item.saved.document is not None
        documents.append(item.saved.document)
    first = documents[0]
    kinds: dict[str, str] = {}
    for item, document in zip(inputs, documents, strict=True):
        kind = document["kind"]
        if kind in kinds:
            raise ContradictorySide(f"the {name} has two {kind} measurements: {kinds[kind]} and {item.path}")
        kinds[kind] = item.path
        if document["implementation"] != first["implementation"]:
            raise ContradictorySide(
                f"the {name} has measurements of different implementations: "
                f"{json_text(first['implementation'])} and {json_text(document['implementation'])}"
            )
        if document["workload"]["digest"] != first["workload"]["digest"]:
            raise ContradictorySide(
                f"the {name} has measurements of different workloads: {inputs[0].path} and {item.path}"
            )
    workload = first["workload"]
    return {
        "implementation": first["implementation"],
        "workload": {
            "name": workload["name"],
            "digest": workload["digest"],
            # The digest covers the inputs, and the measurement lists them.
            "definition": workload["definition"] | {"inputs": len(workload["definition"]["inputs"])},
        },
        "measurements": [
            {
                "path": item.path,
                "sha256": item.saved.sha256,
                **{
                    member: document[member]
                    for member in ("evidence", "kind", "source", "build", "platform", "environment", "method")
                },
                "samples": len(document["samples"]),
            }
            for item, document in zip(inputs, documents, strict=True)
        ],
    }


def compare_performance(baseline: Sequence[PerformanceInput], candidate: Sequence[PerformanceInput]) -> dict[str, Any]:
    """Return the artifact for the valid measurements of a baseline and a candidate.

    Each side has at most one measurement of each kind, all of one
    implementation and one workload, or else `ContradictorySide` is raised.
    Raises `ValueError` when a side is empty or a measurement is not valid.
    """
    if not baseline or not candidate:
        raise ValueError("a performance comparison needs a baseline and a candidate")
    sides = [[normalize(item.saved) for item in side] for side in (baseline, candidate)]
    return {
        "schema": PERFORMANCE_COMPARISON_SCHEMA,
        "probe": {"version": package_version("opentlv-probe")},
        "baseline": _side("baseline", baseline),
        "candidate": _side("candidate", candidate),
        "metrics": [_metric(quantity, sides) for quantity in Quantity],
    }


@lru_cache(maxsize=None)
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(_SCHEMA_FILE.read_text(encoding="utf-8")), registry=Registry())


def performance_comparison_text(document: dict[str, Any]) -> str:
    """Return the text of an artifact, which ends with a line feed.

    Raises `ValueError` when the artifact is invalid against its schema, or
    when a path cannot be written as strict JSON.
    """
    text = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    error = best_match(_validator().iter_errors(parse(text.encode("utf-8"))))
    if error is not None:
        pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
        raise ValueError(f"the performance comparison is invalid: {pointer}: {shorten(error.message)}")
    return text

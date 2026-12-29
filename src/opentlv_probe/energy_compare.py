# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline comparison of saved Callgrind profiles and their estimated energy, and its artifact.

`compare_energy` compares valid profiles with the first of them, which is
the reference, and returns the energy comparison artifact, whose schema is
published with the package. `energy_comparison_text` returns the exact text
to write. `docs/energy-evidence.md` specifies both.

The counts are always shown. An energy exists only where a calibration
supports it, and a comparison of energies only for equal work under equal
conditions. Energies whose intervals overlap are inconclusive. Every
decision uses exact numbers. Only the text of a number is rounded, and the
bounds of an interval are rounded outward, so that no uncertainty is lost.
"""

from __future__ import annotations

import json
import math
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

from .callgrind import NormalizedProfile, incompatibilities, normalize
from .energy import Energy, Estimate, estimate, insufficiencies
from .reader import Diagnostic
from .reporting import package_version
from .schemas import shorten
from .strictjson import parse
from .workload import SavedDocument

ENERGY_COMPARISON_SCHEMA = "urn:opentlv:probe:schema:energy-comparison:1"
"""The schema identity of the energy comparison artifact."""

SIGNIFICANT_DIGITS = 6
"""The digits of a rounded number. Digits before the decimal point are never rounded away."""

NO_CALIBRATION = "no-calibration"
"""The reason for a missing estimate when no calibration was given."""

NO_ESTIMATE = "no-estimate"
"""The reason for a comparison without energies. Its location is a pointer into the artifact."""

_SCHEMA_FILE = files("opentlv_probe") / "comparison" / "schemas" / "energy-comparison-1.schema.json"


class EnergyResult(StrEnum):
    """What the comparison of a run with the reference found."""

    REFUSED = "refused"
    """The work or the conditions differ, so neither counts nor energies are compared."""
    COUNTS_ONLY = "counts-only"
    """The counts can be compared, but at least one run has no estimate."""
    INCONCLUSIVE = "inconclusive"
    """The intervals of the energies overlap."""
    LOWER = "lower"
    HIGHER = "higher"


@dataclass(frozen=True, slots=True)
class EnergyInput:
    """A saved profile or calibration with the path to record for it."""

    path: str
    saved: SavedDocument


# Numbers ---------------------------------------------------------------------


def decimal_text(value: Fraction, direction: int = 0) -> str:
    """Write a number with `SIGNIFICANT_DIGITS` digits, rounded half to even, down (-1), or up (1).

    A number other than zero is never written as zero.
    """
    if value == 0:
        return "0"
    size = abs(value)
    # The position of the first digit: 0 for the ones, and negative after the decimal point.
    first = len(str(math.floor(size))) - 1 if size >= 1 else -len(str(math.ceil(1 / size) - 1))
    places = max(0, SIGNIFICANT_DIGITS - 1 - first)
    scaled = value * 10**places
    units = round(scaled) if direction == 0 else math.floor(scaled) if direction < 0 else math.ceil(scaled)
    whole, rest = divmod(abs(units), 10**places)
    digits = str(rest).zfill(places).rstrip("0") if places else ""
    return ("-" if units < 0 else "") + str(whole) + (f".{digits}" if digits else "")


def _energy(energy: Energy) -> dict[str, str]:
    return {
        "value": decimal_text(energy.value),
        "low": decimal_text(energy.low, -1),
        "high": decimal_text(energy.high, 1),
        "unit": energy.unit,
    }


# Artifact --------------------------------------------------------------------


def _diagnostics(reasons: Sequence[Diagnostic]) -> list[dict[str, Any]]:
    return [{"code": item.code, "location": item.location, "message": item.message} for item in reasons]


def _calibration(source: EnergyInput) -> dict[str, Any]:
    document = source.saved.document
    assert document is not None
    copied = ("id", "revision", "evidence", "target", "measurement", "valgrind", "domain", "model", "baseline")
    return {
        "path": source.path,
        "sha256": source.saved.sha256,
        **{name: document[name] for name in copied},
        "insufficiencies": _diagnostics(insufficiencies(source.saved)),
    }


def _run(
    path: str, normalized: NormalizedProfile, found: Estimate | None, reasons: Sequence[Diagnostic]
) -> dict[str, Any]:
    profile = normalized.profile.document
    assert profile is not None
    workload = profile["workload"]
    counters: dict[str, Any] = {}
    for event, counter in normalized.counters.items():
        counters[event] = {"status": counter.status.value}
        if counter.count is not None and counter.per_operation is not None:
            counters[event] |= {"count": counter.count, "per_operation": decimal_text(counter.per_operation)}
    return {
        "path": path,
        "sha256": normalized.profile.sha256,
        **{name: profile[name] for name in ("source", "implementation", "build", "platform", "valgrind")},
        "workload": {
            "name": workload["name"],
            "digest": workload["digest"],
            # The digest covers the inputs, and the profile lists them.
            "definition": workload["definition"] | {"inputs": len(workload["definition"]["inputs"])},
        },
        "unit": normalized.unit,
        "counters": counters,
        "estimate": None
        if found is None
        else {
            "evidence": "synthetic" if found.synthetic else "native",
            "per_million": _energy(found.per_million),
            "per_operation": _energy(found.per_operation),
            "region": _energy(found.region),
            "max_error": decimal_text(found.max_error, 1),
            "baseline_error": decimal_text(found.baseline_error, 1),
        },
        "reasons": _diagnostics(reasons),
    }


def _comparison(
    index: int, reasons: Sequence[Diagnostic], reference: Estimate | None, found: Estimate | None
) -> dict[str, Any]:
    difference = None
    if reasons:
        result = EnergyResult.REFUSED
    elif reference is None or found is None:
        result = EnergyResult.COUNTS_ONLY
        reasons = [
            Diagnostic(NO_ESTIMATE, "the run has no estimate", f"/runs/{number}/reasons")
            for number, item in ((0, reference), (index, found))
            if item is None
        ]
    else:
        first, second = reference.per_million, found.per_million
        # Intervals that share only a bound also overlap.
        result = (
            EnergyResult.LOWER
            if second.high < first.low
            else EnergyResult.HIGHER
            if second.low > first.high
            else EnergyResult.INCONCLUSIVE
        )
        difference = _energy(
            Energy(second.value - first.value, second.low - first.high, second.high - first.low, first.unit)
        )
    return {
        "run": index,
        "reference": 0,
        "result": result.value,
        "reasons": _diagnostics(reasons),
        "difference": difference,
    }


def compare_energy(profiles: Sequence[EnergyInput], calibration: EnergyInput | None = None) -> dict[str, Any]:
    """Return the artifact for one or more valid profiles, of which the first is the reference.

    Runs are never compared with each other, only with the reference, and
    never ranked. Raises `ValueError` without a profile, or when a document
    is not valid.
    """
    if not profiles:
        raise ValueError("an energy comparison needs at least one profile")
    runs, estimates = [], []
    for item in profiles:
        if calibration is None:
            missing = Diagnostic(NO_CALIBRATION, "no calibration was given", None)
            normalized, found, reasons = normalize(item.saved), None, (missing,)
        else:
            result = estimate(item.saved, calibration.saved)
            normalized, found, reasons = result.normalized, result.estimate, result.reasons
        runs.append(_run(item.path, normalized, found, reasons))
        estimates.append(found)
    return {
        "schema": ENERGY_COMPARISON_SCHEMA,
        "probe": {"version": package_version("opentlv-probe")},
        "calibration": None if calibration is None else _calibration(calibration),
        "runs": runs,
        "comparisons": [
            _comparison(index, incompatibilities(profiles[0].saved, item.saved), estimates[0], estimates[index])
            for index, item in enumerate(profiles)
            if index > 0
        ],
    }


@lru_cache(maxsize=None)
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(_SCHEMA_FILE.read_text(encoding="utf-8")), registry=Registry())


def energy_comparison_text(document: dict[str, Any]) -> str:
    """Return the text of an artifact, which ends with a line feed.

    Raises `ValueError` when the artifact is invalid against its schema, or
    when a path cannot be written as strict JSON.
    """
    text = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    error = best_match(_validator().iter_errors(parse(text.encode("utf-8"))))
    if error is not None:
        pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
        raise ValueError(f"the energy comparison is invalid: {pointer}: {shorten(error.message)}")
    return text

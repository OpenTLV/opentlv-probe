# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline estimate of energy from a saved Callgrind profile and a calibration.

`read_calibration` validates the bytes of a calibration and recomputes its
coefficients and errors from its samples. `insufficiencies` decides whether
a valid calibration has enough evidence, and `estimate` returns either the
energy of a profile with its uncertainty and provenance, or every reason why
there is none. `docs/energy-evidence.md` specifies the rules, the codes, the
reasons, and the calculation.

An estimate is a prediction for the target of the calibration, not a
measurement. Nothing here runs Callgrind or reads a sensor, and no energy is
ever derived from a profiled run or a duration. The counts are always
returned, and a missing estimate is never zero. All arithmetic is exact.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Any

from .callgrind import EVENTS, NormalizedProfile, normalize, profile_contradiction
from .canonical import canonicalize
from .reader import Diagnostic, json_text
from .schemas import shorten
from .workload import SavedDocument, read_document

CALIBRATION_SCHEMA = "urn:opentlv:probe:schema:energy-calibration:1"
"""The schema identity of the calibration that Probe reads."""

COEFFICIENT_PLACES = 12
"""The decimal places of a coefficient, which is rounded half to even."""

ERROR_PLACES = 4
"""The decimal places of a largest error, which is rounded up."""

# The minimum standard of version 1.
_TRAINING_WORKLOADS = 4
_TRAINING_WORKLOADS_PER_EVENT = 2
_HOLDOUT_WORKLOADS = 3
_HOLDOUT_IMPLEMENTATIONS = 2
_READINGS = 5
_RESOLUTIONS = 100
_LARGEST_ERROR = Fraction(1, 4)


# Calculation -----------------------------------------------------------------


def _decimal(value: Fraction, places: int) -> str:
    """Write a number that has at most `places` decimal places, without superfluous zeros."""
    whole, rest = divmod(int(value * 10**places), 10**places)
    digits = str(rest).zfill(places).rstrip("0")
    return f"{whole}.{digits}" if digits else str(whole)


def _net(reading: dict[str, Any]) -> int:
    """Return the net energy of a reading in microjoules."""
    energy: int = reading["energy_uj"] - (reading["idle_uj"] or 0)
    return energy


def _count(profile: dict[str, Any], event: str) -> int | None:
    count: int | None = profile["events"][event].get("count")
    return count


def _with_role(calibration: dict[str, Any], role: str) -> list[dict[str, Any]]:
    return [sample for sample in calibration["samples"] if sample["role"] == role]


def _coefficients(calibration: dict[str, Any]) -> dict[str, Fraction]:
    """Return the coefficients of the model in nJ for each event, in the order of `EVENTS`."""
    recorded = calibration["model"]["coefficients"]
    return {event: Fraction(recorded[event]) for event in EVENTS if event in recorded}


def _fit(samples: Sequence[dict[str, Any]], events: Sequence[str]) -> list[Fraction] | None:
    """Return the unrounded coefficients of the relative least squares, or `None` without a unique solution.

    Each sample gives the row x = count * executions / (1000 * net energy),
    in which the operations cancel out, and the coefficients c minimize the
    sum of (c * x - 1)**2. The normal equations are solved with integers by
    the elimination of Bareiss. Their common denominator is its first
    divisor, which keeps the numbers as short as that denominator.
    """
    rows = []
    for sample in samples:
        executions = sum(reading["executions"] for reading in sample["readings"])
        denominator = 1000 * sum(map(_net, sample["readings"]))
        row = [sample["profile"]["events"][event]["count"] * executions for event in events] + [denominator]
        divisor = math.gcd(*row)
        rows.append([value // divisor for value in row])
    common = math.prod(row[-1] ** 2 for row in rows)
    size = len(events)
    matrix = [[0] * (size + 1) for _ in events]
    for row in rows:
        factor = common // row[-1] ** 2
        for i in range(size):
            for j in range(i, size + 1):
                matrix[i][j] += row[i] * row[j] * factor

    # The matrix is symmetric and has no negative eigenvalue, so only the part above
    # the diagonal is needed, and a pivot is zero only when there is no unique solution.
    previous = common
    for k in range(size):
        pivot = matrix[k][k]
        if pivot == 0:
            return None
        for i in range(k + 1, size):
            for j in range(i, size + 1):
                matrix[i][j] = (pivot * matrix[i][j] - matrix[k][i] * matrix[k][j]) // previous
        previous = pivot
    numerators = [0] * size
    for i in reversed(range(size)):
        known = sum(matrix[i][j] * numerators[j] for j in range(i + 1, size))
        numerators[i] = (previous * matrix[i][size] - known) // matrix[i][i]
    return [Fraction(numerator, previous) for numerator in numerators]


def _max_error(samples: Sequence[dict[str, Any]], coefficients: dict[str, Fraction]) -> Fraction:
    """Return the largest relative error of a single reading, rounded up."""
    largest = Fraction(0)
    for sample in samples:
        # The energy of one execution of the region. The operations cancel out.
        predicted = sum(value * sample["profile"]["events"][event]["count"] for event, value in coefficients.items())
        measured = [Fraction(1000 * _net(reading), reading["executions"]) for reading in sample["readings"]]
        largest = max(largest, *(abs(value - predicted) / predicted for value in (min(measured), max(measured))))
    return Fraction(math.ceil(largest * 10**ERROR_PLACES), 10**ERROR_PLACES)


# Calibration -----------------------------------------------------------------


def read_calibration(data: bytes) -> SavedDocument:
    """Validate the bytes of a calibration, in the order of `docs/energy-evidence.md`.

    A valid calibration is consistent, but `insufficiencies` decides whether
    its evidence is enough for an estimate.
    """
    return read_document(data, CALIBRATION_SCHEMA, "calibration", _contradiction)


def _valid(calibration: SavedDocument) -> dict[str, Any]:
    if calibration.document is None or calibration.document["schema"] != CALIBRATION_SCHEMA:
        raise ValueError("not a valid calibration")
    return calibration.document


def _kind(source: dict[str, Any]) -> str:
    """Return the kind of a workload definition or of an entry of the domain."""
    return canonicalize({name: source[name] for name in ("operation", "outcome", "region")})


def _contradiction(calibration: dict[str, Any]) -> Diagnostic | None:
    for index, sample in enumerate(calibration["samples"]):
        found = profile_contradiction(sample["profile"], f"/samples/{index}/profile")
        if found is not None:
            return found
    for rule in (_sample_errors, _split_errors, _reading_errors, _model_errors):
        found = next(rule(calibration), None)
        if found is not None:
            return found
    return None


def _sample_errors(calibration: dict[str, Any]) -> Iterator[Diagnostic]:
    def error(message: str, location: str) -> Diagnostic:
        return Diagnostic("calibration.sample", message, location)

    domain = {_kind(entry) for entry in calibration["domain"]}
    seen: dict[tuple[str, str], int] = {}
    for index, sample in enumerate(calibration["samples"]):
        profile, at = sample["profile"], f"/samples/{index}/profile"
        first = seen.setdefault((profile["workload"]["digest"], profile["build"]["sha256"]), index)
        if first != index:
            yield error(f"sample {first} already has this workload and build", at)
        if profile["platform"] != calibration["target"]["platform"]:
            yield error("the platform is not that of the target", f"{at}/platform")
        if profile["valgrind"] != calibration["valgrind"]:
            yield error("the Valgrind version or settings are not those of the calibration", f"{at}/valgrind")
        if _kind(profile["workload"]["definition"]) not in domain:
            yield error("the workload is not in the domain", f"{at}/workload/definition")
        for event in _coefficients(calibration):
            if _count(profile, event) is None:
                message = f"the model needs the event, which is {profile['events'][event]['status']}"
                yield error(message, f"{at}/events/{event}")


def _split_errors(calibration: dict[str, Any]) -> Iterator[Diagnostic]:
    def inputs(sample: dict[str, Any]) -> set[str]:
        return {item["sha256"] for item in sample["profile"]["workload"]["definition"]["inputs"]}

    trained: set[str] = set().union(*map(inputs, _with_role(calibration, "training")))
    for index, sample in enumerate(calibration["samples"]):
        shared = inputs(sample) & trained if sample["role"] == "holdout" else set()
        if shared:
            message = f"the holdout workload has the input {min(shared)} of a training workload"
            yield Diagnostic("calibration.split", message, f"/samples/{index}")


def _reading_errors(calibration: dict[str, Any]) -> Iterator[Diagnostic]:
    policy = calibration["measurement"]["idle"]
    for index, sample in enumerate(calibration["samples"]):
        for number, reading in enumerate(sample["readings"]):
            message = None
            if (reading["idle_uj"] is not None) is not (policy == "subtracted"):
                message = f"{json_text(reading['idle_uj'])} contradicts the idle policy {policy}"
            elif _net(reading) <= 0:
                message = f"the net energy of {_net(reading)} microjoules is not positive"
            if message is not None:
                location = f"/samples/{index}/readings/{number}/idle_uj"
                yield Diagnostic("calibration.reading", message, location)


def _model_errors(calibration: dict[str, Any]) -> Iterator[Diagnostic]:
    training, holdout = _with_role(calibration, "training"), _with_role(calibration, "holdout")
    baseline = calibration["baseline"]
    models = (
        ("/model", "/model/coefficients", _coefficients(calibration), calibration["model"]["max_error"]),
        ("/baseline", "/baseline/coefficient", {"Ir": Fraction(baseline["coefficient"])}, baseline["max_error"]),
    )
    for _, location, recorded, _ in models:
        message = _fit_error(training, recorded)
        if message is not None:
            yield Diagnostic("calibration.fit", message, location)
    for member, _, recorded, error in models:
        largest = _max_error(holdout, recorded)
        if largest != Fraction(error):
            message = f"the holdout samples give {shorten(_decimal(largest, ERROR_PLACES))}"
            yield Diagnostic("calibration.validation", message, f"{member}/max_error")


def _fit_error(training: Sequence[dict[str, Any]], recorded: dict[str, Fraction]) -> str | None:
    solution = _fit(training, list(recorded))
    if solution is None:
        return f"the training samples give no unique solution for {', '.join(recorded)}"
    fitted = {event: round(value, COEFFICIENT_PLACES) for event, value in zip(recorded, solution, strict=True)}
    for event, value in fitted.items():
        if value <= 0:
            return f"the training samples give no positive coefficient for {event}"
    for event, value in fitted.items():
        if value != recorded[event]:
            return f"the training samples give {shorten(_decimal(value, COEFFICIENT_PLACES))} for {event}"
    return None


# Minimum standard ------------------------------------------------------------


class Insufficiency(StrEnum):
    """A condition of the minimum standard that a valid calibration does not meet, in their order."""

    TRAINING_WORKLOADS = "training-workloads"
    HOLDOUT_WORKLOADS = "holdout-workloads"
    HOLDOUT_IMPLEMENTATIONS = "holdout-implementations"
    DOMAIN_COVERAGE = "domain-coverage"
    READINGS = "readings"
    RESOLUTION = "resolution"
    ERROR = "error"
    BASELINE = "baseline"


def insufficiencies(calibration: SavedDocument) -> tuple[Diagnostic, ...]:
    """Return every condition of the minimum standard that a valid calibration does not meet.

    The code of each diagnostic is an `Insufficiency`, and its location a
    pointer into the calibration. Raises `ValueError` when the calibration is
    not valid.
    """
    return tuple(_insufficiencies(_valid(calibration)))


def _insufficiencies(calibration: dict[str, Any]) -> Iterator[Diagnostic]:
    def workloads(samples: Sequence[dict[str, Any]]) -> int:
        return len({sample["profile"]["workload"]["digest"] for sample in samples})

    def missing(reason: Insufficiency, message: str, location: str) -> Diagnostic:
        return Diagnostic(reason.value, message, location)

    samples = calibration["samples"]
    training, holdout = _with_role(calibration, "training"), _with_role(calibration, "holdout")
    model, baseline = calibration["model"], calibration["baseline"]
    events = len(model["coefficients"])

    required = max(_TRAINING_WORKLOADS, _TRAINING_WORKLOADS_PER_EVENT * events)
    if (found := workloads(training)) < required:
        message = f"{found} different training workloads, and {required} are needed"
        yield missing(Insufficiency.TRAINING_WORKLOADS, message, "/samples")
    if (found := workloads(holdout)) < _HOLDOUT_WORKLOADS:
        message = f"{found} different holdout workloads, and {_HOLDOUT_WORKLOADS} are needed"
        yield missing(Insufficiency.HOLDOUT_WORKLOADS, message, "/samples")
    found = len({canonicalize(sample["profile"]["implementation"]) for sample in holdout})
    if found < _HOLDOUT_IMPLEMENTATIONS:
        message = f"{found} implementation in the holdout samples, and {_HOLDOUT_IMPLEMENTATIONS} are needed"
        yield missing(Insufficiency.HOLDOUT_IMPLEMENTATIONS, message, "/samples")

    covered = {_kind(sample["profile"]["workload"]["definition"]) for sample in holdout}
    for index, entry in enumerate(calibration["domain"]):
        if _kind(entry) not in covered:
            message = "no holdout sample has this kind of workload"
            yield missing(Insufficiency.DOMAIN_COVERAGE, message, f"/domain/{index}")
            break
    for index, sample in enumerate(samples):
        if (found := len(sample["readings"])) < _READINGS:
            message = f"the sample has {found} readings, and {_READINGS} are needed"
            yield missing(Insufficiency.READINGS, message, f"/samples/{index}/readings")
            break
    smallest = _RESOLUTIONS * calibration["measurement"]["resolution_uj"]
    location = next(
        (
            f"/samples/{index}/readings/{number}"
            for index, sample in enumerate(samples)
            for number, reading in enumerate(sample["readings"])
            if _net(reading) < smallest
        ),
        None,
    )
    if location is not None:
        message = f"the net energy is less than {smallest} microjoules, {_RESOLUTIONS} times the resolution"
        yield missing(Insufficiency.RESOLUTION, message, location)

    if Fraction(model["max_error"]) > _LARGEST_ERROR:
        message = f"the largest error {model['max_error']} is more than {float(_LARGEST_ERROR)}"
        yield missing(Insufficiency.ERROR, message, "/model/max_error")
    if events > 1 and Fraction(model["max_error"]) >= Fraction(baseline["max_error"]):
        message = f"the largest error is not less than the {baseline['max_error']} of Ir alone"
        yield missing(Insufficiency.BASELINE, message, "/model/max_error")


# Estimate --------------------------------------------------------------------


class Refusal(StrEnum):
    """Why a valid calibration gives no energy for a valid profile, in the order of the reasons."""

    CALIBRATION_INSUFFICIENT = "calibration-insufficient"
    PLATFORM = "platform"
    VALGRIND_VERSION = "valgrind-version"
    SIMULATION_SETTINGS = "simulation-settings"
    EVENT_UNAVAILABLE = "event-unavailable"
    WORKLOAD_DOMAIN = "workload-domain"
    WORKLOAD_RANGE = "workload-range"


@dataclass(frozen=True, slots=True)
class Energy:
    """An exact energy with the bounds of its interval, in `unit`.

    The interval has no stated probability. It covers the error of the model
    on the holdout readings, and not the accuracy of the instrument.
    """

    value: Fraction
    low: Fraction
    high: Fraction
    unit: str

    def _scaled(self, factor: Fraction, unit: str) -> Energy:
        return Energy(self.value * factor, self.low * factor, self.high * factor, unit)


@dataclass(frozen=True, slots=True)
class Estimate:
    """The predicted energy of a profile on the target of a calibration.

    `max_error` is the relative uncertainty, and `baseline_error` the largest
    error of the same calibration with `Ir` alone. When `synthetic` is true,
    the calibration has invented values and the estimate must be shown as
    synthetic. It then says nothing about a real computer.
    """

    per_operation: Energy
    per_million: Energy
    region: Energy
    max_error: Fraction
    baseline_error: Fraction
    synthetic: bool


@dataclass(frozen=True, slots=True)
class EstimateResult:
    """The counts of a profile, and either an estimate or every reason why there is none.

    `calibration` is the unchanged source with its SHA-256. It names the
    target and has the measurement boundary, the idle policy, and the
    accuracy of the instrument, which must be shown with an estimate. The
    code of each reason is a `Refusal`. Its location is a pointer into the
    profile, or into the calibration for `calibration-insufficient`.
    """

    normalized: NormalizedProfile
    calibration: SavedDocument
    estimate: Estimate | None
    reasons: tuple[Diagnostic, ...]


def _features(profile: dict[str, Any], events: Sequence[str]) -> list[Fraction]:
    """Return `Ir` per operation, and the ratio to `Ir` of every other event."""
    instructions = profile["events"]["Ir"]["count"]
    others = [Fraction(profile["events"][event]["count"], instructions) for event in events if event != "Ir"]
    return [Fraction(instructions, profile["workload"]["definition"]["operations"]), *others]


def _refusals(profile: dict[str, Any], calibration: dict[str, Any]) -> Iterator[Diagnostic]:
    def refused(reason: Refusal, message: str, location: str) -> Diagnostic:
        return Diagnostic(reason.value, message, location)

    def settings(document: dict[str, Any]) -> dict[str, Any]:
        return {name: value for name, value in document["valgrind"].items() if name != "version"}

    insufficient = [reason.code for reason in _insufficiencies(calibration)]
    if insufficient:
        message = f"the calibration does not meet: {', '.join(insufficient)}"
        yield refused(Refusal.CALIBRATION_INSUFFICIENT, message, "/samples")
    values = (
        (Refusal.PLATFORM, "/platform", calibration["target"]["platform"], profile["platform"]),
        (
            Refusal.VALGRIND_VERSION,
            "/valgrind/version",
            calibration["valgrind"]["version"],
            profile["valgrind"]["version"],
        ),
        (Refusal.SIMULATION_SETTINGS, "/valgrind", settings(calibration), settings(profile)),
    )
    for reason, location, expected, value in values:
        if expected != value:
            message = f"the calibration has {json_text(expected)}, and the profile has {json_text(value)}"
            yield refused(reason, message, location)

    events = list(_coefficients(calibration))
    unavailable = [event for event in events if _count(profile, event) is None]
    if unavailable:
        states = ", ".join(f"{event} is {profile['events'][event]['status']}" for event in unavailable)
        message = f"the model needs events that were not counted: {states}"
        yield refused(Refusal.EVENT_UNAVAILABLE, message, f"/events/{unavailable[0]}")
    definition = profile["workload"]["definition"]
    if _kind(definition) not in {_kind(entry) for entry in calibration["domain"]}:
        message = "the calibration does not have this operation, outcome, and region in its domain"
        yield refused(Refusal.WORKLOAD_DOMAIN, message, "/workload/definition")
    if unavailable:
        return
    holdout = [_features(sample["profile"], events) for sample in _with_role(calibration, "holdout")]
    names = ["Ir per operation", *(f"{event} per Ir" for event in events if event != "Ir")]
    ranges = zip(names, _features(profile, events), zip(*holdout, strict=True), strict=True)
    outside = [name for name, value, known in ranges if not min(known) <= value <= max(known)]
    if outside:
        message = f"outside the range of the holdout samples: {', '.join(outside)}"
        yield refused(Refusal.WORKLOAD_RANGE, message, "/events")


def estimate(profile: SavedDocument, calibration: SavedDocument) -> EstimateResult:
    """Return the estimated energy of a valid profile, or all reasons why there is none.

    The counts are always returned. Raises `ValueError` when the profile or
    the calibration is not valid.
    """
    normalized, model = normalize(profile), _valid(calibration)
    assert profile.document is not None
    reasons = tuple(_refusals(profile.document, model))
    if reasons:
        return EstimateResult(normalized, calibration, None, reasons)
    nanojoules = Fraction(0)
    for event, coefficient in _coefficients(model).items():
        count = normalized.counters[event].per_operation
        assert count is not None
        nanojoules += coefficient * count
    error = Fraction(model["model"]["max_error"])
    energy = Energy(nanojoules, nanojoules * (1 - error), nanojoules * (1 + error), "nJ per operation")
    found = Estimate(
        per_operation=energy,
        per_million=energy._scaled(Fraction(1_000_000, 10**9), "J per million operations"),
        region=energy._scaled(Fraction(normalized.operations, 10**9), "J"),
        max_error=error,
        baseline_error=Fraction(model["baseline"]["max_error"]),
        synthetic=model["evidence"] == "synthetic",
    )
    return EstimateResult(normalized, calibration, found, ())

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline import of saved Callgrind profiles and their counts per operation.

`read_profile` validates the bytes of a profile, and `check_output` compares
a valid profile with the Callgrind output that it names. `normalize` returns
the exact counts per operation, and `compare_counts` decides which profiles
can be compared with a reference and why the others cannot.
`docs/energy-evidence.md` specifies the rules, the codes, and the reasons.

Nothing here runs Callgrind, an adapter, or a sensor, or uses the network.
No count is derived, repaired, or read as zero when it is not available.
There is no energy: a profile alone never gives any.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from fractions import Fraction
from typing import Any, BinaryIO

from .canonical import canonicalize
from .reader import Diagnostic, json_text
from .schemas import shorten
from .workload import SavedDocument, read_document, workload_contradiction

PROFILE_SCHEMA = "urn:opentlv:probe:schema:callgrind-profile:1"
"""The schema identity of the profile that Probe reads."""

COUNT_UNIT = "events per operation"
"""The unit of every normalized count."""

LINE_LIMIT = 1024 * 1024
"""The longest line in bytes, with its line feed, that Probe reads in Callgrind output."""

_CACHE_EVENTS = ("Dr", "Dw", "I1mr", "D1mr", "D1mw", "ILmr", "DLmr", "DLmw")
_BRANCH_EVENTS = ("Bc", "Bcm", "Bi", "Bim")

EVENTS = ("Ir", *_CACHE_EVENTS, *_BRANCH_EVENTS)
"""The events of a profile, in their order."""

_BOUNDS = {
    "I1mr": "Ir",
    "D1mr": "Dr",
    "D1mw": "Dw",
    "ILmr": "I1mr",
    "DLmr": "D1mr",
    "DLmw": "D1mw",
    "Bcm": "Bc",
    "Bim": "Bi",
}
"""Each count of misses with the count that it can never exceed."""


class EventStatus(StrEnum):
    """Whether a profile has a count for an event. Only `counted` has a number, possibly 0."""

    COUNTED = "counted"
    DISABLED = "disabled"
    NOT_RECORDED = "not-recorded"


# Profile ---------------------------------------------------------------------


def read_profile(data: bytes) -> SavedDocument:
    """Validate the bytes of a profile, in the order of `docs/energy-evidence.md`."""
    return read_document(data, PROFILE_SCHEMA, "profile", profile_contradiction)


def profile_contradiction(profile: dict[str, Any], at: str = "") -> Diagnostic | None:
    """Return the first contradiction in a profile that is valid against its schema.

    `at` is the JSON Pointer of the profile in its document.
    """
    found = workload_contradiction(profile["workload"], f"{at}/workload")
    if found is not None:
        return found
    settings, events = profile["valgrind"], profile["events"]
    enabled = dict.fromkeys(_CACHE_EVENTS, settings["cache_simulation"] is not None)
    enabled |= dict.fromkeys(_BRANCH_EVENTS, settings["branch_simulation"])
    for event, counts in enabled.items():
        status = events[event]["status"]
        if (status == EventStatus.DISABLED) is counts:
            message = f"the event is {status}, but the settings {'' if counts else 'do not '}count it"
            return Diagnostic("profile.event", message, f"{at}/events/{event}")
    for event, bound in _BOUNDS.items():
        misses, limit = events[event].get("count"), events[bound].get("count")
        if misses is not None and limit is not None and misses > limit:
            return Diagnostic("profile.count", f"{misses} is more than the {limit} of {bound}", f"{at}/events/{event}")
    return None


def _valid(profile: SavedDocument) -> dict[str, Any]:
    if profile.document is None or profile.document["schema"] != PROFILE_SCHEMA:
        raise ValueError("not a valid profile")
    return profile.document


# Callgrind output ------------------------------------------------------------

_NUMBER = re.compile(r"[0-9]{1,20}", re.ASCII)
_CACHE = re.compile(r"([0-9]{1,20}) B, ([0-9]{1,20}) B, (?:([0-9]{1,20})-way associative|direct-mapped)", re.ASCII)
_CACHES = {"I1 cache": "i1", "D1 cache": "d1", "LL cache": "ll"}
_KEYS = frozenset({"version", "creator", "events", "totals"})
_CREATOR = "callgrind-"


@dataclass(slots=True)
class _Output:
    """The lines of a Callgrind output that a profile depends on, each with its number."""

    sha256: str = ""
    lines: dict[str, tuple[int, str]] = field(default_factory=dict)
    problem: Diagnostic | None = None

    def refuse(self, message: str, line: int | None = None) -> None:
        if self.problem is None:
            self.problem = Diagnostic("output.format", message, None if line is None else f"line {line}")


def _scan(stream: BinaryIO) -> _Output:
    """Read the output once, with at most one line in memory."""
    output, digest = _Output(), hashlib.sha256()
    number = 0
    while line := stream.readline(LINE_LIMIT + 1):
        number += 1
        digest.update(line)
        if len(line) > LINE_LIMIT:
            output.refuse(f"the line is longer than {LINE_LIMIT} bytes", number)
        name, colon, rest = line.partition(b":")
        if not colon:
            continue
        key = name.decode("ascii", "replace")
        if key == "desc":
            name, _, rest = rest.partition(b":")
            key = name.decode("ascii", "replace").strip()
            if key not in _CACHES:
                continue
        elif key not in _KEYS:
            continue
        if key in output.lines:
            output.refuse(f"{key} is already in line {output.lines[key][0]}, but Probe reads one part only", number)
        else:
            output.lines[key] = (number, rest.decode("ascii", "replace").strip())
    output.sha256 = digest.hexdigest()
    return output


def _quoted(text: str) -> str:
    return shorten(json_text(text))


def _counts(output: _Output) -> tuple[str, dict[str, int]]:
    """Return the version of Callgrind and the total of each event, or refuse the format."""
    lines = output.lines
    for key in ("creator", "events", "totals"):
        if key not in lines:
            output.refuse(f"the output has no line {key}")
    if output.problem is not None:
        return "", {}
    if "version" in lines and lines["version"][1] != "1":
        output.refuse(f"unsupported format version {_quoted(lines['version'][1])}", lines["version"][0])
    creator = lines["creator"][1]
    if not creator.startswith(_CREATOR):
        output.refuse(f"the creator {_quoted(creator)} is not Callgrind", lines["creator"][0])
    names, numbers = lines["events"][1].split(), lines["totals"][1].split()
    if len(set(names)) < len(names):
        repeated = next(name for index, name in enumerate(names) if name in names[:index])
        output.refuse(f"the event {_quoted(repeated)} occurs more than once", lines["events"][0])
    for item in numbers:
        if _NUMBER.fullmatch(item) is None:
            output.refuse(f"{_quoted(item)} is not a count", lines["totals"][0])
    if len(numbers) > len(names):
        output.refuse(f"{len(numbers)} counts for {len(names)} events", lines["totals"][0])
    if output.problem is not None:
        return "", {}
    # The format drops zeros at the end of a line.
    totals = [int(item) for item in numbers] + [0] * (len(names) - len(numbers))
    return creator.removeprefix(_CREATOR), dict(zip(names, totals, strict=True))


def _cache(text: str) -> dict[str, int] | None:
    """Return the cache that a `desc:` line describes, or `None` when it has no such description."""
    match = _CACHE.fullmatch(text)
    if match is None:
        return None
    size, line_size, ways = match.groups()
    return {"size": int(size), "associativity": int(ways or 1), "line_size": int(line_size)}


def check_output(profile: SavedDocument, stream: BinaryIO) -> Diagnostic | None:
    """Return the first contradiction between a valid profile and its Callgrind output, or `None`.

    `stream` has the bytes of the file that `source.raw_sha256` names. It is
    read once, line by line, so its size is not limited. A location is a
    line of the output, or a JSON Pointer into the profile. Raises
    `ValueError` when the profile is not valid.
    """
    document = _valid(profile)
    output = _scan(stream)
    if output.sha256 != document["source"]["raw_sha256"]:
        return Diagnostic("output.sha256", f"the output has the SHA-256 {output.sha256}", "/source/raw_sha256")
    version, totals = _counts(output)
    if output.problem is not None:
        return output.problem

    settings = document["valgrind"]
    if version != settings["version"]:
        return Diagnostic("output.version", f"the output has the version {_quoted(version)}", "/valgrind/version")
    simulated = settings["cache_simulation"]
    for name, member in _CACHES.items():
        text = output.lines.get(name, (0, ""))[1]
        # Without cache simulation, Callgrind writes these lines without a value.
        if (text != "") if simulated is None else (_cache(text) != simulated[member]):
            location = "/valgrind/cache_simulation" + ("" if simulated is None else f"/{member}")
            return Diagnostic("output.settings", f"the output describes the {name} as {_quoted(text)}", location)

    unknown = next((name for name in totals if name not in EVENTS), None)
    if unknown is not None:
        message = f"a profile cannot have the event {_quoted(unknown)}"
        return Diagnostic("output.event", message, f"line {output.lines['events'][0]}")
    for event in EVENTS:
        recorded, found = document["events"][event].get("count"), totals.get(event)
        if recorded != found:
            message = "the output does not have the event" if found is None else f"the output has the count {found}"
            return Diagnostic("output.count", message, f"/events/{event}")
    return None


# Counts per operation --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Counter:
    """One event of a profile.

    `count` is the recorded total of the measured region, and `per_operation`
    the exact quotient of it and the operations. Both are `None` when the
    event was not counted, which is never the same as 0.
    """

    status: EventStatus
    count: int | None = None
    per_operation: Fraction | None = None


@dataclass(frozen=True, slots=True)
class NormalizedProfile:
    """The counts of a valid profile per operation, with their evidence.

    `profile` is the unchanged source with its SHA-256. `counters` has every
    event in the order of `EVENTS`, in the unit `COUNT_UNIT`.
    """

    profile: SavedDocument
    operations: int
    counters: dict[str, Counter]
    unit: str = COUNT_UNIT


def normalize(profile: SavedDocument) -> NormalizedProfile:
    """Return the exact counts per operation. Raises `ValueError` when the profile is not valid."""
    document = _valid(profile)
    operations = document["workload"]["definition"]["operations"]
    counters = {}
    for event in EVENTS:
        record = document["events"][event]
        count = record.get("count")
        quotient = None if count is None else Fraction(count, operations)
        counters[event] = Counter(EventStatus(record["status"]), count, quotient)
    return NormalizedProfile(profile, operations, counters)


# Compatibility ---------------------------------------------------------------


class Incompatibility(StrEnum):
    """Why the counts of two valid profiles cannot be compared, in the order of the reasons."""

    WORKLOAD = "workload"
    PLATFORM = "platform"
    VALGRIND_VERSION = "valgrind-version"
    SIMULATION_SETTINGS = "simulation-settings"


@dataclass(frozen=True, slots=True)
class ExcludedProfile:
    """A profile that cannot be compared with the reference, with every reason.

    The code of each diagnostic is an `Incompatibility`, and its location a
    JSON Pointer that is valid in both profiles.
    """

    normalized: NormalizedProfile
    reasons: tuple[Diagnostic, ...]


@dataclass(frozen=True, slots=True)
class CountComparison:
    """The profiles that can be compared with a reference, and all others.

    Each given profile is in `comparable` or `excluded`, in the given order.
    Those in `comparable` can also be compared with each other.
    """

    reference: NormalizedProfile
    comparable: tuple[NormalizedProfile, ...]
    excluded: tuple[ExcludedProfile, ...]


def incompatibilities(reference: SavedDocument, other: SavedDocument) -> tuple[Diagnostic, ...]:
    """Return every reason why the counts of two valid profiles cannot be compared.

    The implementation and the build may differ. Raises `ValueError` when a
    profile is not valid.
    """
    first, second = _valid(reference), _valid(other)
    found = []
    if first["workload"]["digest"] != second["workload"]["digest"]:
        old, new = first["workload"]["definition"], second["workload"]["definition"]
        # The schemas of both are equal, so different digests have different definitions.
        members = ", ".join(name for name in old if canonicalize(old[name]) != canonicalize(new[name]))
        message = f"the definitions differ in: {members}"
        found.append(Diagnostic(Incompatibility.WORKLOAD.value, message, "/workload/digest"))

    def settings(document: dict[str, Any]) -> dict[str, Any]:
        return {name: value for name, value in document["valgrind"].items() if name != "version"}

    values = (
        (Incompatibility.PLATFORM, "/platform", first["platform"], second["platform"]),
        (
            Incompatibility.VALGRIND_VERSION,
            "/valgrind/version",
            first["valgrind"]["version"],
            second["valgrind"]["version"],
        ),
        (Incompatibility.SIMULATION_SETTINGS, "/valgrind", settings(first), settings(second)),
    )
    for reason, location, expected, value in values:
        if expected != value:
            message = f"the reference has {json_text(expected)}, and this profile has {json_text(value)}"
            found.append(Diagnostic(reason.value, message, location))
    return tuple(found)


def compare_counts(reference: SavedDocument, others: Sequence[SavedDocument]) -> CountComparison:
    """Divide profiles into those that can be compared with a reference and those that cannot.

    No calibration takes part, and nothing is ranked. Raises `ValueError`
    when a profile is not valid.
    """
    comparable, excluded = [], []
    for other in others:
        normalized, reasons = normalize(other), incompatibilities(reference, other)
        if reasons:
            excluded.append(ExcludedProfile(normalized, reasons))
        else:
            comparable.append(normalized)
    return CountComparison(normalize(reference), tuple(comparable), tuple(excluded))

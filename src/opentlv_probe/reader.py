# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline reading and validation of a saved report.

`read_report` takes the bytes of a report of version 5, 6, or 7 and
decides whether it is valid, unsupported, or invalid. It needs no Corpus
snapshot, adapter, or network connection, starts no process, and never
changes or repairs the report. `docs/report-reader.md` specifies the
stages, the consistency rules, and the diagnostics.

A valid report agrees with itself. Whether the recorded run succeeded is a
separate question, which `ci.result` of the report answers.

Every consistency rule compares recorded values with each other, never with
a value that another rule derived, so one wrong record does not hide
another. Text from the report is not trusted: diagnostics write it with
`json_text`, which escapes everything that could control a terminal.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, TypeAlias, cast

from .adapter import PROTOCOL_VERSIONS, Handshake, ProtocolViolation, parse_handshake, parse_response
from .canonical import canonicalize
from .evaluation import DIFFERENCE_LIMIT, MISSING, Change, Verdict, difference, expected_results, judge
from .isolation import HandshakeRelation, Isolation, IsolationMode, SessionStart, StopReason, next_step
from .known_defects import DeclarationOutcome, StaleCause
from .plan_execution import PlanStop
from .policy import CiReason, ci_result
from .reporting import (
    GROUPED_REPORT_SCHEMA,
    PLAN_REPORT_SCHEMA,
    REPORT_SCHEMAS,
    snapshot_error,
    selected_files_error,
    SESSIONS_REPORT_SCHEMA,
    group_errors,
    recorded_declarations,
    reference_errors,
    schema_violation,
)
from .resources import LimitState, ResourceLimit
from .schemas import shorten
from .session import Cleanup, ExecutionStatus, SessionStatus
from .strictjson import JsonValue, StrictJsonError, parse

Path: TypeAlias = tuple[str | int, ...]
"""The member names and indexes that lead to a value of the document."""

_CONSISTENCY_CODES = (
    "report.plan",
    "report.identity",
    "report.selection",
    "report.session",
    "report.execution",
    "report.record",
    "report.evaluation",
    "report.count",
    "report.declaration",
    "report.ci",
)
_TEXT_LIMIT = 80

_UNSAFE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ud800-\udfff\ufeff]"
)


# Text ------------------------------------------------------------------------


def escape(text: str) -> str:
    """Return a text with every character escaped that could control a terminal or the layout."""
    return _UNSAFE.sub(lambda match: f"\\u{ord(match.group()):04x}", text)


def json_text(value: JsonValue) -> str:
    """Return a value as one line of JSON that is safe to display.

    Members are sorted by name. Control characters, and the invisible
    characters that change the direction or the layout of text, are escaped.
    """
    # Outside of strings, JSON text never contains a character that needs an escape.
    return escape(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _brief(text: str) -> str:
    """Return a text of the report as a JSON string, shortened for a message."""
    if len(text) <= _TEXT_LIMIT:
        return json_text(text)
    return json_text(text[:_TEXT_LIMIT]) + "..."


def _brief_value(value: JsonValue) -> str:
    """Return a text or an object of the report as JSON, with each text shortened for a message."""
    if isinstance(value, dict):
        return ", ".join(f"{name} {_brief_value(item)}" for name, item in value.items())
    return _brief(value) if isinstance(value, str) else json_text(value)


def pointer(path: Path) -> str:
    """Return the RFC 6901 JSON Pointer of a path, or `(document)` for the whole document."""
    if not path:
        return "(document)"
    return escape("".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in path))


def _word(value: str | int | None) -> str:
    """Return an enumeration value, a number, a Boolean, or null as the report writes it."""
    return value if isinstance(value, str) else json.dumps(value)


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


# Result ----------------------------------------------------------------------


class ReadStatus(StrEnum):
    """Whether a report can be used.

    An `unsupported` report has a report or protocol version that this
    reader does not know. It may be valid for a newer Probe.
    """

    VALID = "valid"
    UNSUPPORTED = "unsupported"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """One violation, with a stable code and, where one exists, its location.

    `location` is a JSON Pointer, `(document)` for the document as a whole,
    or the line and column of a syntax error.
    """

    code: str
    message: str
    location: str | None = None

    def __str__(self) -> str:
        return ": ".join(part for part in (self.code, self.location, self.message) if part is not None)


@dataclass(frozen=True, slots=True)
class SavedReport:
    """What the reader found in the bytes of a report.

    `size` and `sha256` describe the bytes. `document` is present only for
    a valid report; treat it as read-only. `diagnostics` is empty exactly
    when the report is valid.
    """

    size: int
    sha256: str
    status: ReadStatus
    document: dict[str, Any] | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


def read_report(data: bytes) -> SavedReport:
    """Validate the bytes of a saved report, in the stages of `docs/report-reader.md`."""
    document: dict[str, Any] | None = None
    try:
        status, document, diagnostics = _read(data)
    except RecursionError:
        # A document can pass the parser close to its limit and exceed it here.
        status, diagnostics = ReadStatus.INVALID, [Diagnostic("json.syntax", "document is nested too deeply")]
    return SavedReport(len(data), hashlib.sha256(data).hexdigest(), status, document, tuple(diagnostics))


def _read(data: bytes) -> tuple[ReadStatus, dict[str, Any] | None, list[Diagnostic]]:
    try:
        value = parse(data)
    except StrictJsonError as error:
        return ReadStatus.INVALID, None, [json_diagnostic(error)]

    if not isinstance(value, dict) or "schema" not in value:
        message = "the document is not an object with a report schema identity in its member schema"
        return ReadStatus.INVALID, None, [Diagnostic("report.schema", message, pointer(()))]
    identity = value["schema"]
    if not isinstance(identity, str):
        return ReadStatus.INVALID, None, [Diagnostic("report.schema", "the identity is not a string", "/schema")]
    if identity not in REPORT_SCHEMAS:
        message = f"unsupported report schema identity {_brief(identity)}"
        return ReadStatus.UNSUPPORTED, None, [Diagnostic("report.unsupported", message, "/schema")]

    violation = schema_violation(identity, value)
    if violation is not None:
        location = pointer(tuple(violation.absolute_path))
        return ReadStatus.INVALID, None, [Diagnostic("report.schema", escape(shorten(violation.message)), location)]

    document = cast(dict[str, Any], value)
    if problem := snapshot_error(document["corpus"]):
        return ReadStatus.INVALID, None, [Diagnostic("report.snapshot", problem, "/corpus/snapshot")]
    unsupported = [
        Diagnostic(
            "report.unsupported",
            f"the handshake has protocol version {version}, which this reader does not support",
            pointer(("implementations", number, *path)),
        )
        for number, path, version in _unsupported_protocols(document)
    ]
    if unsupported:
        return ReadStatus.UNSUPPORTED, None, unsupported

    if document["schema"] == PLAN_REPORT_SCHEMA:
        broken = _invalid_plan(document["plan"]["document"])
        if broken is not None:
            return ReadStatus.INVALID, None, [broken]
    diagnostics = _Rules(document).run()
    if diagnostics:
        return ReadStatus.INVALID, None, diagnostics
    if problem := selected_files_error(document):
        return ReadStatus.INVALID, None, [Diagnostic("report.snapshot", problem, "/corpus/files")]
    return ReadStatus.VALID, document, []


def _invalid_plan(plan: dict[str, Any]) -> Diagnostic | None:
    """Return the first rule of its own contract that the recorded plan breaks."""
    from .plan import plan_text, read_plan  # It imports this module.

    found = read_plan(plan_text(plan).encode("utf-8")).diagnostic
    if found is None:
        return None
    place = found.location if found.location is not None and found.location.startswith("/") else ""
    return Diagnostic("report.plan", f"{found.code}: {found.message}", f"/plan/document{place}")


def _all_sessions(implementation: dict[str, Any]) -> Iterator[tuple[Path, dict[str, Any]]]:
    """Yield the location and the record of each element of a list of sessions."""
    for index, session in enumerate(implementation.get("sessions", ())):
        yield ("sessions", index), session
    for number, group in enumerate(implementation.get("plan_groups", ())):
        for index, session in enumerate(group["sessions"]):
            yield ("plan_groups", number, "sessions", index), session


def json_diagnostic(error: StrictJsonError, document: str = "a report") -> Diagnostic:
    """Return the diagnostic of a document that is not strict JSON. `document` names its kind."""
    message = error.message
    location = None
    if error.position is not None:
        line, column = error.position
        location = f"line {line} column {column}"
        message = message.removesuffix(f" at {location}")
    elif error.member is not None:
        message = f"duplicate member name {_brief(error.member)}"
    elif error.code == "json.encoding":
        message += f"; {document} is UTF-8, so a shell may have converted the file when it redirected the output"
    return Diagnostic(error.code, escape(shorten(message)), location)


def _unsupported_protocols(document: dict[str, Any]) -> Iterator[tuple[int, Path, int]]:
    """Yield the implementation, the location in it, and the version of each handshake that cannot be read."""
    for number, implementation in enumerate(document["implementations"]):
        selected: Path = ("protocol", "selected")
        if "session" in implementation:
            selected = ("session", *selected)
        handshakes: list[tuple[Path, dict[str, Any] | None]] = [(selected, implementation["handshake"])]
        for place, session in _all_sessions(implementation):
            handshakes.append(((*place, "changed_handshake"), session["changed_handshake"]))
        for path, record in handshakes:
            version = (record or {}).get("version")
            # Any other value is no protocol version, so the record is invalid.
            if type(version) is int and version >= 1 and version not in PROTOCOL_VERSIONS:
                yield number, path, version


# CI conditions ---------------------------------------------------------------


def reason_paths(document: dict[str, Any]) -> dict[CiReason, list[Path]]:
    """Return each CI condition that the records meet, with the paths of those records.

    The conditions are in the order of `CiReason`, and the paths in the
    order of the document. `document` must be valid against its schema.
    """
    found: dict[CiReason, list[Path]] = {reason: [] for reason in CiReason}
    if not document["corpus"]["usable"]:
        found[CiReason.CORPUS_UNUSABLE].append(("corpus", "usable"))
    for index in range(len(document["corpus"]["defects"])):
        found[CiReason.CORPUS_DEFECT].append(("corpus", "defects", index))
    if not document["implementations"]:
        found[CiReason.NO_JUDGED_CHECKS].append(("implementations",))
    declared = recorded_declarations(document)
    for number, implementation in enumerate(document["implementations"]):
        base: Path = ("implementations", number)
        found[CiReason.SESSION_FAILED] += [(*base, *path) for path in _failed_sessions(implementation)]
        if not any(_judged(check) for check in implementation["checks"]):
            found[CiReason.NO_JUDGED_CHECKS].append((*base, "checks"))
        for index, (item, declaration) in enumerate(zip(implementation.get("declarations", ()), declared)):
            if not declaration["required"]:
                continue
            if item["outcome"] == DeclarationOutcome.STALE:
                found[CiReason.STALE_DECLARATION].append((*base, "declarations", index, "outcome"))
            elif item["outcome"] == DeclarationOutcome.MISSING_EVIDENCE:
                found[CiReason.MISSING_EVIDENCE].append((*base, "declarations", index, "outcome"))
        for index, check in enumerate(implementation["checks"]):
            path: Path = (*base, "checks", index)
            if check["verdict"] == Verdict.ERROR:
                found[CiReason.EXECUTION_ERROR].append((*path, "verdict"))
            if check["support_conflict"]:
                found[CiReason.SUPPORT_CONFLICT].append((*path, "support_conflict"))
            if check["disposition"] == "unresolved":
                found[CiReason.UNRESOLVED_MISMATCH].append((*path, "disposition"))
    return {reason: paths for reason, paths in found.items() if paths}


def _failed_sessions(implementation: dict[str, Any]) -> Iterator[Path]:
    """Yield the location of each record that shows a failure of a session or of the whole execution."""
    if "session" in implementation:
        if implementation["session"]["status"] != SessionStatus.COMPLETED:
            yield "session", "status"
        return
    if "plan_groups" in implementation:
        if implementation["stop"]["reason"] != PlanStop.FINISHED:
            yield "stop", "reason"
        for number, group in enumerate(implementation["plan_groups"]):
            if group["stop"] is not None and group["stop"]["reason"] != StopReason.FINISHED:
                yield "plan_groups", number, "stop", "reason"
            yield from _failed_of(("plan_groups", number), group["sessions"])
        return
    if implementation["isolation"]["stop"]["reason"] != StopReason.FINISHED:
        yield "isolation", "stop", "reason"
    yield from _failed_of((), implementation["sessions"])


def _failed_of(base: Path, sessions: list[dict[str, Any]]) -> Iterator[Path]:
    for index, session in enumerate(sessions):
        if session["status"] != SessionStatus.COMPLETED:
            yield *base, "sessions", index, "status"
        if session["cleanup"] == Cleanup.UNCONFIRMED:
            yield *base, "sessions", index, "cleanup"


def _judged(check: dict[str, Any]) -> bool:
    return Verdict(check["verdict"]).judged


# Consistency rules -----------------------------------------------------------

_ANSWERED = frozenset({ExecutionStatus.COMPLETED, ExecutionStatus.UNSUPPORTED, ExecutionStatus.BAD_REQUEST})
"""The execution statuses that a response can give, and the statuses of a response."""

_REGULAR = _ANSWERED | {ExecutionStatus.NOT_APPLICABLE}
"""The execution statuses of a session in which every planned request was answered."""

_REQUEST_FAILED = frozenset({ExecutionStatus.PROTOCOL_ERROR, ExecutionStatus.CRASHED, ExecutionStatus.TIMEOUT})
"""The execution statuses that terminate a session."""

_TERMINATING = _REQUEST_FAILED | {ExecutionStatus.RESOURCE_LIMIT}
"""The execution statuses that terminate a session of version 4."""

_SIGXCPU_EXIT = -24
"""The exit status of an adapter that `SIGXCPU` ended, as Linux numbers this signal."""

_NO_HANDSHAKE = (SessionStatus.START_FAILED, SessionStatus.HANDSHAKE_FAILED, SessionStatus.HARNESS_ERROR)

_PROBE_FAILED = "probe-failed"
"""The interruption of a group that a defect in Probe ended."""

_CASE_MEMBERS = ("digest", "state", "standard")
"""The members of a check that come from its case. Only versions 3 and 4 have `standard`."""

_SHARED_MEMBERS = (*_CASE_MEMBERS, "request", "requires", "expect")
"""The members of a check that come from the Corpus, so that every session has the same."""


def _same(first: JsonValue, second: JsonValue) -> bool:
    return canonicalize(first) == canonicalize(second)


def _expected(expect: dict[str, JsonValue]) -> list[dict[str, JsonValue]] | None:
    """Return the expected results, or `None` when `expect` has none that can be compared."""
    if "result" in expect:
        items: JsonValue = [expect["result"]]
    else:
        items = expect.get("one_of")
    if not isinstance(items, list) or not items:
        return None
    for item in items:
        if not isinstance(item, dict) or (item.get("outcome") == "reject" and not isinstance(item.get("reason"), str)):
            return None
    return expected_results(expect)


def _observation(check: dict[str, Any]) -> dict[str, JsonValue] | None:
    """Return the recorded observation, or `None` when there is none that can be compared."""
    observation = (check["response"] or {}).get("observation")
    if isinstance(observation, dict) and observation.get("outcome") in ("accept", "reject"):
        return observation
    return None


def _group_path(base: Path, number: int, positions: list[int], path: Path) -> Path:
    """Return the location in the report of a location in the view of one group."""
    if path[0] == "checks":
        return (*base, "checks", positions[cast(int, path[1])], *path[2:])
    if path[0] == "controls":
        return (*base, "plan_groups", number, "limits", *path[1:])
    return (*base, "plan_groups", number, *(path[1:] if path[0] == "isolation" else path))


def _change(change: Change) -> dict[str, JsonValue]:
    item: dict[str, Any] = {"pointer": change.pointer}
    if change.expected is not MISSING:
        item["expected"] = change.expected
    if change.observed is not MISSING:
        item["observed"] = change.observed
    return item


class _Rules:
    """Applies the consistency rules to a document that is valid against its schema.

    Each method applies the rules of one or more sections of the
    specification, whose numbers the comments give.
    """

    def __init__(self, document: dict[str, Any]) -> None:
        self.document = document
        self.sessions = document["schema"] == SESSIONS_REPORT_SCHEMA
        self.plan = document["schema"] == PLAN_REPORT_SCHEMA
        self.groups = self.sessions or self.plan or document["schema"] == GROUPED_REPORT_SCHEMA
        self.unknown: set[str] = set()
        """The IDs of the checks for which Probe does not know whether it sent them."""
        self.found: list[tuple[str, Path, str]] = []

    def run(self) -> list[Diagnostic]:
        if self.plan:
            self._planned()
        self._selection()
        for number, implementation in enumerate(self.document["implementations"]):
            self._implementation(("implementations", number), implementation)
        self._selected_checks()
        if self.groups:
            located = {path for _, path, _ in self.found}
            for path, message in group_errors(self.document):  # 7 to 10
                if path not in located:  # Rules 1 to 6 already report a wrong total.
                    self._add("report.count", path, message)
        self._declarations()
        self._ci()
        self.found.sort(key=lambda item: (self._position(item[1]), _CONSISTENCY_CODES.index(item[0])))
        return [Diagnostic(code, message, pointer(path)) for code, path, message in self.found]

    def _add(self, code: str, path: Path, message: str) -> None:
        self.found.append((code, path, message))

    def _position(self, path: Path) -> tuple[int, ...]:
        """Return the position of a value in the file, as its index at each level."""
        value: Any = self.document
        position = []
        for part in path:
            position.append(part if isinstance(part, int) else list(value).index(part))
            value = value[part]
        return tuple(position)

    # Plan

    def _planned(self) -> None:
        """Compare the records that repeat the plan with it."""
        code, plan = "report.plan", self.document["plan"]["document"]
        corpus, selection = self.document["corpus"], self.document["selection"]
        if corpus["collection"] != plan["corpus"]["collection"]:  # 2
            self._add(code, ("corpus", "collection"), "differs from the collection of the plan")
        if (corpus["snapshot"] or {}).get("sha256") != plan["corpus"]["sha256"]:
            self._add(code, ("corpus", "snapshot"), "its digest differs from the one of the plan")
        if corpus["defects"]:
            self._add(code, ("corpus", "defects"), "recorded a defect, but a plan needs a snapshot without one")
        filters = plan["selection"]  # 3
        repeated = ["include_deprecated"]
        if not any(filters[name] for name in ("formats", "rules", "tags", "required_capabilities")):
            repeated += ["cases", "requests"]
        for name in repeated:
            if selection[name] != filters[name]:
                self._add(code, ("selection", name), "differs from the selection of the plan")
        excluded = [{"case_id": item["case_id"], "reason": item["reason"]} for item in selection["excluded"]]
        if excluded != plan["excluded"]:
            self._add(code, ("selection", "excluded"), "differs from the excluded cases of the plan")
        for number, implementation in enumerate(self.document["implementations"]):  # 4
            names = ("check_id", "digest", "state")
            checks = [{name: check[name] for name in names} for check in implementation["checks"]]
            if checks != plan["checks"]:
                self._add(code, ("implementations", number, "checks"), "these are not exactly the checks of the plan")

    # Selection

    def _selection(self) -> None:
        code = "report.selection"
        corpus, selection = self.document["corpus"], self.document["selection"]
        members: dict[str, str] = {}
        for implementation in self.document["implementations"]:
            for check in implementation["checks"]:
                members.setdefault(check["case_id"], check["check_id"])
        named = set(selection["cases"])
        excluded: set[str] = set()
        for index, item in enumerate(selection["excluded"]):
            path: Path = ("selection", "excluded", index)
            case_id = item["case_id"]
            if case_id in excluded:  # 1
                self._add(code, (*path, "case_id"), f"{_brief(case_id)} is already excluded")
            elif case_id in members:  # 1
                message = f"{_brief(case_id)} is excluded, but the check {_brief(members[case_id])} belongs to it"
                self._add(code, (*path, "case_id"), message)
            excluded.add(case_id)
            if named and case_id not in named:  # 2
                self._add(code, (*path, "case_id"), f"{_brief(case_id)} is not one of the named cases")
            if item["reason"] == "deprecated" and selection["include_deprecated"]:  # 3
                self._add(code, (*path, "reason"), "recorded deprecated, but the selection includes deprecated cases")
        if not corpus["usable"]:  # 4
            if not corpus["defects"]:
                self._add(code, ("corpus", "defects"), "recorded no defect, but the collection is not usable")
            if selection["checks"]:
                message = f"recorded {selection['checks']}, but the collection is not usable, which requires 0"
                self._add(code, ("selection", "checks"), message)
            if selection["excluded"]:
                message = "recorded excluded cases, but the collection is not usable, which permits none"
                self._add(code, ("selection", "excluded"), message)
            if self.document["implementations"]:
                message = "recorded sessions, but the collection is not usable, which permits none"
                self._add(code, ("implementations",), message)

    def _same_checks(self, base: Path, checks: list[dict[str, Any]]) -> None:
        # Selection 5
        first = self.document["implementations"][0]["checks"]
        if [check["check_id"] for check in checks] != [check["check_id"] for check in first]:
            self._add("report.selection", (*base, "checks"), "the check IDs differ from those of the first session")
            return
        for index, (check, other) in enumerate(zip(checks, first)):
            for member in _SHARED_MEMBERS:
                if member in check and not _same(check[member], other[member]):
                    message = f"differs from the first session for the check {_brief(check['check_id'])}"
                    self._add("report.selection", (*base, "checks", index, member), message)

    # One session

    def _implementation(self, base: Path, implementation: dict[str, Any]) -> None:
        checks = implementation["checks"]
        self._identities(base, checks)
        if base[1] != 0:
            self._same_checks(base, checks)
        if self.plan:
            self._plan_groups(base, implementation)
        elif self.sessions:
            self._execution_sessions(base, implementation)
        else:
            self._session(base, implementation)
        handshake = self._handshake(base, implementation)
        for index, check in enumerate(checks):
            path = (*base, "checks", index)
            self._execution(path, check)
            self._response(path, check, handshake)
            self._evaluation(path, check)
        self._counts(base, implementation)

    def _identities(self, base: Path, checks: list[dict[str, Any]]) -> None:
        code = "report.identity"
        selection = self.document["selection"]
        cases: dict[str, dict[str, Any]] = {}
        requests: dict[tuple[int | None, int | None, str], str] = {}
        previous: str | None = None
        for index, check in enumerate(checks):
            path = (*base, "checks", index)
            check_id, case_id = check["check_id"], check["case_id"]
            name = _brief(check_id)
            descriptor = [check["standard"]["ref"], check["standard"]["rules"],
                          *(check["request"][part] for part in ("operation", "strictness", "view"))]
            if selection["requests"] and descriptor not in selection["requests"]:
                self._add("report.selection", (*path, "request"), f"{name} is outside the selected requests")
            composed = f"{case_id}/{check['key']}"
            if check_id != composed:  # 1
                message = (
                    f"recorded {name}, "
                    f"but the case and the key give {_brief(composed)}"
                )
                self._add(code, (*path, "check_id"), message)
            if previous is not None and check_id <= previous:  # 2
                self._add(code, (*path, "check_id"), f"{name} does not follow {_brief(previous)} in ascending order")
            previous = check_id
            first = cases.setdefault(case_id, check)
            for member in _CASE_MEMBERS:  # 3
                if member in check and check[member] != first[member]:
                    message = (
                        f"recorded {_brief_value(check[member])} for the check {name}, but the check "
                        f"{_brief(first['check_id'])} of the same case has {_brief_value(first[member])}"
                    )
                    self._add(code, (*path, member), message)
            request_id = check["request_id"]
            if request_id is not None:  # 4
                # Version 5 names no session, because all checks have the same.
                request = check.get("plan_group"), check.get("session"), request_id
                if request in requests:
                    message = (
                        f"{_brief(request_id)} of the check {name} "
                        f"is also the request of {_brief(requests[request])}"
                    )
                    self._add(code, (*path, "request_id"), message)
                requests.setdefault(request, check_id)
            if selection["cases"] and case_id not in selection["cases"]:  # Selection 2
                message = f"{_brief(case_id)} of the check {name} is not one of the named cases"
                self._add("report.selection", (*path, "case_id"), message)
            if check["state"] == "deprecated" and not selection["include_deprecated"]:  # Selection 3
                message = (
                    f"recorded deprecated for the check {name}, "
                    f"but the selection does not include deprecated cases"
                )
                self._add("report.selection", (*path, "state"), message)

    def _session(self, base: Path, implementation: dict[str, Any]) -> None:
        code = "report.session"
        session, record = implementation["session"], implementation["handshake"]
        status = session["status"]
        path = (*base, "session")
        self._copied(base, implementation, (*path, "protocol"), session["protocol"])  # 1
        if record is None and status not in _NO_HANDSHAKE:  # 2
            self._add(code, (*path, "status"), f"recorded {status}, which requires a handshake")
        elif record is not None and status == SessionStatus.START_FAILED:
            self._add(code, (*path, "status"), f"recorded {status}, but there is a handshake")
        self._process(path, session, session["controls"]["stderr_limit"])  # 3 and 4
        self._session_checks(base, status, record is not None, implementation["checks"])

    def _copied(self, base: Path, implementation: dict[str, Any], path: Path, protocol: dict[str, Any]) -> None:
        """Compare the members that are copies of the handshake with it."""
        code, record = "report.session", implementation["handshake"]
        for member, copied, value in (
            ((*base, "adapter"), "adapter", implementation["adapter"]),
            ((*base, "implementation"), "implementation", implementation["implementation"]),
            ((*path, "selected"), "version", protocol["selected"]),
        ):
            if record is None:
                if value is not None:
                    self._add(code, member, "recorded a value, but there is no handshake, which requires null")
            elif value is None:
                self._add(code, member, "recorded null, but there is a handshake")
            elif not _same(value, record.get(copied)):
                self._add(code, member, f"differs from the member {copied} of the handshake")

    def _process(self, path: Path, session: dict[str, Any], limit: int) -> None:
        """Compare the exit and the standard error of one session with its status and the bound."""
        code = "report.session"
        status, exit_status, terminated = session["status"], session["exit_status"], session["terminated"]
        if status == SessionStatus.START_FAILED:
            if exit_status is not None:
                message = f"recorded {exit_status}, but the adapter did not start, which requires null"
                self._add(code, (*path, "exit_status"), message)
            if terminated:
                self._add(code, (*path, "terminated"), "recorded true, but the adapter did not start")
        else:
            if status == SessionStatus.COMPLETED and exit_status != 0:
                message = f"recorded {_word(exit_status)}, but a completed session requires 0"
                self._add(code, (*path, "exit_status"), message)
            if terminated != (exit_status is None):
                message = f"recorded {_word(terminated)}, but the exit status is {_word(exit_status)}"
                self._add(code, (*path, "terminated"), message)
        stderr = session["stderr"]
        if stderr["truncated"] != (stderr["size"] > limit):
            message = f"recorded {_word(stderr['truncated'])}, but the size is {stderr['size']} and the limit {limit}"
            self._add(code, (*path, "stderr", "truncated"), message)

    def _session_checks(self, base: Path, session: str, handshake: bool, checks: list[dict[str, Any]]) -> None:
        # Session 5
        not_run = ExecutionStatus.NOT_RUN
        failures: frozenset[str] = frozenset()
        before: frozenset[str] = _REGULAR
        after: frozenset[str] = _REGULAR
        if session in (SessionStatus.START_FAILED, SessionStatus.HANDSHAKE_FAILED):
            before = frozenset({not_run})
        elif session == SessionStatus.TERMINATED:
            failures = _REQUEST_FAILED
            after = frozenset({ExecutionStatus.UNSUPPORTED, ExecutionStatus.NOT_APPLICABLE, not_run})
        elif session == SessionStatus.HARNESS_ERROR:
            if handshake:
                failures = frozenset({ExecutionStatus.HARNESS_ERROR})
                before = after = _REGULAR | {not_run}
            else:
                before = frozenset({not_run})

        failed = next((index for index, check in enumerate(checks) if check["execution"]["status"] in failures), None)
        if failed is None and session == SessionStatus.TERMINATED:
            message = "recorded terminated, but no check has the status protocol-error, crashed, or timeout"
            self._add("report.session", (*base, "session", "status"), message)
            before |= {not_run}  # Without the failed request, nothing shows which check it precedes.
        for index, check in enumerate(checks):
            if index == failed:
                continue
            path, name = (*base, "checks", index), _brief(check["check_id"])
            status = check["execution"]["status"]
            follows = failed is not None and index > failed
            if status not in (after if follows else before):
                where = f" {'after' if follows else 'before'} the failed request" if failed is not None else ""
                message = (
                    f"recorded {status} for the check {name}, "
                    f"which a session with the status {session} does not permit{where}"
                )
                self._add("report.session", (*path, "execution", "status"), message)
            elif follows and check["request_id"] is not None:
                message = f"recorded a request for the check {name}, but the session had failed before it"
                self._add("report.session", (*path, "request_id"), message)

    def _handshake(self, base: Path, implementation: dict[str, Any]) -> Handshake | None:
        # Record 1
        offered = implementation.get("session", implementation)["protocol"]["offered"]
        for place, session in _all_sessions(implementation):
            if session["changed_handshake"] is not None:
                location = (*base, *place, "changed_handshake")
                self._valid_handshake(location, session["changed_handshake"], offered)
        record = implementation["handshake"]
        return None if record is None else self._valid_handshake((*base, "handshake"), record, offered)

    def _valid_handshake(self, path: Path, record: dict[str, Any], offered: list[int]) -> Handshake | None:
        try:
            return parse_handshake(record, offered)
        except ProtocolViolation as error:
            self._add("report.record", path, f"not a valid handshake: {_message(error)}")
            return None

    # The sessions of version 4

    def _execution_sessions(self, base: Path, implementation: dict[str, Any]) -> None:
        self._copied(base, implementation, (*base, "protocol"), implementation["protocol"])  # Session 1
        if implementation["handshake"] is not None and not implementation["sessions"]:
            self._add("report.session", (*base, "handshake"), "recorded a handshake, but there is no session")
        self._session_rules(base, implementation)

    def _session_rules(
        self, base: Path, implementation: dict[str, Any], later: bool = False, interruption: str | None = None
    ) -> None:
        """Apply the rules for the sessions of an execution, or of one group of a plan in the same form.

        A `later` group does not have the reference handshake, and an
        `interruption` can end a group between two sessions.
        """
        sessions = implementation["sessions"]
        members = self._members(base, implementation, interruption)
        enforced = self._limits(base, implementation)
        for index, (session, checks) in enumerate(zip(sessions, members)):
            path = (*base, "sessions", index)
            self._process(path, session, implementation["controls"]["stderr_limit"])  # Session 3 and 4
            self._relation(path, index, implementation, later)
            self._requests(path, base, implementation, index, checks)
            self._limit_events(path, base, session, checks, enforced)
        self._transitions(base, implementation, members, interruption)

    # The groups of version 7

    def _plan_groups(self, base: Path, implementation: dict[str, Any]) -> None:
        self._copied(base, implementation, (*base, "protocol"), implementation["protocol"])
        planned, groups = self.document["plan"]["document"]["groups"], implementation["plan_groups"]
        if len(groups) != len(planned):  # Plan 5
            message = f"recorded {len(groups)}, but the plan has {_count(len(planned), 'group', 'groups')}"
            self._add("report.plan", (*base, "plan_groups"), message)
            return
        place = {check_id: number for number, group in enumerate(planned) for check_id in group}
        members: list[list[int]] = [[] for _ in groups]
        for position, check in enumerate(implementation["checks"]):
            number = place.get(check["check_id"])
            if number is None:
                continue  # A check that is not planned is already reported.
            members[number].append(position)
            if check["plan_group"] != number:  # Plan 5
                message = (
                    f"recorded {check['plan_group']} for the check {_brief(check['check_id'])}, "
                    f"but the plan has it in group {number}"
                )
                self._add("report.plan", (*base, "checks", position, "plan_group"), message)

        for number, (group, positions) in enumerate(zip(groups, members)):
            checks = [implementation["checks"][position] for position in positions]
            if group["stop"] is None:
                self._not_started(base, positions, checks)
                continue
            # The same form as an execution of version 6, so that the same rules apply.
            view = {
                "isolation": {
                    **implementation["isolation"],
                    "restarts_used": group["restarts_used"],
                    "stop": group["stop"],
                },
                "controls": {**implementation["controls"], **group["limits"]},
                "handshake": implementation["handshake"],
                "sessions": group["sessions"],
                "checks": checks,
            }
            outer, self.found = self.found, []
            self._session_rules((), view, number > 0, group["interruption"])
            inner, self.found = self.found, outer
            for found, path, message in inner:
                self._add(found, _group_path(base, number, positions, path), message)
        self._plan_stop(base, implementation, groups)

    def _not_started(self, base: Path, positions: list[int], checks: list[dict[str, Any]]) -> None:
        # Group 2
        for position, check in zip(positions, checks):
            status, path = check["execution"]["status"], (*base, "checks", position)
            name = _brief(check["check_id"])
            if status != ExecutionStatus.NOT_RUN:
                message = f"recorded {status} for the check {name}, but its group was not started"
                self._add("report.session", (*path, "execution", "status"), message)
            for member in ("support", "session"):
                if check[member] is not None:
                    message = f"recorded a value for the check {name}, but its group was not started"
                    self._add("report.session", (*path, member), message)

    def _plan_stop(self, base: Path, implementation: dict[str, Any], groups: list[dict[str, Any]]) -> None:
        # Group 3 to 5
        code, path = "report.session", (*base, "stop", "reason")
        stop = implementation["stop"]["reason"]
        started = [group for group in groups if group["stop"] is not None]
        for number, group in enumerate(groups):
            if group["stop"] is None and any(item["stop"] is not None for item in groups[number:]):
                message = "recorded null, but a later group was started, and the groups start in order"
                self._add(code, (*base, "plan_groups", number, "stop"), message)
            elif group["stop"] is not None and number > 0 and implementation["handshake"] is None:
                message = "recorded a stop, but without a reference handshake only the first group starts"
                self._add(code, (*base, "plan_groups", number, "stop"), message)
        cancelled = any(group["interruption"] == "cancelled" for group in started)
        failed = any(
            group["interruption"] != "cancelled"
            and (
                group["stop"]["reason"] not in (StopReason.FINISHED, StopReason.BUDGET_EXHAUSTED)
                or any(session["cleanup"] == Cleanup.UNCONFIRMED for session in group["sessions"])
            )
            for group in started
        )
        waiting = len(started) < len(groups)
        why = ""
        if stop == PlanStop.FINISHED:
            if waiting:
                why = "a group was not started"
            elif cancelled or failed:
                why = "a group was cancelled, or has a failure that concerns the others"
        elif stop == PlanStop.CANCELLED and not (cancelled or waiting):
            why = "every group was started, and none was cancelled"
        elif stop == PlanStop.GROUP_FAILED and not (failed or waiting):
            why = "every group was started, and none has a failure that concerns the others"
        if why:
            self._add(code, path, f"recorded {stop}, but {why}")

    def _members(
        self, base: Path, implementation: dict[str, Any], interruption: str | None
    ) -> list[list[tuple[int, dict[str, Any]]]]:
        """Return the checks that each session sent, with their positions, by the recorded indexes."""
        code = "report.session"
        sessions, checks = implementation["sessions"], implementation["checks"]
        members: list[list[tuple[int, dict[str, Any]]]] = [[] for _ in sessions]
        latest = 0
        for position, check in enumerate(checks):  # Execution 1 and 2
            path, name = (*base, "checks", position, "session"), _brief(check["check_id"])
            number, request_id = check["session"], check["request_id"]
            if (number is None) != (request_id is None):
                message = f"recorded {_word(number)}, but the request of the check {name} is {_brief_value(request_id)}"
                self._add(code, path, message)
            elif number is not None and number >= len(sessions):
                message = f"recorded {number} for the check {name}, but there are {len(sessions)} sessions"
                self._add(code, path, message)
            elif number is not None and number < latest:
                message = f"recorded {number} for the check {name}, but session {latest} sent an earlier check"
                self._add(code, path, message)
            if number is not None and number < len(sessions):
                members[number].append((position, check))
                latest = max(latest, number)

        setup = not sessions or sessions[0]["handshake"] is None
        setup = setup or sessions[0]["status"] == SessionStatus.HANDSHAKE_FAILED
        finished = implementation["isolation"]["stop"]["reason"] == StopReason.FINISHED
        last = max((position for found in members for position, _ in found), default=-1)
        for position, check in enumerate(checks):  # Execution 3
            status, name = check["execution"]["status"], _brief(check["check_id"])
            why = ""
            if (
                interruption == _PROBE_FAILED
                and status == ExecutionStatus.HARNESS_ERROR
                and check["request_id"] is None
            ):
                self.unknown.add(check["check_id"])
            elif status == ExecutionStatus.NOT_RUN:
                if interruption == _PROBE_FAILED:
                    why = "Probe failed, so that it does not know whether it sent the check"
                elif finished:
                    why = "the execution finished, so that every applicable check was sent"
                elif position < last:
                    why = "a later check was sent"
            elif setup:
                why = "no session could use its handshake, which requires not-run"
            if why:
                path = (*base, "checks", position, "execution", "status")
                self._add(code, path, f"recorded {status} for the check {name}, but {why}")
        return members

    def _relation(self, path: Path, index: int, implementation: dict[str, Any], later: bool) -> None:
        # Execution 5
        code = "report.session"
        session, record = implementation["sessions"][index], implementation["handshake"]
        relation, status, changed = session["handshake"], session["status"], session["changed_handshake"]
        reference = HandshakeRelation.REFERENCE
        why = ""
        if index == 0 and not later:
            required = None if record is None else reference
            if relation != required:
                why = f"the first session requires {_word(required)}"
        elif relation == reference:
            why = f"only the first session{' of the first group' if later else ''} can give the reference"
        elif relation == HandshakeRelation.CHANGED and index + 1 < len(implementation["sessions"]):
            why = "another session followed"
        if why:
            pass
        elif relation is None and status not in _NO_HANDSHAKE:
            why = f"the status {status} requires a handshake"
        elif relation is not None and status == SessionStatus.START_FAILED:
            why = "the adapter did not start"
        elif relation == HandshakeRelation.EQUAL and status == SessionStatus.HANDSHAKE_FAILED:
            why = "the first session could use an equal handshake"
        elif relation == HandshakeRelation.CHANGED and status not in _NO_HANDSHAKE:
            why = f"the status {status} requires an equal handshake"
        if why:
            self._add(code, (*path, "handshake"), f"recorded {_word(relation)}, but {why}")
        if (changed is not None) != (relation == HandshakeRelation.CHANGED):
            message = f"recorded {'null' if changed is None else 'a record'}, but the handshake is {_word(relation)}"
            self._add(code, (*path, "changed_handshake"), message)
        elif changed is not None and record is not None and _same(changed, record):
            self._add(code, (*path, "changed_handshake"), "equals the reference handshake")

    def _requests(
        self,
        path: Path,
        base: Path,
        implementation: dict[str, Any],
        index: int,
        checks: list[tuple[int, dict[str, Any]]],
    ) -> None:
        code = "report.session"
        session = implementation["sessions"][index]
        status = session["status"]
        if session["requests"] != len(checks):  # Execution 2
            found_checks = _count(len(checks), "check names", "checks name")
            message = f"recorded {session['requests']}, but {found_checks} the session"
            self._add(code, (*path, "requests"), message)
        elif len(checks) > 1 and implementation["isolation"]["mode"] == IsolationMode.CHECK:
            message = f"recorded {len(checks)}, but the mode check permits at most 1"
            self._add(code, (*path, "requests"), message)
        if (session["cleanup"] is None) != (status == SessionStatus.START_FAILED):
            message = f"recorded {_word(session['cleanup'])}, but the status is {status}"
            self._add(code, (*path, "cleanup"), message)

        # Execution 4. Only the last check of a session can have failed it.
        failures: frozenset[str] = frozenset()
        if status == SessionStatus.TERMINATED:
            failures = _TERMINATING
        elif status == SessionStatus.HARNESS_ERROR:
            failures = frozenset({ExecutionStatus.HARNESS_ERROR})
        permitted: frozenset[str] = _ANSWERED
        if status in (SessionStatus.START_FAILED, SessionStatus.HANDSHAKE_FAILED):
            permitted = frozenset()
        for number, (position, check) in enumerate(checks, start=1):
            found = check["execution"]["status"]
            if found in permitted or (number == len(checks) and found in failures):
                continue
            message = (
                f"recorded {found} for the check {_brief(check['check_id'])}, "
                f"which session {index} with the status {status} does not permit there"
            )
            self._add(code, (*base, "checks", position, "execution", "status"), message)
        failed = any(check["execution"]["status"] in failures for _, check in checks)
        if status == SessionStatus.TERMINATED and not failed:
            message = "recorded terminated, but no check of the session has a status that terminates it"
            self._add(code, (*path, "status"), message)

    def _limits(self, base: Path, implementation: dict[str, Any]) -> dict[str, str]:
        """Return the mechanism of each enforced limit."""
        # Execution 7
        code, enforced = "report.session", {}
        stop = implementation["isolation"]["stop"]["reason"]
        for limit, member, unit in (
            (ResourceLimit.CPU_TIME, "cpu_time", "ms"),
            (ResourceLimit.MEMORY, "memory", "bytes"),
        ):
            control = implementation["controls"][member]
            if control is None:
                continue
            path = (*base, "controls", member)
            if control["state"] == LimitState.ENFORCED:
                enforced[limit.value] = control["mechanism"]
                requested, effective = control[f"requested_{unit}"], control[f"effective_{unit}"]
                if effective != requested:
                    message = f"recorded {effective}, but the requested value is {requested}"
                    self._add(code, (*path, f"effective_{unit}"), message)
            elif control["required"] and stop != StopReason.CONTROL_UNAVAILABLE:
                message = f"recorded unavailable for a required limit, but the stop reason is {stop}"
                self._add(code, (*path, "state"), message)
        return enforced

    def _limit_events(
        self,
        path: Path,
        base: Path,
        session: dict[str, Any],
        checks: list[tuple[int, dict[str, Any]]],
        enforced: dict[str, str],
    ) -> None:
        # Execution 8
        code, events = "report.session", session["limit_events"]
        listed = ", ".join(events) or "none"
        why = ""
        if any(event not in enforced for event in events):
            why = "a limit that is not enforced has no event"
        elif events and session["status"] == SessionStatus.START_FAILED:
            why = "the adapter did not start"
        elif ResourceLimit.MEMORY in events and enforced[ResourceLimit.MEMORY] == "rlimit-as":
            why = "the mechanism rlimit-as gives no event"
        elif enforced.get(ResourceLimit.CPU_TIME) == "rlimit-cpu" and (
            (ResourceLimit.CPU_TIME in events) != (session["exit_status"] == _SIGXCPU_EXIT)
        ):
            why = f"the mechanism rlimit-cpu gives the event cpu-time exactly with the exit status {_SIGXCPU_EXIT}"
        if why:
            self._add(code, (*path, "limit_events"), f"recorded {listed}, but {why}")
        for position, check in checks:
            status = check["execution"]["status"]
            if status == (ExecutionStatus.CRASHED if events else ExecutionStatus.RESOURCE_LIMIT):
                message = (
                    f"recorded {status} for the check {_brief(check['check_id'])}, "
                    f"but the limit events of its session are: {listed}"
                )
                self._add(code, (*base, "checks", position, "execution", "status"), message)

    def _transitions(
        self,
        base: Path,
        implementation: dict[str, Any],
        members: list[list[tuple[int, dict[str, Any]]]],
        interruption: str | None,
    ) -> None:
        # Execution 6
        code = "report.session"
        sessions, isolation = implementation["sessions"], implementation["isolation"]
        policy = Isolation(IsolationMode(isolation["mode"]), isolation["restart_budget"])
        stop, stop_path = isolation["stop"]["reason"], (*base, "isolation", "stop", "reason")
        requested = [item for name in ("cpu_time", "memory") if (item := implementation["controls"][name]) is not None]

        used = sum(session["start"] == SessionStart.RESTART for session in sessions)
        if isolation["restarts_used"] != used:
            restarted = _count(used, "session is a restart", "sessions are restarts")
            message = f"recorded {isolation['restarts_used']}, but {restarted}"
            self._add(code, (*base, "isolation", "restarts_used"), message)
        elif used > policy.restart_budget:
            message = f"recorded {used}, but the budget is {policy.restart_budget}"
            self._add(code, (*base, "isolation", "restarts_used"), message)
        if interruption is not None and stop != StopReason.HARNESS_ERROR:  # Group 1
            self._add(code, stop_path, f"recorded {stop}, but the interruption {interruption} requires harness-error")
            return
        if not sessions:
            if interruption is not None:
                return
            if stop != StopReason.CONTROL_UNAVAILABLE:
                message = f"recorded {stop}, but there is no session, which requires control-unavailable"
                self._add(code, stop_path, message)
            elif not any(item["required"] and item["state"] == LimitState.UNAVAILABLE for item in requested):
                self._add(code, stop_path, f"recorded {stop} without a session, but no required limit is unavailable")
            return

        not_run = sum(
            check["execution"]["status"] == ExecutionStatus.NOT_RUN or check["check_id"] in self.unknown
            for check in implementation["checks"]
        )
        unsent = not_run + sum(len(checks) for checks in members)
        states = [item["state"] for item in requested]
        restarts = 0
        step: StopReason | SessionStart = SessionStart.INITIAL
        for index, (session, checks) in enumerate(zip(sessions, members)):
            path = (*base, "sessions", index)
            status, start = SessionStatus(session["status"]), session["start"]
            if start != step:
                why = f"what precedes it requires {step}"
                if isinstance(step, StopReason):
                    why = f"the previous session requires the stop {step}"
                self._add(code, (*path, "start"), f"recorded {start}, but {why}")
            restarts += start == SessionStart.RESTART
            unsent -= len(checks)
            if status in (SessionStatus.COMPLETED, SessionStatus.EXIT_FAILED):
                left = unsent if policy.mode is IsolationMode.NONE or not checks else 0
                if left or (index > 0 and not checks):
                    message = f"recorded {status}, but the session did not send every check that it was planned to send"
                    self._add(code, (*path, "status"), message)
            relation, cleanup = session["handshake"], session["cleanup"]
            step = next_step(
                policy,
                first=index == 0,
                status=status,
                handshake=None if relation is None else HandshakeRelation(relation),
                cleanup=None if cleanup is None else Cleanup(cleanup),
                unsent=unsent,
                restarts=restarts,
                # Only the stop reason tells that a limit could not be applied. In the
                # first session, no limit was then ever in effect.
                control_unavailable=(
                    stop == StopReason.CONTROL_UNAVAILABLE
                    and status is SessionStatus.START_FAILED
                    and index + 1 == len(sessions)
                    and (LimitState.ENFORCED if index else LimitState.UNAVAILABLE) in states
                ),
            )
        # An interruption can come after any session, before the next one starts.
        interrupted = interruption == _PROBE_FAILED or (interruption is not None and isinstance(step, SessionStart))
        if step != stop and not interrupted:
            why = f"the last session requires {step}"
            if isinstance(step, SessionStart):
                why = f"the last session requires another one with the start {step}"
            self._add(code, stop_path, f"recorded {stop}, but {why}")

    # One check

    def _execution(self, path: Path, check: dict[str, Any]) -> None:
        code = "report.execution"
        name = _brief(check["check_id"])
        status, support = check["execution"]["status"], check["support"]
        request_id, response = check["request_id"], check["response"]
        applicability = None if support is None else support["applicability"]

        # 1
        sent, permitted = True, ("applicable",)
        if status == ExecutionStatus.NOT_RUN:
            sent, permitted = False, (None, "applicable")
        elif status == ExecutionStatus.NOT_APPLICABLE:
            sent, permitted = False, ("not-applicable",)
        elif status == ExecutionStatus.UNSUPPORTED:
            permitted = ("applicable", "unsupported")
            # Without either decision, only the request shows who refused the check.
            sent = applicability == "applicable" or (applicability != "unsupported" and request_id is not None)
        elif check["check_id"] in self.unknown:
            sent, permitted = False, (None,)
        if applicability not in permitted:
            location = (*path, "support") if support is None else (*path, "support", "applicability")
            required = " or ".join(_word(item) for item in permitted)
            message = (
                f"recorded {_word(applicability)}, "
                f"but the status {status} of the check {name} requires {required}"
            )
            self._add(code, location, message)
        if sent and request_id is None:
            message = (
                f"recorded null, "
                f"but the status {status} of the check {name} requires a request"
            )
            self._add(code, (*path, "request_id"), message)
        elif not sent and request_id is not None:
            self._add(code, (*path, "request_id"), f"recorded a request, but the check {name} was {status} without one")
        answered = sent and status in _ANSWERED
        if answered and response is None:
            message = (
                f"recorded null, "
                f"but the status {status} of the check {name} requires a response"
            )
            self._add(code, (*path, "response"), message)
        elif not answered and response is not None:
            message = (
                f"recorded a response, "
                f"but the status {status} of the check {name} permits none"
            )
            self._add(code, (*path, "response"), message)
        elif response is not None and "status" in response and response["status"] != status:
            message = f"differs from the status {status} of the check {name}"
            self._add(code, (*path, "response", "status"), message)

        response = response or {}
        if "id" in response and response["id"] != request_id:  # 2
            recorded = _brief(response["id"]) if isinstance(response["id"], str) else "a value that is no string"
            required = "null" if request_id is None else _brief(request_id)
            message = f"recorded {recorded}, but the request of the check {name} is {required}"
            self._add(code, (*path, "response", "id"), message)
        unsupported = response.get("status") == "unsupported"
        limit = response.get("cause") == "limit"
        for member, required_flag in (  # 3 and 4
            ("undeclared_limit", unsupported and limit and response.get("limit") is None),
            ("support_conflict", unsupported and not limit),
        ):
            if check[member] != required_flag:
                message = (
                    f"recorded {_word(check[member])}, "
                    f"but the response of the check {name} requires {_word(required_flag)}"
                )
                self._add(code, (*path, member), message)

    def _response(self, path: Path, check: dict[str, Any], handshake: Handshake | None) -> None:
        # Record 2. Without a valid handshake, no version and no limits are known.
        response = check["response"]
        if response is None or handshake is None:
            return
        try:
            # Its own ID, because another rule compares the ID with the request.
            parse_response(response, response.get("id"), handshake)
        except ProtocolViolation as error:
            message = f"not a valid response for the check {_brief(check['check_id'])}: {_message(error)}"
            self._add("report.record", (*path, "response"), message)

    def _evaluation(self, path: Path, check: dict[str, Any]) -> None:
        # The schema gives the verdict of every other execution status.
        if check["execution"]["status"] != ExecutionStatus.COMPLETED:
            return
        code = "report.evaluation"
        name, verdict = _brief(check["check_id"]), check["verdict"]
        if not _judged(check):
            message = f"recorded {verdict}, but the check {name} is completed, which requires pass or fail"
            self._add(code, (*path, "verdict"), message)
        observation = _observation(check)
        if observation is None:
            return  # The rules for executions and protocol records report it.
        results = _expected(check["expect"])
        if results is None:
            message = f"recorded {verdict}, but the check {name} has no expected result to compare with"
            self._add(code, (*path, "verdict"), message)
            return
        evaluation = judge(check["expect"], observation)
        if _judged(check) and verdict != evaluation.verdict:  # 1
            message = (
                f"recorded {verdict}, "
                f"but the expectation and the observation of the check {name} give {evaluation.verdict}"
            )
            self._add(code, (*path, "verdict"), message)
        if check["reason_match"] != evaluation.reason_match:  # 2
            message = (
                f"recorded {_word(check['reason_match'])}, but the expectation and the observation of the check "
                f"{name} give {_word(evaluation.reason_match)}"
            )
            self._add(code, (*path, "reason_match"), message)
        if verdict == Verdict.FAIL:  # 3
            self._differences(path, check, results, observation)

    def _differences(
        self,
        path: Path,
        check: dict[str, Any],
        results: list[dict[str, JsonValue]],
        observation: dict[str, JsonValue],
    ) -> None:
        code, name = "report.evaluation", _brief(check["check_id"])
        recorded = check["differences"]
        if len(recorded) != len(results):
            message = (
                f"recorded {len(recorded)}, "
                f"but the check {name} has {_count(len(results), 'expected result', 'expected results')}"
            )
            self._add(code, (*path, "differences"), message)
        for index, item in enumerate(recorded):
            base = (*path, "differences", index)
            expected, changes = item["expected"], item["changes"]
            if expected != index:
                message = (
                    f"recorded {expected} for the check {name}, "
                    f"but the position is {index}"
                )
                self._add(code, (*base, "expected"), message)
            if expected >= len(results):
                continue
            complete = {
                change.pointer: canonicalize(_change(change))
                for change in difference(expected, results[expected], observation, limit=sys.maxsize).changes
            }
            seen: set[str] = set()
            for number, change in enumerate(changes):
                location = (*base, "changes", number)
                where = f"{_brief(change['pointer'])} of the check {name}"
                if change["pointer"] in seen:
                    self._add(code, location, f"the change at {where} is recorded twice")
                elif complete.get(change["pointer"]) != canonicalize(change):
                    message = (
                        f"the change at {where} "
                        f"contradicts the expected result or the observation"
                    )
                    self._add(code, location, message)
                seen.add(change["pointer"])
            required = min(len(complete), DIFFERENCE_LIMIT)
            if len(changes) != required:
                message = (
                    f"recorded {_count(len(changes), 'change', 'changes')} for the check {name}, "
                    f"but {required} are required"
                )
                self._add(code, (*base, "changes"), message)
            if item["truncated"] != (len(complete) > DIFFERENCE_LIMIT):
                message = (
                    f"recorded {_word(item['truncated'])}, "
                    f"but the check {name} has {_count(len(complete), 'change', 'changes')}"
                )
                self._add(code, (*base, "truncated"), message)

    # Derived records

    def _counts(self, base: Path, implementation: dict[str, Any]) -> None:
        checks, counts = implementation["checks"], implementation["counts"]
        verdicts = [check["verdict"] for check in checks]
        dispositions = [check["disposition"] for check in checks]
        required = {
            "selected": (len(checks), "is selected for the session", "are selected for the session"),  # 1
            "attempted": (  # 2
                sum(check["request_id"] is not None for check in checks),
                "has a request",
                "have a request",
            ),
            **(  # 11
                {
                    "not_run": (
                        sum(check["execution"]["status"] == ExecutionStatus.NOT_RUN for check in checks),
                        "has the status not-run",
                        "have the status not-run",
                    )
                }
                if self.sessions or self.plan
                else {}
            ),
            "judged": (  # 3
                sum(_judged(check) for check in checks),
                "has the verdict pass or fail",
                "have the verdict pass or fail",
            ),
        }
        for verdict in Verdict:  # 4
            words = f"the verdict {verdict}"
            required[verdict.replace("-", "_")] = (verdicts.count(verdict), f"has {words}", f"have {words}")
        for flag in ("undeclared_limit", "support_conflict"):  # 5
            required[flag] = (sum(check[flag] for check in checks), f"has {flag} true", f"have {flag} true")
        for disposition in ("known", "unresolved"):
            words = f"the disposition {disposition}"
            required[disposition] = (dispositions.count(disposition), f"has {words}", f"have {words}")
        for member, (number, one, many) in required.items():
            if counts[member] != number:
                message = f"recorded {counts[member]}, but {_count(number, f'check {one}', f'checks {many}')}"
                self._add("report.count", (*base, "counts", member), message)

    def _selected_checks(self) -> None:
        # Count 1, once for the report
        recorded = self.document["selection"]["checks"]
        for number, implementation in enumerate(self.document["implementations"]):
            found = len(implementation["checks"])
            if recorded != found:
                kind = "execution" if self.sessions or self.plan else "session"
                message = f"recorded {recorded}, but {kind} {number} has {_count(found, 'check', 'checks')}"
                self._add("report.count", ("selection", "checks"), message)
                return

    def _declarations(self) -> None:
        code = "report.declaration"
        reported: set[Path] = set()
        for path, message in reference_errors(self.document):  # 1
            if path not in reported:
                reported.add(path)
                self._add(code, path, self._named(path, escape(message)))
        declarations = recorded_declarations(self.document)
        keys: dict[tuple[str, str], int] = {}
        for index, declared in enumerate(declarations):  # 2
            key = (canonicalize(declared["implementation"]), declared["check_id"])
            if key in keys:
                message = (
                    f"declaration {keys[key]} has the same implementation "
                    f"and check {_brief(declared['check_id'])}"
                )
                self._add(code, ("known_defects", "declarations", index), message)
            keys.setdefault(key, index)
        for number, implementation in enumerate(self.document["implementations"]):  # 3
            checks = {check["check_id"]: check for check in implementation["checks"]}
            for index, (item, declared) in enumerate(zip(implementation["declarations"], declarations)):
                path = ("implementations", number, "declarations", index)
                self._outcome(path, item, declared, implementation, checks)

    def _named(self, path: Path, message: str) -> str:
        """Add the check ID to a message about a member of a check."""
        if len(path) > 3 and path[2] == "checks":
            check = self.document["implementations"][path[1]]["checks"][path[3]]
            return f"{message}, for the check {_brief(check['check_id'])}"
        return message

    def _outcome(
        self,
        path: Path,
        item: dict[str, Any],
        declared: dict[str, Any],
        implementation: dict[str, Any],
        checks: dict[str, dict[str, Any]],
    ) -> None:
        check = checks.get(declared["check_id"])
        outcome, cause = DeclarationOutcome.STALE, None
        if check is None or not _same(implementation["implementation"], declared["implementation"]):
            outcome = DeclarationOutcome.OUT_OF_SCOPE
        elif declared["digest"] != check["digest"]:
            cause = StaleCause.DIGEST_CHANGED
        elif declared["snapshot_sha256"] != (self.document["corpus"]["snapshot"] or {}).get("sha256") or declared["descriptor"] != [
            check["standard"]["ref"], check["standard"]["rules"],
            *(check["request"][key] for key in ("operation", "strictness", "view")),
        ]:
            cause = StaleCause.BINDING_CHANGED
        elif not _judged(check):
            outcome = DeclarationOutcome.MISSING_EVIDENCE
        elif check["verdict"] == Verdict.PASS:
            cause = StaleCause.PASSED
        else:
            observation = _observation(check)
            if observation is None:
                return  # The rules for executions and protocol records report it.
            if _same(observation, declared["observation"]):
                outcome = DeclarationOutcome.MATCHED
            else:
                cause = StaleCause.OBSERVATION_CHANGED
        subject = f"the declared check {_brief(declared['check_id'])}"
        if item["outcome"] != outcome:
            message = f"recorded {item['outcome']}, but the records of {subject} give {outcome}"
            self._add("report.declaration", (*path, "outcome"), message)
        elif item["cause"] != cause:
            message = f"recorded {_word(item['cause'])}, but the records of {subject} give {_word(cause)}"
            self._add("report.declaration", (*path, "cause"), message)

    def _ci(self) -> None:
        ci = self.document["ci"]
        reasons = list(reason_paths(self.document))
        listed = ", ".join(reasons) or "none"
        if ci["reasons"] != reasons:  # 1
            recorded = ", ".join(ci["reasons"]) or "none"
            self._add("report.ci", ("ci", "reasons"), f"recorded {recorded}, but the records give {listed}")
        result = ci_result(reasons)
        if ci["result"] != result:  # 2
            why = "the records give no reason, which requires"
            if reasons:
                why = f"the reason {listed} requires" if len(reasons) == 1 else f"the reasons {listed} require"
            self._add("report.ci", ("ci", "result"), f"recorded {ci['result']}, but {why} {result}")


def _message(error: ProtocolViolation) -> str:
    return json_text(shorten(error.message))

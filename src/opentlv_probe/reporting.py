# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The versioned JSON report of a test execution and its CI result.

`build_report` evaluates every check of every adapter session and returns
the report document, which is valid against the published report schema
`urn:opentlv:probe:schema:report:1`, together with the CI result. The
report keeps five results apart: the execution status, the conformance
verdict, the reason match, the finding disposition, and, for the whole
report, the CI result. `docs/report.md` specifies the report.

The CI result is decided in this order:

1. `failure`, exit code 1, when the execution failed or the evidence is
   insufficient: the collection is unusable or has a Corpus defect, a
   session did not complete, a check ended in an execution error, an
   adapter contradicted its own support declaration, or an implementation
   has no judged check.
2. Otherwise `mismatch`, exit code 3, when a finding is unresolved.
3. Otherwise `success`, exit code 0.

An execution failure therefore takes precedence over a mismatch. Exit code
2, command-line misuse, never produces a report.
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from referencing import Registry

from .adapter import Identity
from .evaluation import MISSING, Difference, Evaluation, Verdict, evaluate, expectation
from .execution import CheckExecution, SessionResult, SessionStatus
from .model import Collection, Defect
from .paths import OutsideSnapshot, snapshot_path
from .schemas import shorten
from .selection import Selection, SelectionPolicy
from .snapshot import LOG_PATHS, REGISTRY_PATH, Snapshot
from .strictjson import JsonValue

REPORT_SCHEMA = "urn:opentlv:probe:schema:report:1"
"""The schema identity of the reports that Probe writes."""

_SCHEMA_FILE = files("opentlv_probe") / "report" / "schemas" / "report-1.schema.json"


class CiResult(StrEnum):
    """The result of a test execution for CI, with its exit code."""

    SUCCESS = "success"
    FAILURE = "failure"
    MISMATCH = "mismatch"

    @property
    def exit_code(self) -> int:
        """The exit code of the command-line interface for this result."""
        return _EXIT_CODES[self]


_EXIT_CODES = {CiResult.SUCCESS: 0, CiResult.FAILURE: 1, CiResult.MISMATCH: 3}


class CiReason(StrEnum):
    """A condition that decides the CI result."""

    CORPUS_UNUSABLE = "corpus-unusable"
    CORPUS_DEFECT = "corpus-defect"
    SESSION_FAILED = "session-failed"
    EXECUTION_ERROR = "execution-error"
    SUPPORT_CONFLICT = "support-conflict"
    NO_JUDGED_CHECKS = "no-judged-checks"
    UNRESOLVED_MISMATCH = "unresolved-mismatch"


_FAILURES = frozenset(CiReason) - {CiReason.UNRESOLVED_MISMATCH}


@dataclass(frozen=True, slots=True)
class Report:
    """A report document and the CI result that it records.

    `reasons` lists every condition found, in the order of `CiReason`,
    also those that the precedence of `result` hides.
    """

    document: dict[str, JsonValue]
    result: CiResult
    reasons: tuple[CiReason, ...]

    @property
    def exit_code(self) -> int:
        """The exit code of the command-line interface for this report."""
        return self.result.exit_code

    def to_json(self) -> str:
        """Return the document as indented JSON text that ends with a line feed."""
        return json.dumps(self.document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    schema = json.loads(_SCHEMA_FILE.read_text(encoding="utf-8"))
    return Draft202012Validator(schema, registry=Registry(), format_checker=Draft202012Validator.FORMAT_CHECKER)


def report_error(document: JsonValue) -> str | None:
    """Return the first violation of the report schema, or `None` for a valid report."""
    error = best_match(_validator().iter_errors(document))
    if error is None:
        return None
    pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
    return f"{pointer}: {shorten(error.message)}"


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "unknown"


def _milliseconds(seconds: float) -> int:
    return max(1, math.ceil(seconds * 1000))


def _identity(identity: Identity | None) -> JsonValue:
    if identity is None:
        return None
    document: dict[str, JsonValue] = {"name": identity.name, "version": identity.version}
    if identity.revision is not None:
        document["revision"] = identity.revision
    return document


def _defect(defect: Defect) -> dict[str, JsonValue]:
    document: dict[str, JsonValue] = {"path": defect.path, "code": defect.code, "message": defect.message}
    if defect.case_id is not None:
        document["case_id"] = defect.case_id
    return document


def _file(snapshot: Snapshot, relative: str) -> dict[str, JsonValue]:
    try:
        data = snapshot_path(snapshot.root, relative).read_bytes()
    except (OSError, OutsideSnapshot):
        return {"path": relative, "sha256": None}
    return {"path": relative, "sha256": hashlib.sha256(data).hexdigest()}


def _difference(difference: Difference) -> dict[str, JsonValue]:
    changes: list[JsonValue] = []
    for change in difference.changes:
        item: dict[str, JsonValue] = {"pointer": change.pointer}
        if change.expected is not MISSING:
            item["expected"] = change.expected  # type: ignore[assignment]
        if change.observed is not MISSING:
            item["observed"] = change.observed  # type: ignore[assignment]
        changes.append(item)
    return {"expected": difference.expected, "changes": changes, "truncated": difference.truncated}


@dataclass(frozen=True, slots=True)
class _Checked:
    execution: CheckExecution
    evaluation: Evaluation
    undeclared_limit: bool
    support_conflict: bool


def _check(checked: _Checked, snapshot: Snapshot) -> dict[str, JsonValue]:
    execution, evaluation = checked.execution, checked.evaluation
    check = execution.check
    decision = execution.decision
    response = execution.response
    return {
        "check_id": check.check_id,
        "case_id": check.case_id,
        "key": check.key,
        "digest": check.digest,
        "state": check.state.value,
        "request": {
            "operation": check.request.operation,
            "strictness": check.request.strictness,
            "view": check.request.view,
        },
        "requires": sorted(check.requires),
        "expect": expectation(snapshot.cases[check.case_id], check.key),
        "support": None
        if decision is None
        else {"applicability": decision.applicability.value, "detail": decision.detail},
        "request_id": execution.request_id,
        "execution": {"status": execution.status.value, "detail": execution.detail},
        "response": None if response is None else response.record,
        "undeclared_limit": checked.undeclared_limit,
        "support_conflict": checked.support_conflict,
        "verdict": evaluation.verdict.value,
        "reason_match": None if evaluation.reason_match is None else evaluation.reason_match.value,
        "differences": [_difference(difference) for difference in evaluation.differences],
        "disposition": None if evaluation.disposition is None else evaluation.disposition.value,
    }


def _implementation(
    session: SessionResult, snapshot: Snapshot, selected: int
) -> tuple[dict[str, JsonValue], list[_Checked]]:
    checked = []
    for execution in session.executions:
        response = execution.response
        undeclared = response is not None and response.undeclared_limit
        conflict = response is not None and response.conflict
        checked.append(
            _Checked(execution, evaluate(snapshot.cases[execution.check.case_id], execution), undeclared, conflict)
        )
    verdicts = [item.evaluation.verdict for item in checked]
    handshake = session.handshake
    command = session.command
    controls = session.controls
    document: dict[str, JsonValue] = {
        "adapter": _identity(handshake.adapter if handshake else None),
        "implementation": _identity(handshake.implementation if handshake else None),
        "command": {
            "program": command.program,
            "arguments": list(command.arguments),
            "environment": "inherited" if command.environment is None else "replaced",
            "working_directory": command.working_directory,
        },
        "session": {
            "status": session.status.value,
            "detail": session.detail,
            "protocol": {
                "offered": list(session.offered_versions),
                "selected": handshake.version if handshake else None,
            },
            "containment": session.containment,
            "controls": {
                "handshake_timeout_ms": _milliseconds(controls.handshake_timeout),
                "response_timeout_ms": _milliseconds(controls.response_timeout),
                "exit_timeout_ms": _milliseconds(controls.exit_timeout),
                "record_limit": controls.record_limit,
                "stderr_limit": controls.stderr_limit,
            },
            "exit_status": session.exit_status,
            "terminated": session.terminated,
            "stderr": {
                "text": session.stderr.text,
                "size": session.stderr.size,
                "truncated": session.stderr.truncated,
            },
        },
        "handshake": handshake.record if handshake else None,
        "counts": {
            "selected": selected,
            "attempted": sum(1 for item in checked if item.execution.request_id is not None),
            "judged": sum(1 for verdict in verdicts if verdict.judged),
            "pass": verdicts.count(Verdict.PASS),
            "fail": verdicts.count(Verdict.FAIL),
            "unsupported": verdicts.count(Verdict.UNSUPPORTED),
            "not_applicable": verdicts.count(Verdict.NOT_APPLICABLE),
            "error": verdicts.count(Verdict.ERROR),
            "undeclared_limit": sum(1 for item in checked if item.undeclared_limit),
            "support_conflict": sum(1 for item in checked if item.support_conflict),
        },
        "checks": [_check(item, snapshot) for item in checked],
    }
    return document, checked


def _reasons(snapshot: Snapshot, sessions: Sequence[SessionResult], checked: Sequence[list[_Checked]]) -> list[CiReason]:
    found: set[CiReason] = set()
    if not snapshot.usable:
        found.add(CiReason.CORPUS_UNUSABLE)
    if snapshot.defects:
        found.add(CiReason.CORPUS_DEFECT)
    if any(session.status is not SessionStatus.COMPLETED for session in sessions):
        found.add(CiReason.SESSION_FAILED)
    if not checked or any(not any(item.evaluation.verdict.judged for item in items) for items in checked):
        found.add(CiReason.NO_JUDGED_CHECKS)
    for items in checked:
        for item in items:
            if item.evaluation.verdict is Verdict.ERROR:
                found.add(CiReason.EXECUTION_ERROR)
            if item.support_conflict:
                found.add(CiReason.SUPPORT_CONFLICT)
            if item.evaluation.verdict is Verdict.FAIL:
                found.add(CiReason.UNRESOLVED_MISMATCH)
    return [reason for reason in CiReason if reason in found]


def build_report(
    snapshot: Snapshot,
    policy: SelectionPolicy,
    selection: Selection | None,
    sessions: Sequence[SessionResult] = (),
    *,
    corpus_path: str | None = None,
    command: Sequence[str] | None = None,
) -> Report:
    """Evaluate the sessions of a test execution and build its report.

    `selection` is the selection that `policy` yields, or `None` when the
    collection is unusable. Each session must have run the checks of the
    selection of `snapshot`. `corpus_path` is the snapshot path as given,
    and `command` the command line that ran Probe, if any; both are
    reproduction information.
    """
    if selection is None and snapshot.usable:
        raise ValueError("a usable collection needs its selection")
    selected = len(selection.checks) if selection is not None else 0
    for session in sessions:
        if tuple(execution.check for execution in session.executions) != (selection.checks if selection else ()):
            raise ValueError("a session did not run the checks of the selection")

    implementations: list[JsonValue] = []
    checked: list[list[_Checked]] = []
    for session in sessions:
        document, items = _implementation(session, snapshot, selected)
        implementations.append(document)
        checked.append(items)
    reasons = _reasons(snapshot, sessions, checked)
    if any(reason in _FAILURES for reason in reasons):
        result = CiResult.FAILURE
    elif CiReason.UNRESOLVED_MISMATCH in reasons:
        result = CiResult.MISMATCH
    else:
        result = CiResult.SUCCESS

    document: dict[str, JsonValue] = {
        "schema": REPORT_SCHEMA,
        "probe": {"name": "opentlv-probe", "version": _package_version("opentlv-probe")},
        "reproduction": {
            "command": None if command is None else list(command),
            "python": platform.python_version(),
            "platform": sys.platform,
            "dependencies": {"jsonschema": _package_version("jsonschema")},
        },
        "corpus": {
            "path": corpus_path if corpus_path is not None else str(snapshot.root),
            "root": str(snapshot.root),
            "collection": snapshot.collection.value,
            "conformance_evidence": snapshot.collection is Collection.CONFORMANCE,
            "usable": snapshot.usable,
            "files": [_file(snapshot, REGISTRY_PATH), _file(snapshot, LOG_PATHS[snapshot.collection])],
            "defects": [_defect(defect) for defect in snapshot.defects],
        },
        "selection": {
            "cases": sorted(policy.case_ids),
            "include_deprecated": policy.include_deprecated,
            "checks": selected,
            "excluded": []
            if selection is None
            else [
                {"case_id": excluded.case_id, "reason": excluded.reason.value, "detail": excluded.detail}
                for excluded in selection.excluded
            ],
        },
        "implementations": implementations,
        "ci": {"result": result.value, "exit_code": result.exit_code, "reasons": [reason.value for reason in reasons]},
    }
    return Report(document, result, tuple(reasons))

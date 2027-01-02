# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The versioned JSON report of a test execution and its CI result.

`build_report` assesses every adapter session with the CI policy of
`policy` and returns the report document, which is valid against one of
the published report schemas, together with the CI result. The report
keeps five results apart: the execution status, the conformance verdict,
the reason match, the finding disposition, and, for the whole report, the
CI result. `docs/report.md` specifies the report.

Version 5 records the Corpus snapshot, selected requests and group totals.
Version 6 also records isolated or restarted sessions. Version 7, which
`build_plan_report` builds, records the groups of an execution plan.
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
import sys
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files
from itertools import chain
from typing import Any, TypeAlias, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, best_match
from referencing import Registry

from .canonical import canonicalize
from .adapter import Identity
from .evaluation import MISSING, Difference, Disposition, Verdict, expectation
from .execution import SessionResult
from .isolation import ExecutionResult, SessionEvidence
from .known_defects import KnownDefect, KnownDefects
from .model import Collection, Defect
from .paths import OutsideSnapshot, snapshot_path
from .plan_execution import GroupExecution, PlanExecution
from .policy import Assessment, CheckResult, CiReason, CiResult, SessionAssessment, assess
from .resources import LimitControl, ResourceControls
from .schemas import shorten
from .selection import Selection, SelectionPolicy, planned_policy, recorded_policy, select
from .session import ExecutionControls, ExecutionStatus, StreamCapture
from .snapshot import LOG_PATHS, REGISTRY_PATH, Snapshot
from .strictjson import JsonValue

GROUPED_REPORT_SCHEMA = "urn:opentlv:probe:schema:report:5"
"""The schema identity of a report with the results of each format and request."""

SESSIONS_REPORT_SCHEMA = "urn:opentlv:probe:schema:report:6"
"""The schema identity of a report with the evidence of several sessions of one test execution."""

PLAN_REPORT_SCHEMA = "urn:opentlv:probe:schema:report:7"
"""The schema identity of a report with the evidence of each group of an execution plan."""

REPORT_SCHEMAS = (GROUPED_REPORT_SCHEMA, SESSIONS_REPORT_SCHEMA, PLAN_REPORT_SCHEMA)
"""The schema identities of the reports that Probe writes, in version order."""

_SCHEMAS = files("opentlv_probe") / "report" / "schemas"


@dataclass(frozen=True, slots=True)
class Report:
    """A report document and the CI result that it records.

    `reasons` lists every condition found, in the order of `CiReason`,
    also those that the precedence of `result` hides. `groups` has, for
    each session, the counts of each combination of format, rule set, and
    request, in the form of report version 3, or of version 4 for a
    `document` of that version.
    """

    document: dict[str, JsonValue]
    result: CiResult
    reasons: tuple[CiReason, ...]
    groups: tuple[list[dict[str, Any]], ...] = ()

    @property
    def exit_code(self) -> int:
        """The exit code of the command-line interface for this report."""
        return self.result.exit_code

    def to_json(self) -> str:
        """Return the document as indented JSON text that ends with a line feed."""
        return json.dumps(self.document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


@lru_cache(maxsize=None)
def _validator(identity: str) -> Draft202012Validator:
    version = identity.rsplit(":", 1)[1]
    schema = json.loads((_SCHEMAS / f"report-{version}.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema, registry=Registry(), format_checker=Draft202012Validator.FORMAT_CHECKER)


def schema_violation(identity: str, document: JsonValue) -> ValidationError | None:
    """Return the most relevant violation of the report schema `identity`, if any."""
    return best_match(_validator(identity).iter_errors(document))


def report_error(document: JsonValue) -> str | None:
    """Return the first violation of the report contract, or `None` for a valid report.

    The `schema` member of the document selects the schema; a document
    whose `schema` is not one of `REPORT_SCHEMAS` is invalid. A report of
    version 2 or later must also keep the references between its declarations,
    their outcomes, and its checks, and the groups of a release-scoped report
    must agree with its checks and add up to the counts of the session,
    which a schema cannot express; see `docs/report.md`. No check evaluates
    the evidence again.
    """
    identity = document.get("schema") if isinstance(document, dict) else None
    if not isinstance(identity, str) or identity not in REPORT_SCHEMAS:
        return f"/schema: unsupported report schema identity {identity!r}"
    error = schema_violation(identity, document)
    if error is not None:
        pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
        return f"{pointer}: {shorten(error.message)}"
    checked = cast(dict[str, Any], document)
    if problem := snapshot_error(checked["corpus"]):
        return problem
    for path, message in chain(reference_errors(checked), group_errors(checked)):
        return "".join(f"/{part}" for part in path) + f": {message}"
    return selected_files_error(checked)


def snapshot_error(corpus: dict[str, Any]) -> str | None:
    pin = corpus["snapshot"]
    if pin is None:
        return "usable snapshot requires a content pin" if corpus["usable"] else None
    files = {item["path"]: item["sha256"] for item in corpus["files"]}
    required = {REGISTRY_PATH, *LOG_PATHS.values(), *(f"schemas/{name}.schema.json" for name in ("registry", "lifecycle", "case"))}
    if not required.issubset(files) or len(files) != len(corpus["files"]) or None in files.values():
        return "incomplete or duplicated snapshot manifest"
    if hashlib.sha256(canonicalize(files).encode("utf-8")).hexdigest() != pin["sha256"]:
        return "snapshot content digest differs from its manifest"
    if pin["release"] and not pin["commit"]:
        return "a release pin requires its commit"
    return None


def selected_files_error(document: dict[str, Any]) -> str | None:
    """Every selected check needs a case file and its payload schema in the manifest."""
    corpus = document["corpus"]
    files = {item["path"] for item in corpus["files"]}
    for session in document["implementations"]:
        for check in session["checks"]:
            domain = check["standard"]["ref"].rsplit(":", 1)[-1]
            parent = "examples" if corpus["collection"] == "example" else domain
            for path in (f"schemas/{domain}.schema.json", f"{parent}/cases/{check['case_id']}.json"):
                if path not in files:
                    return f"snapshot manifest lacks {path} for {check['check_id']}"
    return None


def recorded_declarations(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the declarations of a report, empty when it has no known-defect document."""
    known_defects = document.get("known_defects")
    return [] if known_defects is None else known_defects["declarations"]


def reference_errors(document: dict[str, Any]) -> Iterator[tuple[tuple[str | int, ...], str]]:
    """Yield each broken declaration reference of a schema-valid report.

    Each item has the path of the record in the document and a message.
    Version 1 has no declarations and so no references.
    """
    declarations = recorded_declarations(document)
    for number, implementation in enumerate(document["implementations"]):
        base = ("implementations", number)
        outcomes = implementation["declarations"]
        if len(outcomes) != len(declarations):
            yield (*base, "declarations"), f"{len(outcomes)} outcomes for {len(declarations)} declarations"
        # The declaration in scope for each check ID, from the outcomes.
        in_scope: dict[str, int] = {}
        for index, (item, declared) in enumerate(zip(outcomes, declarations)):
            path = (*base, "declarations", index)
            if item["index"] != index:
                yield (*path, "index"), f"{item['index']} is not the position {index}"
            if item["outcome"] == "out-of-scope":
                continue
            if implementation["implementation"] != declared["implementation"]:
                yield path, f"declaration {index} is in scope, but it names another implementation"
            elif declared["check_id"] in in_scope:
                other = in_scope[declared["check_id"]]
                yield path, f"declarations {other} and {index} are both in scope for {declared['check_id']}"
            else:
                in_scope[declared["check_id"]] = index
        for position, check in enumerate(implementation["checks"]):
            path = (*base, "checks", position)
            recorded = check["declaration"]
            expected = in_scope.pop(check["check_id"], None)
            if recorded != expected:
                yield (*path, "declaration"), f"{recorded} is not the declaration in scope, {expected}"
            known = (
                recorded is not None
                and recorded < min(len(outcomes), len(declarations))
                and outcomes[recorded]["outcome"] == "matched"
                and declarations[recorded]["review"]["status"] == "reviewed"
            )
            # The schema permits `known` only for a failed check, so a check
            # that does not fail must not have a matched, reviewed declaration.
            if (check["disposition"] == "known") != known:
                yield (*path, "disposition"), f"{check['disposition']} contradicts declaration {recorded}"
        for check_id, index in in_scope.items():
            yield (*base, "declarations", index), f"declaration {index} is in scope, but {check_id} is not a check"


def check_counts(checks: Sequence[dict[str, Any]], sessions: bool = False) -> dict[str, int]:
    """Count recorded checks, with every count that a report version has.

    `sessions` adds the count that version 5 does not have.
    """
    verdicts = [Verdict(check["verdict"]) for check in checks]
    dispositions = [check["disposition"] for check in checks]
    return {
        "selected": len(checks),
        "attempted": sum(check["request_id"] is not None for check in checks),
        **(
            {"not_run": sum(check["execution"]["status"] == ExecutionStatus.NOT_RUN for check in checks)}
            if sessions
            else {}
        ),
        "judged": sum(verdict.judged for verdict in verdicts),
        "pass": verdicts.count(Verdict.PASS),
        "fail": verdicts.count(Verdict.FAIL),
        "unsupported": verdicts.count(Verdict.UNSUPPORTED),
        "not_applicable": verdicts.count(Verdict.NOT_APPLICABLE),
        "error": verdicts.count(Verdict.ERROR),
        "undeclared_limit": sum(check["undeclared_limit"] for check in checks),
        "support_conflict": sum(check["support_conflict"] for check in checks),
        "known": dispositions.count(Disposition.KNOWN),
        "unresolved": dispositions.count(Disposition.UNRESOLVED),
    }


Combination: TypeAlias = tuple[str, str, str, str, str]
"""The `ref`, `rules`, `operation`, `strictness`, and `view` of checks, which order the groups."""


def combination(item: dict[str, Any]) -> Combination:
    """Return the combination of a check from report version 5, a group, or an element of `not_judged`."""
    standard, request = item["standard"], item["request"]
    return standard["ref"], standard["rules"], request["operation"], request["strictness"], request["view"]


def _by_combination(
    checks: Sequence[tuple[Combination, dict[str, Any]]], sessions: bool
) -> dict[Combination, dict[str, int]]:
    members: dict[Combination, list[dict[str, Any]]] = {}
    for key, check in checks:
        members.setdefault(key, []).append(check)
    return {key: check_counts(members[key], sessions) for key in sorted(members)}


def group_errors(document: dict[str, Any]) -> Iterator[tuple[tuple[str | int, ...], str]]:
    """Yield each contradiction of the groups of a schema-valid release-scoped report.

    Each item has the path of the record in the document and a message.
    A total is compared only with groups that
    agree with their checks, so that one wrong group is reported once.
    """
    sessions = document["schema"] != GROUPED_REPORT_SCHEMA
    for number, implementation in enumerate(document["implementations"]):
        base = ("implementations", number)
        groups = implementation["groups"]
        required = _by_combination([(combination(check), check) for check in implementation["checks"]], sessions)
        found = [combination(group) for group in groups]
        agree = found == list(required)
        if not agree:
            yield (*base, "groups"), "the groups are not the combinations of the checks in ascending order"
        for index, (key, group) in enumerate(zip(found, groups)):
            for member, count in required.get(key, {}).items():
                if group["counts"][member] != count:
                    agree = False
                    message = f"recorded {group['counts'][member]}, but the checks of the group give {count}"
                    yield (*base, "groups", index, "counts", member), message
        for member, total in implementation["counts"].items() if agree else ():
            added = sum(group["counts"][member] for group in groups)
            if added != total:
                yield (*base, "counts", member), f"recorded {total}, but the groups add up to {added}"
        unjudged = [combination(group) for group in groups if not group["counts"]["judged"]]
        if [combination(item) for item in implementation["not_judged"]] != unjudged:
            message = "the elements are not the groups without a judged check, in the same order"
            yield (*base, "not_judged"), message


def package_version(name: str) -> str:
    """Return the version of an installed package, or `unknown`."""
    try:
        return version(name)
    except PackageNotFoundError:
        return "unknown"


def _milliseconds(seconds: float) -> int:
    return max(1, math.ceil(seconds * 1000))


def controls_record(controls: ExecutionControls) -> dict[str, JsonValue]:
    """Return the execution controls as the report records them."""
    return {
        "handshake_timeout_ms": _milliseconds(controls.handshake_timeout),
        "response_timeout_ms": _milliseconds(controls.response_timeout),
        "exit_timeout_ms": _milliseconds(controls.exit_timeout),
        "record_limit": controls.record_limit,
        "stderr_limit": controls.stderr_limit,
    }


def _limit_record(control: LimitControl | None, unit: str) -> JsonValue:
    if control is None:
        return None
    return {
        f"requested_{unit}": control.requested,
        f"effective_{unit}": control.effective,
        "required": control.required,
        "state": control.state.value,
        "scope": control.scope,
        "mechanism": control.mechanism,
        "detail": control.detail,
    }


def _resources_record(resources: ResourceControls) -> dict[str, JsonValue]:
    """Return the resource limits as report version 4 records them, next to the other controls."""
    return {"cpu_time": _limit_record(resources.cpu_time, "ms"), "memory": _limit_record(resources.memory, "bytes")}


def _stderr_record(stderr: StreamCapture) -> dict[str, JsonValue]:
    return {"text": stderr.text, "size": stderr.size, "truncated": stderr.truncated}


def identity_record(identity: Identity | None) -> JsonValue:
    """Return an identity as the report records it."""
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


def file_record(snapshot: Snapshot, relative: str) -> dict[str, JsonValue]:
    """Return the hash of a snapshot file as the report records it, `None` when it cannot be read."""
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


def _check(
    checked: CheckResult,
    snapshot: Snapshot,
    indexes: dict[tuple[Identity, str], int],
    session: dict[str, JsonValue],
) -> dict[str, JsonValue]:
    execution, evaluation = checked.execution, checked.evaluation
    check = execution.check
    decision = execution.decision
    response = execution.response
    document: dict[str, JsonValue] = {
        "check_id": check.check_id,
        "case_id": check.case_id,
        "key": check.key,
        "digest": check.digest,
        "state": check.state.value,
        "standard": {"ref": check.standard_ref, "rules": check.rules},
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
        **session,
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
    document["declaration"] = None if checked.declaration is None else indexes[checked.declaration.declaration.key]
    return document


def declaration_record(declaration: KnownDefect) -> dict[str, JsonValue]:
    """Return a known-defect declaration as the report records it."""
    review: dict[str, JsonValue] = {"status": declaration.review.status.value}
    if declaration.reviewed:
        review["reviewers"] = list(declaration.review.reviewers)
        review["date"] = declaration.review.date
    return {
        "finding": declaration.finding,
        "implementation": identity_record(declaration.implementation),
        "check_id": declaration.check_id,
        "digest": declaration.digest,
        "snapshot_sha256": declaration.snapshot_sha256,
        "descriptor": list(declaration.descriptor),
        "observation": declaration.observation,
        "review": review,
        "required": declaration.required,
    }


def _known_defects(known_defects: KnownDefects, path: str | None) -> dict[str, JsonValue]:
    return {
        "path": path,
        "schema": known_defects.schema,
        "sha256": known_defects.sha256,
        "declarations": [declaration_record(declaration) for declaration in known_defects.declarations],
    }


def _groups(assessed: SessionAssessment, checks: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the counts of each combination of format, rule set, and request of a session."""
    keys = []
    for item in assessed.checks:
        check = item.execution.check
        request = check.request
        keys.append((check.standard_ref, check.rules, request.operation, request.strictness, request.view))
    return [
        {
            "standard": {"ref": ref, "rules": rules},
            "request": {"operation": operation, "strictness": strictness, "view": view},
            "counts": counts,
        }
        for (ref, rules, operation, strictness, view), counts in _by_combination(
            list(zip(keys, checks, strict=True)), not isinstance(assessed.session, SessionResult)
        ).items()
    ]


def _protocol(session: SessionResult | ExecutionResult | PlanExecution) -> dict[str, JsonValue]:
    return {
        "offered": list(session.offered_versions),
        "selected": session.handshake.version if session.handshake else None,
    }


def _session(session: SessionResult) -> dict[str, JsonValue]:
    """Return the member of an implementation that versions 1 to 3 have for their only session."""
    return {
        "session": {
            "status": session.status.value,
            "detail": session.detail,
            "protocol": _protocol(session),
            "containment": session.containment,
            "controls": controls_record(session.controls),
            "exit_status": session.exit_status,
            "terminated": session.terminated,
            "stderr": _stderr_record(session.stderr),
        }
    }


def _sessions(execution: ExecutionResult) -> dict[str, JsonValue]:
    """Return the members of an implementation that apply to all sessions of a test execution."""
    return {
        "isolation": {
            "mode": execution.isolation.mode.value,
            "restart_budget": execution.isolation.restart_budget,
            "restarts_used": execution.restarts_used,
            "stop": {"reason": execution.stop.value, "detail": execution.detail},
        },
        "protocol": _protocol(execution),
        "containment": execution.containment,
        "controls": {**controls_record(execution.controls), **_resources_record(execution.resources)},
    }


def _plan_execution(execution: PlanExecution) -> dict[str, JsonValue]:
    """Return the members of an implementation that apply to all groups of a plan."""
    return {
        "isolation": {
            "mode": execution.isolation.mode.value,
            "restart_budget": execution.isolation.restart_budget,
        },
        "workers": execution.workers,
        "stop": {"reason": execution.stop.value, "detail": execution.detail},
        "protocol": _protocol(execution),
        "containment": execution.containment,
        "controls": {**controls_record(execution.controls), **_resources_record(execution.resources)},
    }


def _plan_group(group: GroupExecution) -> dict[str, JsonValue]:
    """Return the record of one group of a plan, without its checks."""
    result = group.result
    if result is None:
        return {"stop": None, "interruption": None, "restarts_used": 0, "limits": None, "sessions": []}
    return {
        "stop": {"reason": result.stop.value, "detail": result.detail},
        "interruption": "probe-failed" if result.failed else "cancelled" if result.cancelled else None,
        "restarts_used": result.restarts_used,
        "limits": _resources_record(result.resources),
        "sessions": [_evidence(item) for item in result.sessions],
    }


def _plan_members(execution: PlanExecution) -> list[dict[str, JsonValue]]:
    """Return the group and the session of each check, in the order of `PlanExecution.executions`."""
    found: dict[str, dict[str, JsonValue]] = {}
    for number, group in enumerate(execution.groups):
        indexes: Iterable[int | None] = (None for _ in group.executions)
        if group.result is not None:
            indexes = group.result.session_indexes
        for item, index in zip(group.executions, indexes, strict=True):
            found[item.check.check_id] = {"plan_group": number, "session": index}
    return [found[item.check.check_id] for item in execution.executions]


def _evidence(session: SessionEvidence) -> dict[str, JsonValue]:
    """Return the record of one session of a test execution."""
    return {
        "status": session.status.value,
        "detail": session.detail,
        "start": session.start.value,
        "handshake": None if session.handshake is None else session.handshake.value,
        "changed_handshake": None if session.changed_handshake is None else session.changed_handshake.record,
        "requests": session.requests,
        "exit_status": session.exit_status,
        "terminated": session.terminated,
        "stderr": _stderr_record(session.stderr),
        "cleanup": None if session.cleanup is None else session.cleanup.value,
        "limit_events": [limit.value for limit in session.limit_events],
    }


def _implementation(
    assessed: SessionAssessment,
    snapshot: Snapshot,
    indexes: dict[tuple[Identity, str], int],
) -> tuple[dict[str, JsonValue], list[dict[str, Any]]]:
    """Return the record of a session, or of all sessions of a test execution, and its groups."""
    session = assessed.session
    # Versions 6 and 7 have lists of sessions, and record which of them sent each check.
    members: list[dict[str, JsonValue]] = [{} for _ in assessed.checks]
    sessions: dict[str, JsonValue] = {}
    if isinstance(session, ExecutionResult):
        members = [{"session": index} for index in session.session_indexes]
        sessions["sessions"] = [_evidence(item) for item in session.sessions]
    elif isinstance(session, PlanExecution):
        members = _plan_members(session)
        sessions["plan_groups"] = [_plan_group(group) for group in session.groups]
    checks = [
        _check(item, snapshot, indexes, member)
        for item, member in zip(assessed.checks, members, strict=True)
    ]
    counts: dict[str, Any] = check_counts(checks, bool(sessions))
    groups = _groups(assessed, checks)
    handshake = session.handshake
    command = session.command
    if isinstance(session, PlanExecution):
        common = _plan_execution(session)
    else:
        common = _sessions(session) if isinstance(session, ExecutionResult) else _session(session)
    document: dict[str, JsonValue] = {
        "adapter": identity_record(handshake.adapter if handshake else None),
        "implementation": identity_record(handshake.implementation if handshake else None),
        "command": {
            "program": command.program,
            "arguments": list(command.arguments),
            "environment": "inherited" if command.environment is None else "replaced",
            "working_directory": command.working_directory,
        },
        **common,
        "handshake": handshake.record if handshake else None,
        **sessions,
        "counts": counts,
    }
    document["groups"] = cast(JsonValue, groups)
    document["not_judged"] = [
        {"standard": group["standard"], "request": group["request"]}
        for group in groups
        if not group["counts"]["judged"]
    ]
    document["declarations"] = [
        {
            "index": indexes[match.declaration.key],
            "outcome": match.outcome.value,
            "cause": None if match.cause is None else match.cause.value,
        }
        for match in assessed.declarations
    ]
    document["checks"] = cast(JsonValue, checks)
    return document, groups


def build_report(
    snapshot: Snapshot,
    policy: SelectionPolicy,
    selection: Selection | None,
    sessions: Sequence[SessionResult | ExecutionResult] = (),
    *,
    corpus_path: str | None = None,
    command: Sequence[str] | None = None,
    known_defects: KnownDefects | None = None,
    known_defects_path: str | None = None,
    report_version: int | None = None,
) -> Report:
    """Evaluate the sessions of a test execution and build its report.

    `selection` is the selection that `policy` yields, or `None` when the
    collection is unusable. Metadata filters are recorded as the cases and
    requests that they selected. Each session must have run the checks of the
    selection of `snapshot`. `corpus_path` is the snapshot path as given,
    and `command` the command line that ran Probe, if any; both are
    reproduction information.

    Version 5 records one process per implementation. Version 6 records
    the isolation and continuation evidence from execute_sessions.
    """
    if report_version not in (None, 5, 6):
        raise ValueError(f"report version {report_version} cannot be requested")
    if any(isinstance(session, ExecutionResult) != (report_version == 6) for session in sessions):
        raise ValueError("report version 6 requires execute_sessions; version 5 requires execute")
    schema = SESSIONS_REPORT_SCHEMA if report_version == 6 else GROUPED_REPORT_SCHEMA
    declarations = known_defects.declarations if known_defects is not None else ()
    assessment = assess(snapshot, selection, sessions, declarations)
    return _report(
        schema, {}, snapshot, policy, selection, assessment, corpus_path, command, known_defects, known_defects_path
    )


def build_plan_report(
    snapshot: Snapshot,
    execution: PlanExecution,
    *,
    corpus_path: str | None = None,
    plan_path: str | None = None,
    command: Sequence[str] | None = None,
    known_defects: KnownDefects | None = None,
    known_defects_path: str | None = None,
) -> Report:
    """Evaluate the execution of a plan over all of its groups, and build its report of version 7.

    `snapshot` is the one with which `execute_plan` verified the plan; any
    other raises `ValueError`. The paths and `command` are reproduction
    information, as in `build_report`.
    """
    plan = execution.plan
    if snapshot.inputs is None or snapshot.inputs.content != plan["corpus"]["sha256"]:
        raise ValueError("the plan was not executed with this snapshot")
    policy = planned_policy(plan["selection"])
    selection = select(snapshot, policy)
    declarations = known_defects.declarations if known_defects is not None else ()
    assessment = assess(snapshot, selection, (execution,), declarations)
    members: dict[str, JsonValue] = {"plan": {"path": plan_path, "sha256": execution.plan_sha256, "document": plan}}
    return _report(
        PLAN_REPORT_SCHEMA,
        members,
        snapshot,
        policy,
        selection,
        assessment,
        corpus_path,
        command,
        known_defects,
        known_defects_path,
    )


def _report(
    schema: str,
    members: dict[str, JsonValue],
    snapshot: Snapshot,
    policy: SelectionPolicy,
    selection: Selection | None,
    assessment: Assessment,
    corpus_path: str | None,
    command: Sequence[str] | None,
    known_defects: KnownDefects | None,
    known_defects_path: str | None,
) -> Report:
    """Build the document of an assessed execution. `members` are those that only `schema` has."""
    declarations = known_defects.declarations if known_defects is not None else ()
    indexes = {declaration.key: index for index, declaration in enumerate(declarations)}
    selected = len(selection.checks) if selection is not None else 0
    recorded = recorded_policy(policy, selection)
    sessions_ = [_implementation(item, snapshot, indexes) for item in assessment.sessions]
    implementations: list[JsonValue] = [record for record, _ in sessions_]
    result, reasons = assessment.result, assessment.reasons

    document: dict[str, JsonValue] = {
        "schema": schema,
        "probe": {"name": "opentlv-probe", "version": package_version("opentlv-probe")},
        "reproduction": {
            "command": None if command is None else list(command),
            "python": platform.python_version(),
            "platform": sys.platform,
            "dependencies": {"jsonschema": package_version("jsonschema")},
        },
        "corpus": {
            "path": corpus_path if corpus_path is not None else str(snapshot.root),
            "root": str(snapshot.root),
            "collection": snapshot.collection.value,
            "conformance_evidence": snapshot.collection is Collection.CONFORMANCE,
            "usable": snapshot.usable,
            "snapshot": snapshot.inputs.source if snapshot.inputs else None,
            "files": [
                {"path": path, "sha256": digest} for path, digest in snapshot.inputs.hashes.items()
            ] if snapshot.inputs else [file_record(snapshot, REGISTRY_PATH), file_record(snapshot, LOG_PATHS[snapshot.collection])],
            "defects": [_defect(defect) for defect in snapshot.defects],
        },
        **members,
        "selection": {
            "cases": sorted(recorded.case_ids),
            "include_deprecated": recorded.include_deprecated,
            "requests": [list(key) for key in sorted(recorded.requests)],
            "checks": selected,
            "excluded": []
            if selection is None
            else [
                {"case_id": excluded.case_id, "reason": excluded.reason.value, "detail": excluded.detail}
                for excluded in selection.excluded
            ],
        },
    }
    if known_defects is not None:
        document["known_defects"] = _known_defects(known_defects, known_defects_path)
    else:
        document["known_defects"] = None
    document |= {
        "implementations": implementations,
        "ci": {"result": result.value, "exit_code": result.exit_code, "reasons": [reason.value for reason in reasons]},
    }
    return Report(document, result, reasons, tuple(groups for _, groups in sessions_))

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Replay of a recorded run or of one of its checks, and the replay record.

`replay` verifies the supplied inputs with `preflight`, runs the checks in
scope again in one bounded session, builds an ordinary report of the new
run, and compares the recorded evidence of both reports. `record` returns
the separate document that ties them together, and `record_error` checks it
against its published schema. `docs/replay.md` specifies all of them.

The replay result says whether recorded evidence was given again. It is
never a conformance verdict: a reproduced mismatch still fails.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from referencing import Registry

from .canonical import canonicalize
from .evaluation import MISSING, Verdict
from .execution import execute
from .provenance import (
    Item,
    Preflight,
    ReplayReason,
    Stage,
    preflight,
    replay_reasons,
    verify_files,
    verify_handshake,
)
from .reader import SavedReport
from .reporting import GROUPED_REPORT_SCHEMA, Report, build_report
from .schemas import shorten
from .selection import Selection, SelectionPolicy, select
from .session import AdapterCommand, ExecutionControls, ExecutionStatus, SessionStatus
from .strictjson import JsonValue

REPLAY_SCHEMA = "urn:opentlv:probe:schema:replay:1"
"""The schema identity of the replay record."""

_SCHEMA_FILE = files("opentlv_probe") / "record" / "schemas" / "replay-1.schema.json"


class ReplayResult(StrEnum):
    """Whether a replay reproduced the recorded evidence. It is not the CI result."""

    REPRODUCED = "reproduced"
    CHANGED = "changed"
    UNVERIFIED = "unverified"

    @property
    def exit_code(self) -> int:
        """The exit code of the command `replay` for this result."""
        return {"reproduced": 0, "unverified": 1, "changed": 3}[self.value]


class Comparison(StrEnum):
    """How the fresh evidence of one check relates to the recorded evidence."""

    REPRODUCED = "reproduced"
    CHANGED = "changed"
    EXECUTION_FAILED = "execution-failed"
    FAILURE_REPEATED = "failure-repeated"
    NOT_COMPARABLE = "not-comparable"


@dataclass(frozen=True, slots=True)
class CheckComparison:
    """The comparison of one check in scope.

    `digest` is the recorded one. `comparison` and `diagnostics_differ` are
    `None` when no adapter was started. `changes` names what differs in a
    `changed` check: `support`, `status`, `response`, `reason_match`, and
    `verdict`. Diagnostics never affect the comparison.
    """

    check_id: str
    digest: str
    comparison: Comparison | None = None
    changes: tuple[str, ...] = ()
    diagnostics_differ: bool | None = None


@dataclass(frozen=True, slots=True)
class Replay:
    """The outcome of a replay.

    `report` is the report of the new run, or `None` when the replay was
    refused. `items` has the evidence of every stage that was reached.
    """

    source: SavedReport
    focus: str | None
    items: tuple[Item, ...]
    checks: tuple[CheckComparison, ...]
    reasons: tuple[ReplayReason, ...]
    report: Report | None = None

    @property
    def result(self) -> ReplayResult:
        """The result that the reasons give, where `unverified` takes precedence."""
        if not self.reasons:
            return ReplayResult.REPRODUCED
        return ReplayResult.CHANGED if _CHANGES.issuperset(self.reasons) else ReplayResult.UNVERIFIED


_CHANGES = frozenset({ReplayReason.SESSION_CHANGED, ReplayReason.CHECK_CHANGED})
"""The reasons that show another outcome with verified inputs and identities."""


# Comparison ------------------------------------------------------------------

_RESPONSE_EVIDENCE = ("status", "observation", "cause", "limit")
_RESPONSE_DIAGNOSTICS = ("detail", "native_code")


def _members(item: dict[str, Any] | None, names: Sequence[str]) -> dict[str, Any] | None:
    return None if item is None else {name: item[name] for name in names if name in item}


def _evidence(check: dict[str, Any]) -> dict[str, Any]:
    """Return the compared evidence of a recorded check, and what follows from it."""
    return {
        "support": _members(check["support"], ("applicability",)),
        "status": check["execution"]["status"],
        "response": _members(check["response"], _RESPONSE_EVIDENCE),
        "reason_match": check["reason_match"],
        "verdict": check["verdict"],
    }


def _diagnostics(check: dict[str, Any]) -> list[Any]:
    return [
        _members(check["support"], ("detail",)),
        check["execution"]["detail"],
        _members(check["response"], _RESPONSE_DIAGNOSTICS),
    ]


def compare_check(source: dict[str, Any], fresh: dict[str, Any]) -> CheckComparison:
    """Compare two recorded checks with the same, verified definition."""
    old, new = _evidence(source), _evidence(fresh)
    changes: tuple[str, ...] = ()
    if old["status"] == ExecutionStatus.NOT_RUN:
        comparison = Comparison.NOT_COMPARABLE
    elif new["verdict"] == Verdict.ERROR:
        repeated = old["status"] == new["status"]
        comparison = Comparison.FAILURE_REPEATED if repeated else Comparison.EXECUTION_FAILED
    else:
        changes = tuple(name for name in old if canonicalize(old[name]) != canonicalize(new[name]))
        comparison = Comparison.CHANGED if changes else Comparison.REPRODUCED
    differ = _diagnostics(source) != _diagnostics(fresh)
    return CheckComparison(source["check_id"], source["digest"], comparison, changes, differ)


_CHECK_REASONS = {
    Comparison.CHANGED: ReplayReason.CHECK_CHANGED,
    Comparison.EXECUTION_FAILED: ReplayReason.EXECUTION_FAILED,
    Comparison.FAILURE_REPEATED: ReplayReason.FAILURE_REPEATED,
    Comparison.NOT_COMPARABLE: ReplayReason.EVIDENCE_UNAVAILABLE,
}


def _session_reason(source: str, fresh: str, focused: bool) -> ReplayReason | None:
    if fresh != SessionStatus.COMPLETED:
        return ReplayReason.FAILURE_REPEATED if source == fresh else ReplayReason.EXECUTION_FAILED
    if source != SessionStatus.COMPLETED and not focused:
        return ReplayReason.SESSION_CHANGED
    # Another check may have caused the failure of the source session.
    return None


# Replay ----------------------------------------------------------------------


def _source_checks(source: SavedReport, focus: str | None) -> list[dict[str, Any]]:
    """Return the recorded checks in scope, none when the report does not have exactly one session."""
    assert source.document is not None
    sessions = source.document["implementations"]
    if len(sessions) != 1:
        return []
    return [check for check in sessions[0]["checks"] if focus in (None, check["check_id"])]


def _scope(checked: Preflight) -> tuple[SelectionPolicy, Selection]:
    """Return the policy and the selection of the new run."""
    assert checked.source.document is not None and checked.snapshot is not None
    recorded = checked.source.document["selection"]
    if checked.focus is None:
        policy = SelectionPolicy.of(recorded["cases"], recorded["include_deprecated"], recorded["requests"])
        return policy, select(checked.snapshot, policy)
    policy = SelectionPolicy.of([checked.checks[0].case_id], recorded["include_deprecated"], recorded["requests"])
    return policy, Selection(checked.checks, (), ())


def replay(
    source: SavedReport,
    corpus: Path | str,
    command: AdapterCommand,
    known_defects: bytes | None = None,
    check_id: str | None = None,
    *,
    controls: ExecutionControls | None = None,
    known_defects_path: str | None = None,
    command_line: Sequence[str] | None = None,
) -> Replay:
    """Run the checks of a valid report again, or only `check_id`, and compare the results.

    `corpus` and `known_defects` are the supplied inputs, as for
    `preflight`, which also defines the exceptions. `command` is the adapter
    to start; Probe never uses the recorded one. When the preflight refuses
    the replay, no adapter starts and the result has no report.

    `known_defects_path` and `command_line` are only recorded in the report
    of the new run.
    """
    controls = controls if controls is not None else ExecutionControls()
    checked = preflight(source, corpus, known_defects, check_id, command=command, controls=controls)
    recorded = _source_checks(source, check_id)
    if checked.refused:
        skipped = tuple(CheckComparison(check["check_id"], check["digest"]) for check in recorded)
        return Replay(source, check_id, checked.items, skipped, checked.reasons)

    assert source.document is not None and checked.snapshot is not None
    policy, selection = _scope(checked)
    session = execute(command, checked.snapshot, selection.checks, controls)
    report = build_report(
        checked.snapshot,
        policy,
        selection,
        [session],
        corpus_path=str(corpus),
        command=command_line,
        known_defects=checked.known_defects,
        known_defects_path=known_defects_path,
        report_version=5 if source.document["schema"] == GROUPED_REPORT_SCHEMA else None,
    )

    document = cast(dict[str, Any], report.document)
    (old,), (new,) = source.document["implementations"], document["implementations"]
    checks = tuple(compare_check(first, second) for first, second in zip(recorded, new["checks"], strict=True))
    items = (
        *(item for item in checked.items if item.stage is not Stage.HANDSHAKE),
        *verify_handshake(source, session.handshake),
        *verify_files(source, checked.snapshot),
    )
    found = {
        *replay_reasons(items),
        *(_CHECK_REASONS[check.comparison] for check in checks if check.comparison in _CHECK_REASONS),
        _session_reason(old["session"]["status"], new["session"]["status"], check_id is not None),
    }
    reasons = tuple(reason for reason in ReplayReason if reason in found)
    return Replay(source, check_id, items, checks, reasons, report)


# Record ----------------------------------------------------------------------


def _item_record(item: Item) -> dict[str, Any]:
    record: dict[str, Any] = {"name": item.name, "stage": item.stage.value, "check_id": item.check_id}
    record |= {"required": item.required, "state": item.state.value}
    record |= {
        name: value for name, value in (("recorded", item.recorded), ("found", item.found)) if value is not MISSING
    }
    record["detail"] = item.detail
    return record


def record(outcome: Replay, source_path: str, fresh_path: str | None, fresh_data: bytes | None) -> dict[str, JsonValue]:
    """Return the replay record.

    `source_path` is the path of the source report as given, and
    `fresh_path` and `fresh_data` are the path and the exact bytes of the
    report of the new run, both `None` for a refused replay.
    """
    if (outcome.report is None) != (fresh_data is None) or (fresh_path is None) != (fresh_data is None):
        raise ValueError("the record needs the fresh report exactly when the replay has one")
    document = outcome.source.document
    assert document is not None
    sessions = document["implementations"]
    fresh = None if outcome.report is None else cast(dict[str, Any], outcome.report.document)
    focused = None
    if outcome.focus is not None:
        digest = next(
            check["digest"] for part in sessions for check in part["checks"] if check["check_id"] == outcome.focus
        )
        focused = {"check_id": outcome.focus, "digest": digest}
    return {
        "schema": REPLAY_SCHEMA,
        "source": {"path": source_path, "schema": document["schema"], "sha256": outcome.source.sha256},
        "fresh": None
        if fresh is None or fresh_data is None
        else {"path": fresh_path, "schema": fresh["schema"], "sha256": hashlib.sha256(fresh_data).hexdigest()},
        "scope": {"replay": "full" if focused is None else "focused", "check": cast(JsonValue, focused)},
        "sessions": {
            "source": sessions[0]["session"]["status"] if len(sessions) == 1 else None,
            "fresh": None if fresh is None else fresh["implementations"][0]["session"]["status"],
        },
        "items": [_item_record(item) for item in outcome.items],
        "checks": [
            {
                "check_id": check.check_id,
                "digest": check.digest,
                "comparison": None if check.comparison is None else check.comparison.value,
                "changes": list(check.changes),
                "diagnostics_differ": check.diagnostics_differ,
            }
            for check in outcome.checks
        ],
        "result": {
            "result": outcome.result.value,
            "exit_code": outcome.result.exit_code,
            "reasons": [reason.value for reason in outcome.reasons],
        },
    }


@lru_cache(maxsize=None)
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(_SCHEMA_FILE.read_text(encoding="utf-8")), registry=Registry())


def record_error(document: JsonValue) -> str | None:
    """Return the most relevant violation of the schema of the replay record, or `None`."""
    error = best_match(_validator().iter_errors(document))
    if error is None:
        return None
    pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
    return f"{pointer}: {shorten(error.message)}"

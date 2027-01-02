# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Execution plans: the exact checks of a selection on one pinned snapshot.

`build_plan` records a selection, `read_plan` validates the bytes of a saved
plan, and `verify_plan` selects again from a supplied snapshot and compares
the result with the plan. Only a verified plan gives checks to execute.
`docs/execution-plan.md` specifies the artifact, its rules, and their codes.

This module starts no process. A plan names checks and no expectation, and
none of it is ever part of an adapter request.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

from .canonical import DIGEST_PREFIX, canonicalize
from .model import Check
from .reader import Diagnostic
from .selection import Selection, SelectionPolicy, select
from .snapshot import Snapshot
from .workload import SavedDocument, read_document

PLAN_SCHEMA = "urn:opentlv:probe:schema:execution-plan:1"
"""The schema identity of the execution plan."""

_SCHEMAS = files("opentlv_probe") / "execution_plan" / "schemas"


@dataclass(frozen=True, slots=True)
class PlanVerification:
    """What `verify_plan` found.

    `groups` has the checks of each group, loaded from the supplied snapshot.
    It is empty unless the plan is verified, which means that `diagnostics`
    is empty.
    """

    groups: tuple[tuple[Check, ...], ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


def plan_digest(document: dict[str, Any]) -> str:
    """Return the identity of a plan, which covers every member except `digest`."""
    covered = canonicalize({name: value for name, value in document.items() if name != "digest"})
    return DIGEST_PREFIX + hashlib.sha256(covered.encode("utf-8")).hexdigest()


def build_plan(
    snapshot: Snapshot,
    policy: SelectionPolicy = SelectionPolicy(),
    groups: Iterable[Iterable[str]] | None = None,
) -> dict[str, Any]:
    """Return the plan of the checks that `policy` selects from `snapshot`.

    Each group lists check IDs, or case IDs for all selected checks of a
    case. Naming groups states that they are independent of each other, which
    Probe cannot check. Without `groups`, all checks are in one group. Raises
    `ValueError` when the snapshot has a defect, a filter is unknown, nothing
    is selected, or the groups do not have every selected check exactly once.
    """
    if not _clean(snapshot):
        raise ValueError("the snapshot has Corpus defects, so no plan can be made")
    assert snapshot.inputs is not None
    selection = select(snapshot, policy)
    unknown = _unknown(selection)
    if unknown:
        raise ValueError(f"the {snapshot.collection} collection has no {', '.join(unknown)}")
    if not selection.checks:
        raise ValueError("the selection has no check")
    document: dict[str, Any] = {
        "schema": PLAN_SCHEMA,
        "corpus": {"collection": snapshot.collection.value, "sha256": snapshot.inputs.content},
        "selection": {
            "cases": sorted(policy.case_ids),
            "include_deprecated": policy.include_deprecated,
            "requests": [list(descriptor) for descriptor in sorted(policy.requests)],
            "formats": sorted(policy.formats),
            "rules": sorted(policy.rules),
            "tags": sorted(policy.tags),
            "required_capabilities": sorted(policy.required_capabilities),
        },
        "checks": _checks(selection),
        "excluded": _excluded(selection),
        "groups": _groups(selection.checks, groups),
    }
    return {**document, "digest": plan_digest(document)}


def plan_text(document: dict[str, Any]) -> str:
    """Return exactly the text to write for a plan, which equal plans share."""
    return json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def read_plan(data: bytes) -> SavedDocument:
    """Validate the bytes of a saved plan, without a snapshot."""
    return read_document(data, PLAN_SCHEMA, "plan", _contradiction, _SCHEMAS)


def verify_plan(plan: SavedDocument, snapshot: Snapshot) -> PlanVerification:
    """Select again from `snapshot` and compare the result with a plan that `read_plan` returned.

    Run it with the loaded snapshot that the execution will use, before any
    adapter starts.
    """
    if plan.document is None:
        assert plan.diagnostic is not None
        return PlanVerification(diagnostics=(plan.diagnostic,))
    document = plan.document
    corpus = document["corpus"]
    if corpus["collection"] != snapshot.collection:
        message = f"the supplied collection is {snapshot.collection}, not {corpus['collection']}"
        return PlanVerification(diagnostics=(Diagnostic("plan.collection", message, "/corpus/collection"),))
    if not _clean(snapshot):
        message = "the supplied snapshot has Corpus defects"
        return PlanVerification(diagnostics=(Diagnostic("plan.snapshot-defect", message),))
    assert snapshot.inputs is not None

    found: list[Diagnostic] = []
    if corpus["sha256"] != snapshot.inputs.content:
        message = f"the supplied snapshot has the digest {snapshot.inputs.content}"
        found.append(Diagnostic("plan.snapshot", message, "/corpus/sha256"))
    filters = document["selection"]
    selection = select(
        snapshot,
        SelectionPolicy.of(
            filters["cases"],
            filters["include_deprecated"],
            (tuple(descriptor) for descriptor in filters["requests"]),
            formats=filters["formats"],
            rules=filters["rules"],
            tags=filters["tags"],
            required_capabilities=filters["required_capabilities"],
        ),
    )
    found.extend(
        Diagnostic("plan.filter", f"the supplied snapshot has no {name}", "/selection") for name in _unknown(selection)
    )
    found.extend(_check_changes(document["checks"], _checks(selection)))
    found.extend(_exclusion_changes(document["excluded"], _excluded(selection)))
    if found:
        return PlanVerification(diagnostics=tuple(found))
    checks = {check.check_id: check for check in selection.checks}
    return PlanVerification(tuple(tuple(checks[check_id] for check_id in group) for group in document["groups"]))


def _clean(snapshot: Snapshot) -> bool:
    # The content digest covers only files that could be read, so it does not identify a snapshot with a defect.
    return snapshot.usable and not snapshot.defects and not snapshot.unusable and snapshot.inputs is not None


def _unknown(selection: Selection) -> list[str]:
    return [f"case {name}" for name in selection.unknown] + [
        f"{name} {value}" for name, value in selection.unknown_filters
    ]


def _checks(selection: Selection) -> list[dict[str, str]]:
    return [
        {"check_id": check.check_id, "digest": check.digest, "state": check.state.value} for check in selection.checks
    ]


def _excluded(selection: Selection) -> list[dict[str, str]]:
    return [{"case_id": item.case_id, "reason": item.reason.value} for item in selection.excluded]


def _groups(checks: Sequence[Check], groups: Iterable[Iterable[str]] | None) -> list[list[str]]:
    """Return the groups in plan order. Raise `ValueError` unless they have each check exactly once."""
    if groups is None:
        return [[check.check_id for check in checks]]
    names: dict[str, list[str]] = {}
    for check in checks:
        names[check.check_id] = [check.check_id]
        names.setdefault(check.case_id, []).append(check.check_id)
    placed: set[str] = set()
    result = []
    for group in groups:
        members: list[str] = []
        for name in group:
            if name not in names:
                raise ValueError(f"the group member {name} is not a selected check or a case with one")
            for check_id in names[name]:
                if check_id in placed:
                    raise ValueError(f"the check {check_id} is named more than once in the groups")
                placed.add(check_id)
                members.append(check_id)
        if not members:
            raise ValueError("a group is empty")
        result.append(sorted(members))
    missing = [check.check_id for check in checks if check.check_id not in placed]
    if missing:
        raise ValueError(f"{len(missing)} of {len(checks)} selected checks are in no group, first {missing[0]}")
    return sorted(result)


def _disorder(values: Sequence[Any], what: str, at: str) -> Diagnostic | None:
    """Return the first value that is not greater than the one before it."""
    for index, (before, value) in enumerate(zip(values, values[1:]), 1):
        if value == before:
            return Diagnostic("plan.duplicate", f"the {what} is repeated", f"{at}/{index}")
        if value < before:
            return Diagnostic("plan.order", f"the {what} is not in ascending order", f"{at}/{index}")
    return None


def _contradiction(document: dict[str, Any]) -> Diagnostic | None:
    """Return the first rule that a plan breaks although it is valid against its schema."""
    for name, values in document["selection"].items():
        if isinstance(values, list):
            found = _disorder(values, "filter value", f"/selection/{name}")
            if found is not None:
                return found
    planned = [check["check_id"] for check in document["checks"]]
    return (
        _disorder(planned, "check", "/checks")
        or _disorder([item["case_id"] for item in document["excluded"]], "excluded case", "/excluded")
        or _bad_group(document["groups"], set(planned))
        or _bad_digest(document)
    )


def _bad_group(groups: list[list[str]], planned: set[str]) -> Diagnostic | None:
    placed: set[str] = set()
    for index, group in enumerate(groups):
        for position, check_id in enumerate(group):
            at = f"/groups/{index}/{position}"
            if check_id not in planned:
                return Diagnostic("plan.grouping", f"{check_id} is not a check of the plan", at)
            if check_id in placed:
                return Diagnostic("plan.grouping", f"{check_id} is in the groups more than once", at)
            placed.add(check_id)
        found = _disorder(group, "check", f"/groups/{index}")
        if found is not None:
            return found
    missing = sorted(planned - placed)
    if missing:
        return Diagnostic("plan.grouping", f"{missing[0]} is in no group", "/groups")
    return _disorder([group[0] for group in groups], "group", "/groups")


def _bad_digest(document: dict[str, Any]) -> Diagnostic | None:
    digest = plan_digest(document)
    if document["digest"] == digest:
        return None
    return Diagnostic("plan.digest", f"the plan has the digest {digest}", "/digest")


def _check_changes(planned: list[dict[str, str]], selected: list[dict[str, str]]) -> Iterable[Diagnostic]:
    current = {check["check_id"]: check for check in selected}
    for index, check in enumerate(planned):
        check_id = check["check_id"]
        found = current.pop(check_id, None)
        if found is None:
            yield Diagnostic("plan.check-missing", f"{check_id} is no longer selected", f"/checks/{index}")
            continue
        for member, code in (("digest", "plan.definition"), ("state", "plan.lifecycle")):
            if check[member] != found[member]:
                message = f"{check_id} has the {member} {found[member]}, not {check[member]}"
                yield Diagnostic(code, message, f"/checks/{index}/{member}")
    for check_id in current:
        yield Diagnostic("plan.check-added", f"{check_id} is selected but not planned", "/checks")


def _exclusion_changes(planned: list[dict[str, str]], selected: list[dict[str, str]]) -> Iterable[Diagnostic]:
    before, now = ({item["case_id"]: item["reason"] for item in items} for items in (planned, selected))
    for case_id in sorted(before.keys() | now.keys()):
        recorded, found = before.get(case_id, "not excluded"), now.get(case_id, "not excluded")
        if recorded != found:
            yield Diagnostic("plan.exclusion", f"{case_id} is now {found}, and the plan records {recorded}", "/excluded")

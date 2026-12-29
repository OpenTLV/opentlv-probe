# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Verification of the inputs and identities of a recorded run.

`preflight` compares a valid saved report with a supplied snapshot and
known-defect document, before any adapter starts, and `verify_handshake`
compares its identities with the handshake of a new session. After the run,
`verify_files` checks the complete manifest against its recorded content pin.
`docs/replay.md` specifies the evidence, its states, and the stages.

This module starts no process. Every value of the report is data: Probe
never opens a recorded path, runs a recorded command, or uses either as a
default. It reads only the snapshot that the caller names.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

from .adapter import Handshake
from .evaluation import MISSING, expectation
from .known_defects import KnownDefects, load_known_defects
from .layout import SnapshotInputs, inspect_layout
from .model import Case, Check, Collection, Defect, State
from .paths import OutsideSnapshot
from .reader import SavedReport
from .reporting import (
    GROUPED_REPORT_SCHEMA,
    controls_record,
    declaration_record,
    file_record,
    identity_record,
    package_version,
)
from .selection import SelectionPolicy, select
from .session import AdapterCommand, ExecutionControls, ExecutionStatus
from .snapshot import LOG_PATHS, REGISTRY_PATH, Snapshot, load_snapshot
from .strictjson import JsonValue


REPLAYABLE_SCHEMAS = (GROUPED_REPORT_SCHEMA,)
"""The report versions whose replay is specified, whatever else the reader accepts."""


class ItemState(StrEnum):
    """What is known about one item of evidence.

    `missing` is a gap of the supplied inputs and `unavailable` a gap of the
    source report. `unchecked` was not compared.
    """

    VERIFIED = "verified"
    CHANGED = "changed"
    MISSING = "missing"
    UNAVAILABLE = "unavailable"
    UNCHECKED = "unchecked"


class Stage(StrEnum):
    """When an item is verified. The first two stages precede the adapter."""

    SOURCE = "source"
    PREFLIGHT = "preflight"
    HANDSHAKE = "handshake"
    AFTER_RUN = "after-run"


class ReplayReason(StrEnum):
    """Why a replay did not reproduce the recorded result, or cannot show it.

    A preflight gives only the reasons that the evidence of its stages can
    give. The last two show another outcome; every other one leaves the
    replay unverified.
    """

    SOURCE_NOT_REPLAYABLE = "source-not-replayable"
    INPUT_MISSING = "input-missing"
    INPUT_CHANGED = "input-changed"
    CHECK_INELIGIBLE = "check-ineligible"
    EVIDENCE_UNAVAILABLE = "evidence-unavailable"
    IDENTITY_CHANGED = "identity-changed"
    EXECUTION_FAILED = "execution-failed"
    FAILURE_REPEATED = "failure-repeated"
    SESSION_CHANGED = "session-changed"
    CHECK_CHANGED = "check-changed"


_REFUSALS = frozenset(
    {
        ReplayReason.SOURCE_NOT_REPLAYABLE,
        ReplayReason.INPUT_MISSING,
        ReplayReason.INPUT_CHANGED,
        ReplayReason.CHECK_INELIGIBLE,
    }
)

SOURCE_SESSION = "source-session"
_INPUTS = ("collection", "snapshot-content", "registry-file", "lifecycle-file", "selection", "corpus-defects", "known-defects")
_IDENTITIES = ("adapter-identity", "implementation-identity")


@dataclass(frozen=True, slots=True)
class Item:
    """One item of evidence and its state.

    Only a `required` item affects the result. `recorded` is the value of
    the source report and `found` the supplied or observed one; each is
    `MISSING` where there is none. `check_id` names the check of an item
    that concerns one check. `detail` is for people.
    """

    name: str
    stage: Stage
    required: bool
    state: ItemState
    recorded: JsonValue | object = MISSING
    found: JsonValue | object = MISSING
    detail: str = ""
    check_id: str | None = None


@dataclass(frozen=True, slots=True)
class Preflight:
    """The result of the stages before an adapter starts.

    `focus` is the check that a focused replay names. `snapshot`, `checks`,
    and `known_defects` are the verified inputs that a replay executes;
    they are complete only when it is not `refused`. `ineligible` lists the
    checks that the lifecycle rules exclude, each with the explanation.
    """

    source: SavedReport
    focus: str | None
    items: tuple[Item, ...]
    ineligible: tuple[tuple[str, str], ...] = ()
    snapshot: Snapshot | None = None
    checks: tuple[Check, ...] = ()
    known_defects: KnownDefects | None = None

    @property
    def reasons(self) -> tuple[ReplayReason, ...]:
        """Every reason found, in the order of `ReplayReason`. Without one, the preflight succeeded."""
        return replay_reasons(self.items, bool(self.ineligible))

    @property
    def refused(self) -> bool:
        """Whether no adapter may start."""
        return not _REFUSALS.isdisjoint(self.reasons)


def replay_reasons(items: Iterable[Item], ineligible: bool = False) -> tuple[ReplayReason, ...]:
    """Return the reasons that the states of the required items give, in the order of `ReplayReason`."""
    found = {ReplayReason.CHECK_INELIGIBLE} if ineligible else set()
    for item in items:
        if not item.required:
            continue
        if item.state is ItemState.MISSING:
            found.add(ReplayReason.INPUT_MISSING)
        elif item.state is ItemState.CHANGED:
            changed_identity = item.stage is Stage.HANDSHAKE
            found.add(ReplayReason.IDENTITY_CHANGED if changed_identity else ReplayReason.INPUT_CHANGED)
        elif item.state is ItemState.UNAVAILABLE:
            unusable = item.name == SOURCE_SESSION
            found.add(ReplayReason.SOURCE_NOT_REPLAYABLE if unusable else ReplayReason.EVIDENCE_UNAVAILABLE)
    return tuple(reason for reason in ReplayReason if reason in found)


def _same(first: Any, second: Any) -> bool:
    # Unlike canonical JSON, this also accepts every timeout and argument of a command line.
    return json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def _compared(name: str, stage: Stage, required: bool, recorded: Any, found: Any, detail: str = "") -> Item:
    """Return the item of two values that both exist, with `detail` only when they differ."""
    if _same(recorded, found):
        return Item(name, stage, required, ItemState.VERIFIED, recorded, found)
    return Item(name, stage, required, ItemState.CHANGED, recorded, found, detail)


def _differing(first: dict[str, Any], second: dict[str, Any]) -> list[str]:
    """Return the members that only one object has or that differ, in order."""
    return [
        name
        for name in dict.fromkeys((*first, *second))
        if name not in first or name not in second or not _same(first[name], second[name])
    ]


# Preflight -------------------------------------------------------------------


def preflight(
    source: SavedReport,
    corpus: Path | str,
    known_defects: bytes | None = None,
    check_id: str | None = None,
    *,
    command: AdapterCommand | None = None,
    controls: ExecutionControls | None = None,
) -> Preflight:
    """Verify the inputs of a replay of a valid report, without starting a process.

    `corpus` is the supplied snapshot directory, `known_defects` the bytes
    of the supplied document, if any, and `check_id` the check of a focused
    replay. `command` and `controls` are those of the new run; without them,
    their informational items stay `unchecked`.

    Raises `ValueError` for a report that is not valid, has a version that
    cannot be replayed yet, or does not contain the check, `SnapshotNotFound` when `corpus` is not a directory, and
    `InvalidKnownDefects` when the document has the recorded hash, but this
    Probe refuses it. Every other problem is an item.
    """
    document = source.document
    if document is None:
        raise ValueError("only a valid report can be replayed")
    if document["schema"] not in REPLAYABLE_SCHEMAS:
        raise ValueError("the version of the report cannot be replayed")
    sessions = document["implementations"]
    if check_id is not None and not any(item["check_id"] == check_id for part in sessions for item in part["checks"]):
        raise ValueError(f"the report has no check {check_id}")

    count = len(sessions)
    if count != 1 or not sessions[0]["checks"]:
        detail = f"the report has {count} sessions" if count != 1 else "the session has no check"
        session = Item(SOURCE_SESSION, Stage.SOURCE, True, ItemState.UNAVAILABLE, detail=detail)
        later = [Item(name, Stage.PREFLIGHT, True, ItemState.UNCHECKED) for name in _INPUTS]
        later += [Item(name, Stage.HANDSHAKE, True, ItemState.UNCHECKED) for name in _IDENTITIES]
        return Preflight(source, check_id, (session, *later, *_shown_only(document)))

    (implementation,) = sessions
    recorded = [item for item in implementation["checks"] if check_id in (None, item["check_id"])]
    snapshot = load_snapshot(corpus, Collection(document["corpus"]["collection"]))
    items = [
        Item(SOURCE_SESSION, Stage.SOURCE, True, ItemState.VERIFIED),
        _collection(snapshot),
        (_compared("snapshot-content", Stage.PREFLIGHT, True, document["corpus"]["snapshot"]["sha256"],
                   snapshot.inputs.content, "the snapshot content differs")
         if snapshot.usable and snapshot.inputs else
         Item("snapshot-content", Stage.PREFLIGHT, True, ItemState.UNCHECKED, detail=_NOT_COMPARED)),
        *_snapshot_files(
            Stage.PREFLIGHT,
            document,
            snapshot.collection,
            [file_record(snapshot, REGISTRY_PATH), file_record(snapshot, LOG_PATHS[snapshot.collection])],
        ),
    ]
    if check_id is None:
        items += [_selection(document, snapshot), _corpus_defects(document, snapshot)]
    declarations, loaded = _known_defects(document, known_defects)
    items.append(declarations)

    checks: list[Check] = []
    ineligible: list[tuple[str, str]] = []
    for item in recorded:
        definition, check = _definition(item, snapshot)
        items += [definition, _result(item)]
        if check is None:
            continue
        checks.append(check)
        if check.state is State.INVALID:
            ineligible.append((check.check_id, "the case was invalidated, so it is never executed"))
        elif check.state is State.DEPRECATED and not document["selection"]["include_deprecated"]:
            ineligible.append((check.check_id, "the case is deprecated, and the source run excludes deprecated cases"))

    items += verify_handshake(source, None)
    items += _environment(document)
    items += _execution(implementation, command, controls)
    items += _shown_only(document)
    return Preflight(source, check_id, tuple(items), tuple(ineligible), snapshot, tuple(checks), loaded)


_NOT_COMPARED = "not compared, because the collection of the snapshot cannot be used"


def _describe(defects: Iterable[Defect]) -> str:
    return "; ".join(f"{defect.path}: {defect.code}: {defect.message}" for defect in defects)


def _collection(snapshot: Snapshot) -> Item:
    name = snapshot.collection.value
    if snapshot.usable:
        return Item("collection", Stage.PREFLIGHT, True, ItemState.VERIFIED, name, name)
    needed = (REGISTRY_PATH, LOG_PATHS[snapshot.collection])
    absent = any(defect.code == "snapshot.missing" and defect.path in needed for defect in snapshot.defects)
    detail = f"the collection cannot be used: {_describe(snapshot.defects)}"
    state = ItemState.MISSING if absent else ItemState.CHANGED
    return Item("collection", Stage.PREFLIGHT, True, state, name, detail=detail)


def _snapshot_files(
    stage: Stage, document: dict[str, Any], collection: Collection, records: Iterable[dict[str, Any]]
) -> list[Item]:
    """Compare the recorded hashes of the registry and the lifecycle log with the file records of Probe."""
    found = {record["path"]: record["sha256"] for record in records}
    return [
        _snapshot_file(name, stage, document, relative, found[relative])
        for name, relative in (("registry-file", REGISTRY_PATH), ("lifecycle-file", LOG_PATHS[collection]))
    ]


def _snapshot_file(name: str, stage: Stage, document: dict[str, Any], relative: str, found: str | None) -> Item:
    # The path comes from Probe. A recorded path only selects a recorded hash.
    hashes = {file["sha256"] for file in document["corpus"]["files"] if file["path"] == relative}
    recorded = hashes.pop() if len(hashes) == 1 else None
    value: Any = MISSING if found is None else found
    if recorded is None:
        detail = f"the report does not record one hash of {relative}"
        return Item(name, stage, True, ItemState.UNAVAILABLE, found=value, detail=detail)
    if found is None:
        detail = f"{relative} is not a readable file of the snapshot"
        return Item(name, stage, True, ItemState.MISSING, recorded, detail=detail)
    return _compared(name, stage, True, recorded, found, f"the bytes of {relative} differ")


def verify_files(source: SavedReport, snapshot: Snapshot) -> tuple[Item, ...]:
    """Read the caller-supplied snapshot again after the adapter exits."""
    if source.document is None:
        raise ValueError("only a valid report can be replayed")
    if snapshot.inputs is None:
        raise ValueError("post-run verification requires the snapshot captured at preflight")
    inputs = SnapshotInputs(snapshot.root)
    defects = inspect_layout(inputs)
    # Layout inspection discovers additions. The trusted local preflight manifest
    # supplies every consumed path, including any that layout inspection skips.
    for path in sorted(snapshot.inputs.hashes.keys() - inputs.data.keys()):
        try:
            inputs.read(path)
        except FileNotFoundError:
            defects.append(Defect(path, "snapshot.missing", "recorded input is missing"))
        except (OSError, OutsideSnapshot) as error:
            defects.append(Defect(path, "snapshot.unreadable", str(error)))
    recorded = source.document["corpus"]["snapshot"]["sha256"]
    if defects:
        absent = any(defect.code == "snapshot.missing" for defect in defects)
        state = ItemState.MISSING if absent else ItemState.CHANGED
        pin = Item("snapshot-content", Stage.AFTER_RUN, True, state, recorded, detail=_describe(defects))
    else:
        pin = _compared("snapshot-content", Stage.AFTER_RUN, True, recorded, inputs.content,
                        "snapshot content differs")
    files = [
        {"path": path, "sha256": inputs.hashes.get(path)}
        for path in (REGISTRY_PATH, LOG_PATHS[snapshot.collection])
    ]
    return (pin, *_snapshot_files(Stage.AFTER_RUN, source.document, snapshot.collection, files))


def _selection(document: dict[str, Any], snapshot: Snapshot) -> Item:
    selection = document["selection"]
    (implementation,) = document["implementations"]

    def record(checks: Iterable[str], excluded: Iterable[tuple[str, str]]) -> dict[str, Any]:
        return {
            "checks": list(checks),
            "excluded": [{"case_id": case_id, "reason": reason} for case_id, reason in sorted(excluded)],
        }

    recorded = record(
        (item["check_id"] for item in implementation["checks"]),
        ((item["case_id"], item["reason"]) for item in selection["excluded"]),
    )
    if not snapshot.usable:
        return Item("selection", Stage.PREFLIGHT, True, ItemState.UNCHECKED, recorded, detail=_NOT_COMPARED)
    selected = select(snapshot, SelectionPolicy.of(selection["cases"], selection["include_deprecated"], selection["requests"]))
    found = record(
        (check.check_id for check in selected.checks),
        ((item.case_id, item.reason.value) for item in selected.excluded),
    )
    detail = f"the recorded policy gives other {' and '.join(_differing(recorded, found))}"
    return _compared("selection", Stage.PREFLIGHT, True, recorded, found, detail)


def _corpus_defects(document: dict[str, Any], snapshot: Snapshot) -> Item:
    def record(defects: Iterable[tuple[str, str, str | None]]) -> list[JsonValue]:
        # `None` sorts before every case ID. The order of the defects has no meaning.
        ordered = sorted(defects, key=lambda item: (item[0], item[1], item[2] or ""))
        return [
            {"path": path, "code": code, **({} if case_id is None else {"case_id": case_id})}
            for path, code, case_id in ordered
        ]

    recorded = record((item["path"], item["code"], item.get("case_id")) for item in document["corpus"]["defects"])
    found = record((item.path, item.code, item.case_id) for item in snapshot.defects)
    return _compared("corpus-defects", Stage.PREFLIGHT, True, recorded, found, "the snapshot has other Corpus defects")


def _known_defects(document: dict[str, Any], data: bytes | None) -> tuple[Item, KnownDefects | None]:
    # Version 1 has no member `known_defects`, because its run had no document.
    recorded = document.get("known_defects")

    def item(state: ItemState, found: Any = MISSING, detail: str = "") -> Item:
        value = MISSING if recorded is None else recorded["sha256"]
        return Item("known-defects", Stage.PREFLIGHT, True, state, value, found, detail)

    if data is None:
        if recorded is None:
            return item(ItemState.VERIFIED, detail="neither run has a document"), None
        return item(ItemState.MISSING, detail="the source run had a document, but none was supplied"), None
    found = hashlib.sha256(data).hexdigest()
    if recorded is None:
        return item(ItemState.CHANGED, found, "the source run had no document, but one was supplied"), None
    if found != recorded["sha256"]:
        return item(ItemState.CHANGED, found, "the bytes of the document differ"), None
    loaded = load_known_defects(data)
    declarations = cast(JsonValue, [declaration_record(declaration) for declaration in loaded.declarations])
    if loaded.schema != recorded["schema"] or not _same(declarations, recorded["declarations"]):
        detail = "the hashes are equal, but the document has other declarations than the report records"
        return item(ItemState.CHANGED, found, detail), None
    return item(ItemState.VERIFIED, found), loaded


# One check -------------------------------------------------------------------


def _definition(recorded: dict[str, Any], snapshot: Snapshot) -> tuple[Item, Check | None]:
    """Compare a recorded check with its assertion in the snapshot, and return that check, if any."""
    check_id, case_id = recorded["check_id"], recorded["case_id"]
    digest = {"digest": recorded["digest"]}

    def item(state: ItemState, detail: str = "", old: Any = digest, new: Any = MISSING) -> Item:
        return Item("check-definition", Stage.PREFLIGHT, True, state, old, new, detail, check_id)

    if not snapshot.usable:
        return item(ItemState.UNCHECKED, _NOT_COMPARED), None
    unusable = snapshot.unusable.get(case_id)
    if unusable is not None:
        detail = _describe(defect for defect in snapshot.defects if defect.case_id == case_id)
        return item(ItemState.CHANGED, f"{unusable.reason}: {unusable.detail}; {detail}".removesuffix("; ")), None
    case = snapshot.cases.get(case_id)
    if case is None:
        return item(ItemState.MISSING, "the snapshot does not contain the case"), None
    check = next((check for check in case.checks() if check.check_id == check_id), None)
    if check is None:
        detail = "the case has no such assertion"
        return item(ItemState.MISSING, detail, new={"digest": case.digest}), None

    found = _members(case, check)
    # Versions 1 and 2 do not record `standard`, which the digest covers.
    old = {name: recorded[name] for name in found if name in recorded}
    old["requires"] = sorted(old["requires"])
    new = {name: found[name] for name in old}
    differing = _differing(old, new)
    if not differing:
        return item(ItemState.VERIFIED, new=digest), check
    names = dict.fromkeys(("digest", *differing))
    detail = f"differs in {', '.join(differing)}"
    return item(ItemState.CHANGED, detail, {n: old[n] for n in names}, {n: new[n] for n in names}), check


def _members(case: Case, check: Check) -> dict[str, Any]:
    """Return the definition of a check with the members of a report."""
    request = check.request
    return {
        "digest": check.digest,
        "state": check.state.value,
        "standard": {"ref": check.standard_ref, "rules": check.rules},
        "request": {"operation": request.operation, "strictness": request.strictness, "view": request.view},
        "requires": sorted(check.requires),
        "expect": expectation(case, check.key),
    }


def _result(recorded: dict[str, Any]) -> Item:
    status = recorded["execution"]["status"]
    state, detail = ItemState.VERIFIED, ""
    if status == ExecutionStatus.NOT_RUN:
        state, detail = ItemState.UNAVAILABLE, "the check was not run, so there is no result to reproduce"
    return Item("check-result", Stage.PREFLIGHT, True, state, status, detail=detail, check_id=recorded["check_id"])


# Handshake -------------------------------------------------------------------

_NO_HANDSHAKE = "the source run had no valid handshake"
_HANDSHAKE_COMMON = ("type", "version", "adapter", "implementation")


def verify_handshake(source: SavedReport, handshake: Handshake | None) -> tuple[Item, ...]:
    """Compare the handshake of a replayable report with the one of a new session.

    Without a new handshake, because no session ran or because it failed
    first, every item that the report records is `unchecked`. The identities
    are required and compared by exact string equality, where a revision on
    one side only is a change. They are what the adapter declares, not a
    proof of the binary behind it.
    """
    document = source.document
    if document is None or len(document["implementations"]) != 1:
        raise ValueError("only a report with one session can be replayed")
    (implementation,) = document["implementations"]
    identities: tuple[tuple[str, Any], ...] = (
        ("adapter", handshake and identity_record(handshake.adapter)),
        ("implementation", handshake and identity_record(handshake.implementation)),
    )
    record = implementation["handshake"]
    if record is None:
        names = [(f"{name}-identity", True) for name, _ in identities]
        names += [(f"{name}-revision", False) for name, _ in identities]
        names += [("protocol", False), ("support", False)]
        return tuple(
            Item(name, Stage.HANDSHAKE, required, ItemState.UNAVAILABLE, detail=_NO_HANDSHAKE)
            for name, required in names
        )

    def item(name: str, required: bool, recorded: Any, found: Any, what: str) -> Item:
        if handshake is None:
            return Item(name, Stage.HANDSHAKE, required, ItemState.UNCHECKED, recorded)
        return _compared(name, Stage.HANDSHAKE, required, recorded, found, what)

    items = []
    for name, found in identities:
        recorded = implementation[name]
        names = ", ".join(_differing(recorded, found or {}))
        items.append(item(f"{name}-identity", True, recorded, found, f"the {name} declares another {names}"))
    for name, found in identities:
        old, new = implementation[name].get("revision", MISSING), (found or {}).get("revision", MISSING)
        if handshake is not None and MISSING in (old, new):
            state, detail = ItemState.CHANGED, "only one side declares a revision"
            if old is new:
                state, detail = ItemState.UNAVAILABLE, "without a revision, the version may not identify the build"
            items.append(Item(f"{name}-revision", Stage.HANDSHAKE, False, state, old, new, detail))
        else:
            items.append(item(f"{name}-revision", False, old, new, "the revisions differ"))
    selected = implementation["session"]["protocol"]["selected"]
    items.append(item("protocol", False, selected, handshake and handshake.version, "the protocol versions differ"))
    support, declared = (
        {name: value for name, value in part.items() if name not in _HANDSHAKE_COMMON}
        for part in (record, handshake.record if handshake else {})
    )
    items.append(item("support", False, support, declared, "the adapter declares other support or limits"))
    return tuple(items)


# Informational items ---------------------------------------------------------


def _environment(document: dict[str, Any]) -> list[Item]:
    reproduction = document["reproduction"]
    items = []
    for name, recorded, found in (
        ("probe", document["probe"]["version"], package_version("opentlv-probe")),
        ("python", reproduction["python"], platform.python_version()),
        ("platform", reproduction["platform"], sys.platform),
        ("jsonschema", reproduction["dependencies"]["jsonschema"], package_version("jsonschema")),
    ):
        if recorded == "unknown":
            detail = "the source run could not determine it"
            items.append(Item(name, Stage.PREFLIGHT, False, ItemState.UNAVAILABLE, found=found, detail=detail))
        else:
            items.append(_compared(name, Stage.PREFLIGHT, False, recorded, found))
    return items


def _execution(
    implementation: dict[str, Any], command: AdapterCommand | None, controls: ExecutionControls | None
) -> list[Item]:
    recorded_controls = implementation["session"]["controls"]
    recorded_command = {name: implementation["command"][name] for name in ("program", "arguments")}
    items = []
    if controls is None:
        items.append(Item("controls", Stage.PREFLIGHT, False, ItemState.UNCHECKED, recorded_controls))
    else:
        found = controls_record(controls)
        detail = f"differs in {', '.join(_differing(recorded_controls, found))}"
        items.append(_compared("controls", Stage.PREFLIGHT, False, recorded_controls, found, detail))
    if command is None:
        items.append(Item("adapter-command", Stage.PREFLIGHT, False, ItemState.UNCHECKED, recorded_command))
    else:
        given = {"program": command.program, "arguments": list(command.arguments)}
        items.append(_compared("adapter-command", Stage.PREFLIGHT, False, recorded_command, given))
    return items


def _shown_only(document: dict[str, Any]) -> list[Item]:
    """Return the items that are never compared."""
    corpus, known_defects = document["corpus"], document.get("known_defects")
    values: list[tuple[str, Any, str]] = [
        ("source-command", document["reproduction"]["command"], "the Python API built the report"),
        ("corpus-path", corpus["path"], ""),
        ("corpus-root", corpus["root"], ""),
    ]
    if known_defects is not None:
        values.append(("known-defects-path", known_defects["path"], "the Python API built the report"))
    return [
        Item(name, Stage.SOURCE, False, ItemState.UNAVAILABLE, detail=meaning)
        if value is None
        else Item(name, Stage.SOURCE, False, ItemState.UNCHECKED, value)
        for name, value, meaning in values
    ]

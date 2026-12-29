# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Projection of a collection's lifecycle log.

The projection follows the universal test case contract: every case starts
active without a replacement, the events apply in `seq` order, each event
must be permitted from the current state and bound to the current
definition digest, and the projected current digest must equal the digest
of the case file. The first digest of a case is the `digest` of its first
event, or the digest of its file when it has no events.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .model import Projection, Revision, State
from .strictjson import JsonValue

_PERMITTED_FROM: dict[str, frozenset[State]] = {
    "deprecate": frozenset({State.ACTIVE}),
    "invalidate": frozenset({State.ACTIVE, State.DEPRECATED}),
    "reinstate": frozenset({State.DEPRECATED}),
    "revise": frozenset({State.ACTIVE, State.DEPRECATED}),
}


class LogDefect(Exception):
    """The log cannot be projected; no case of its collection is usable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class _Track:
    state: State = State.ACTIVE
    digest: str | None = None
    replacement: str | None = None
    history: list[Revision] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class LogProjection:
    """The projection of every case of a collection.

    `projections` holds every case whose current digest is known and equals
    its file. `mismatches` maps each other case that has events to the
    reason its file does not match the log.
    """

    projections: dict[str, Projection]
    mismatches: dict[str, str]
    removed_keys: dict[str, frozenset[str]]


def _text(event: Mapping[str, JsonValue], name: str) -> str | None:
    value = event.get(name)
    return value if isinstance(value, str) else None


def project(
    events: Sequence[Mapping[str, JsonValue]],
    stable_after_seq: int | None,
    file_digests: Mapping[str, str | None],
) -> LogProjection:
    """Project a schema-valid log onto the case files of its collection.

    `file_digests` maps every case ID of the collection to the definition
    digest of its file, or to `None` when the file has no digest. Raises
    `LogDefect` at the first event that the contract does not permit.
    """
    tracks = {case_id: _Track() for case_id in file_digests}
    removed: dict[str, set[str]] = {}

    if stable_after_seq is not None and stable_after_seq > len(events):
        raise LogDefect("lifecycle.stable", f"stable.after_seq {stable_after_seq} follows the last event")

    for position, event in enumerate(events, start=1):
        seq = event.get("seq")
        if seq != position:
            raise LogDefect("lifecycle.seq", f"event {position} has seq {seq}; seq values are contiguous from 1")
        kind = _text(event, "event") or ""
        case_id = _text(event, "case") or ""
        digest = _text(event, "digest")
        reason = _text(event, "reason") or ""
        where = f"event {seq} ({kind} {case_id})"

        track = tracks.get(case_id)
        if track is None:
            raise LogDefect("lifecycle.case", f"{where} names a case that the collection does not contain")
        if track.digest is None:
            track.digest = digest
        elif digest != track.digest:
            raise LogDefect("lifecycle.digest", f"{where} is not bound to the current digest {track.digest}")
        permitted = _PERMITTED_FROM.get(kind)
        migration = kind == "revise" and reason == "migration"
        if not migration and (permitted is None or track.state not in permitted):
            raise LogDefect("lifecycle.transition", f"{where} is not permitted from state {track.state}")

        replacement = _text(event, "replacement")
        if replacement is not None:
            target = tracks.get(replacement)
            if replacement == case_id or target is None:
                raise LogDefect(
                    "lifecycle.replacement", f"{where} names {replacement}, which is not another case of the collection"
                )
            if target.state is not State.ACTIVE:
                raise LogDefect("lifecycle.replacement", f"{where} names {replacement}, which is not active")

        if kind == "deprecate":
            track.state = State.DEPRECATED
            track.replacement = replacement
        elif kind == "invalidate":
            track.state = State.INVALID
            track.replacement = replacement
        elif kind == "reinstate":
            track.state = State.ACTIVE
            track.replacement = None
        else:
            if reason == "correction" and stable_after_seq is not None and position > stable_after_seq:
                raise LogDefect("lifecycle.stable", f"{where} is a correction after the phase boundary")
            assert track.digest is not None
            track.history.append(Revision(track.digest, reason))
            track.digest = _text(event, "revised_digest")
            keys = event.get("removed_keys", [])
            if isinstance(keys, list):
                removed.setdefault(case_id, set()).update(key for key in keys if isinstance(key, str))

    _check_replacement_cycles(tracks)

    projections: dict[str, Projection] = {}
    mismatches: dict[str, str] = {}
    for case_id, track in tracks.items():
        actual = file_digests[case_id]
        if track.digest is None:
            if actual is None:
                continue
            track.digest = actual
        elif actual is None:
            continue
        elif actual != track.digest:
            mismatches[case_id] = f"definition digest {actual} differs from the projected digest {track.digest}"
            continue
        projections[case_id] = Projection(track.state, track.digest, track.replacement, tuple(track.history))
    return LogProjection(
        projections, mismatches, {case_id: frozenset(keys) for case_id, keys in removed.items()}
    )


def _check_replacement_cycles(tracks: Mapping[str, _Track]) -> None:
    for start in tracks:
        seen = {start}
        current = tracks[start].replacement
        while current is not None:
            if current in seen:
                raise LogDefect("lifecycle.replacement", f"following replacements from {start} leads back to {current}")
            seen.add(current)
            current = tracks[current].replacement

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Lifecycle selection of the checks of a loaded collection.

Selection uses only the projected lifecycle state and case IDs, never the
namespace, the serial, or any domain-specific member:

- Active cases are selected by default.
- Deprecated cases are selected only when the policy includes them, even
  when they are named explicitly.
- Invalid cases are never selected, whatever the policy, so their results
  are never conformance evidence.
- Unusable cases, Corpus defects and unsupported case schemas, are never
  selected.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from .layout import FORMAT
from .model import Check, State
from .snapshot import Snapshot


class Exclusion(StrEnum):
    """Why a case of the collection contributes no selected check."""

    DEPRECATED = "deprecated"
    INVALID = "invalid"
    CORPUS_DEFECT = "corpus-defect"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class SelectionPolicy:
    """Which cases to select.

    An empty `case_ids` selects every case of the collection; otherwise only
    the named cases are considered.
    """

    case_ids: frozenset[str] = frozenset()
    include_deprecated: bool = False
    requests: frozenset[tuple[str, str, str, str, str]] = frozenset()

    def __post_init__(self) -> None:
        for descriptor in self.requests:
            if (
                len(descriptor) != 5
                or not all(isinstance(part, str) for part in descriptor)
                or not FORMAT.fullmatch(descriptor[0])
                or not re.fullmatch(r"[a-z][a-z0-9]{0,15}", descriptor[1])
                or not all(re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", part) for part in descriptor[2:])
            ):
                raise ValueError(f"invalid release-scoped request descriptor: {descriptor!r}")

    @classmethod
    def of(
        cls,
        case_ids: Iterable[str] = (),
        include_deprecated: bool = False,
        requests: Iterable[tuple[str, str, str, str, str]] = (),
    ) -> SelectionPolicy:
        """Select cases and exact request descriptors from the supplied iterables."""
        return cls(frozenset(case_ids), include_deprecated, frozenset(tuple(key) for key in requests))


@dataclass(frozen=True, slots=True)
class Excluded:
    """A considered case that contributes no selected check."""

    case_id: str
    reason: Exclusion
    detail: str


@dataclass(frozen=True, slots=True)
class Selection:
    """The result of applying a policy to a collection.

    `checks` are ordered by check ID. `unknown` lists the explicitly named
    case IDs that the collection does not contain.
    """

    checks: tuple[Check, ...]
    excluded: tuple[Excluded, ...]
    unknown: tuple[str, ...]


def select(snapshot: Snapshot, policy: SelectionPolicy = SelectionPolicy()) -> Selection:
    """Select the checks of a loaded collection under a policy."""
    known = snapshot.cases.keys() | snapshot.unusable.keys()
    considered = sorted(policy.case_ids & known) if policy.case_ids else sorted(known)
    unknown = tuple(sorted(policy.case_ids - known))

    checks: list[Check] = []
    excluded: list[Excluded] = []
    for case_id in considered:
        unusable = snapshot.unusable.get(case_id)
        if unusable is not None:
            excluded.append(Excluded(case_id, Exclusion(unusable.reason.value), unusable.detail))
            continue
        case = snapshot.cases[case_id]
        if case.state is State.INVALID:
            excluded.append(Excluded(case_id, Exclusion.INVALID, "invalid cases are never selected"))
        elif case.state is State.DEPRECATED and not policy.include_deprecated:
            excluded.append(Excluded(case_id, Exclusion.DEPRECATED, "deprecated cases require explicit inclusion"))
        else:
            checks.extend(check for check in case.checks() if not policy.requests or check.descriptor in policy.requests)
    checks.sort(key=lambda check: check.check_id)
    return Selection(tuple(checks), tuple(excluded), unknown)

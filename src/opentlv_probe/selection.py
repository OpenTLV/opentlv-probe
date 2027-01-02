# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Selection of the checks of a loaded collection.

Selection uses only the projected lifecycle state, case IDs, requests, and
the common metadata of the cases, never the namespace, the serial, or any
domain-specific member. `docs/selection.md` specifies the filters. No
filter overrides the lifecycle:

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
from typing import Any

from .layout import FORMAT
from .model import Case, Check, State
from .snapshot import Snapshot


_RULES = re.compile(r"[a-z][a-z0-9]{0,15}")
_KEY = re.compile(r"(?=.{1,32}\Z)[a-z][a-z0-9]*(-[a-z0-9]+)*")


class Exclusion(StrEnum):
    """Why a case of the collection contributes no selected check."""

    DEPRECATED = "deprecated"
    INVALID = "invalid"
    CORPUS_DEFECT = "corpus-defect"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class SelectionPolicy:
    """Which cases to select.

    An empty filter does not restrict the selection. Repeated values of one
    filter are alternatives, and different filters must all match. `case_ids`,
    `formats`, `rules`, and `tags` restrict the cases, `requests` and
    `required_capabilities` the single checks. A required capability is what a
    check requires, never what an adapter declares.
    """

    case_ids: frozenset[str] = frozenset()
    include_deprecated: bool = False
    requests: frozenset[tuple[str, str, str, str, str]] = frozenset()
    formats: frozenset[str] = frozenset()
    rules: frozenset[str] = frozenset()
    tags: frozenset[str] = frozenset()
    required_capabilities: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        for name, grammar, values in (
            ("format", FORMAT, self.formats),
            ("rule set", _RULES, self.rules),
            ("tag", _KEY, self.tags),
            ("required capability", _KEY, self.required_capabilities),
        ):
            for value in values:
                if not isinstance(value, str) or not grammar.fullmatch(value):
                    raise ValueError(f"invalid {name}: {value!r}")
        for descriptor in self.requests:
            if (
                len(descriptor) != 5
                or not all(isinstance(part, str) for part in descriptor)
                or not FORMAT.fullmatch(descriptor[0])
                or not _RULES.fullmatch(descriptor[1])
                or not all(re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", part) for part in descriptor[2:])
            ):
                raise ValueError(f"invalid release-scoped request descriptor: {descriptor!r}")

    @classmethod
    def of(
        cls,
        case_ids: Iterable[str] = (),
        include_deprecated: bool = False,
        requests: Iterable[tuple[str, str, str, str, str]] = (),
        *,
        formats: Iterable[str] = (),
        rules: Iterable[str] = (),
        tags: Iterable[str] = (),
        required_capabilities: Iterable[str] = (),
    ) -> SelectionPolicy:
        """Build a policy from the supplied iterables."""
        return cls(
            frozenset(case_ids),
            include_deprecated,
            frozenset(tuple(key) for key in requests),
            frozenset(formats),
            frozenset(rules),
            frozenset(tags),
            frozenset(required_capabilities),
        )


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
    case IDs that the collection does not contain, and `unknown_filters` the
    name and value of each metadata filter that the snapshot does not know.
    """

    checks: tuple[Check, ...]
    excluded: tuple[Excluded, ...]
    unknown: tuple[str, ...]
    unknown_filters: tuple[tuple[str, str], ...] = ()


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
        if not _matches(case, policy):
            continue
        if case.state is State.INVALID:
            excluded.append(Excluded(case_id, Exclusion.INVALID, "invalid cases are never selected"))
        elif case.state is State.DEPRECATED and not policy.include_deprecated:
            excluded.append(Excluded(case_id, Exclusion.DEPRECATED, "deprecated cases require explicit inclusion"))
        else:
            checks.extend(
                check
                for check in case.checks()
                if (not policy.requests or check.descriptor in policy.requests)
                and (not policy.required_capabilities or policy.required_capabilities & check.requires)
            )
    checks.sort(key=lambda check: check.check_id)
    return Selection(tuple(checks), tuple(excluded), unknown, _unknown_filters(snapshot, policy))


def _matches(case: Case, policy: SelectionPolicy) -> bool:
    """Whether the metadata of a usable case matches the filters for cases."""
    ref, rules = case.standard
    return (
        (not policy.formats or ref in policy.formats)
        and (not policy.rules or rules in policy.rules)
        and (not policy.tags or not policy.tags.isdisjoint(case.tags))
    )


def _unknown_filters(snapshot: Snapshot, policy: SelectionPolicy) -> tuple[tuple[str, str], ...]:
    """Return each filter value that the registry, or for tags the usable cases, do not have."""
    tags = frozenset().union(*(case.tags for case in snapshot.cases.values())) if policy.tags else frozenset()
    return tuple(
        (name, value)
        for name, values, known in (
            ("format", policy.formats, snapshot.formats.keys()),
            ("rule set", policy.rules, frozenset().union(*snapshot.formats.values())),
            ("tag", policy.tags, tags),
            ("required capability", policy.required_capabilities, snapshot.capabilities),
        )
        for value in sorted(values - known)
    )


def planned_policy(filters: dict[str, Any]) -> SelectionPolicy:
    """Return the policy that the member `selection` of an execution plan records."""
    return SelectionPolicy.of(
        filters["cases"],
        filters["include_deprecated"],
        (tuple(descriptor) for descriptor in filters["requests"]),
        formats=filters["formats"],
        rules=filters["rules"],
        tags=filters["tags"],
        required_capabilities=filters["required_capabilities"],
    )


def recorded_policy(policy: SelectionPolicy, selection: Selection | None) -> SelectionPolicy:
    """Return the policy that a report records, with case IDs and requests only.

    The report has no member for a metadata filter. A policy with one is
    recorded as the cases that it considered and that have a selected check
    or are excluded. With a required capability, which applies to checks, the
    requests are those of the selected checks. See `docs/selection.md` for the
    selections that this cannot express.
    """
    if selection is None or not (policy.formats or policy.rules or policy.tags or policy.required_capabilities):
        return policy
    cases = {check.case_id for check in selection.checks} | {item.case_id for item in selection.excluded}
    requests = policy.requests
    if policy.required_capabilities and selection.checks:
        requests = frozenset(check.descriptor for check in selection.checks)
    return SelectionPolicy(frozenset(cases) or policy.case_ids, policy.include_deprecated, requests)

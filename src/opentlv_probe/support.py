# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Generic support and applicability decisions before execution.

A `SupportDeclaration` states which normative contracts, rule sets, and
requests an implementation supports and which capabilities it declares.
The decision compares only these common members of a check, so it needs no
domain-specific logic:

1. A check whose standard, rule set, or request the declaration does not
   support is unsupported.
2. Otherwise, a check that requires a capability the declaration lacks is
   not applicable.
3. Otherwise, the check is applicable and may be executed.

The adapter handshake populates the declaration; its wire format belongs
to the adapter protocol. Support for a format configuration, and limits
that an implementation reports at run time, are decided by execution.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .model import Check, Request


class Applicability(StrEnum):
    """The pre-execution decision for one check."""

    APPLICABLE = "applicable"
    NOT_APPLICABLE = "not-applicable"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class StandardSupport:
    """Support for one normative contract edition."""

    ref: str
    rules: frozenset[str]
    requests: frozenset[Request]


@dataclass(frozen=True, slots=True)
class SupportDeclaration:
    """What an implementation declares that it supports."""

    standards: tuple[StandardSupport, ...] = ()
    capabilities: frozenset[str] = frozenset()

    def standard(self, ref: str) -> StandardSupport | None:
        """Return the declared support for an edition, if any."""
        for standard in self.standards:
            if standard.ref == ref:
                return standard
        return None


@dataclass(frozen=True, slots=True)
class SupportDecision:
    """The decision for one check and the reason when it is not applicable."""

    applicability: Applicability
    detail: str = ""


def decide(check: Check, declaration: SupportDeclaration) -> SupportDecision:
    """Decide whether a check is applicable to a declared implementation."""
    standard = declaration.standard(check.standard_ref)
    if standard is None:
        return SupportDecision(Applicability.UNSUPPORTED, f"standard {check.standard_ref} is not supported")
    if check.rules not in standard.rules:
        return SupportDecision(Applicability.UNSUPPORTED, f"rule set {check.rules} is not supported")
    if check.request not in standard.requests:
        request = check.request
        return SupportDecision(
            Applicability.UNSUPPORTED,
            f"request {request.operation}/{request.strictness}/{request.view} is not supported",
        )
    missing = sorted(check.requires - declaration.capabilities)
    if missing:
        return SupportDecision(Applicability.NOT_APPLICABLE, f"capabilities not declared: {', '.join(missing)}")
    return SupportDecision(Applicability.APPLICABLE)

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Generic support and applicability decisions before execution.

A `SupportDeclaration` states, for each normative contract edition, which
rule sets, requests, and format configurations an implementation supports
and which capabilities it has. The decision compares only these common
members of a check, so it needs no domain-specific logic:

1. A check whose standard, rule set, request, or configuration the
   declaration does not support is unsupported.
2. Otherwise, a check that requires a capability that the declaration of
   its edition lacks is not applicable.
3. Otherwise, the check is applicable and may be executed.

The adapter handshake populates the declaration, see `adapter`. The
supported configurations are a JSON Schema Draft 2020-12 schema, which is
applied to the configuration of the case without format checks. Limits
that an implementation reports at run time are decided by execution.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache

from jsonschema import Draft202012Validator
from referencing import Registry

from .canonical import canonicalize
from .model import Check, Request
from .strictjson import JsonValue, parse


class Applicability(StrEnum):
    """The pre-execution decision for one check."""

    APPLICABLE = "applicable"
    NOT_APPLICABLE = "not-applicable"
    UNSUPPORTED = "unsupported"


class InvalidDeclaration(ValueError):
    """A declaration cannot be applied, such as an unresolvable configuration schema."""


@lru_cache(maxsize=64)
def _configuration_validator(schema: str) -> Draft202012Validator:
    # Without a registry, a reference can resolve only within the schema.
    return Draft202012Validator(parse(schema.encode("utf-8")), registry=Registry())


@dataclass(frozen=True, slots=True)
class StandardSupport:
    """Support for one normative contract edition.

    `configurations` is a JSON Schema Draft 2020-12 schema, an object or a
    boolean, that every supported format configuration satisfies. `True`
    supports every configuration. `capabilities` are the capabilities of
    the edition that the implementation has.
    """

    ref: str
    rules: frozenset[str]
    requests: frozenset[Request]
    capabilities: frozenset[str] = frozenset()
    configurations: JsonValue = True

    def supports_configuration(self, configuration: JsonValue) -> bool:
        """Whether a format configuration satisfies `configurations`.

        Raises `InvalidDeclaration` when the schema cannot be applied.
        """
        if self.configurations is True:
            return True
        if self.configurations is False:
            return False
        try:
            validator = _configuration_validator(canonicalize(self.configurations))
            return bool(validator.is_valid(configuration))
        except Exception as error:  # Any failure to apply an adapter's schema is its error.
            raise InvalidDeclaration(f"the configuration schema of {self.ref} cannot be applied: {error}") from None


@dataclass(frozen=True, slots=True)
class SupportDeclaration:
    """What an implementation declares that it supports."""

    standards: tuple[StandardSupport, ...] = ()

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


def decide(check: Check, declaration: SupportDeclaration, configuration: JsonValue) -> SupportDecision:
    """Decide whether a check is applicable to a declared implementation.

    `configuration` is the format configuration of the check's case,
    `normative.configuration`. Raises `InvalidDeclaration` when the
    declared configuration schema cannot be applied to it.
    """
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
    if not standard.supports_configuration(configuration):
        return SupportDecision(Applicability.UNSUPPORTED, "the format configuration is not supported")
    missing = sorted(check.requires - standard.capabilities)
    if missing:
        return SupportDecision(Applicability.NOT_APPLICABLE, f"capabilities not declared: {', '.join(missing)}")
    return SupportDecision(Applicability.APPLICABLE)

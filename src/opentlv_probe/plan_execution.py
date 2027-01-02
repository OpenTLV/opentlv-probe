# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The outcome of an execution plan, which `parallel.execute_plan` returns.

These records have a module of their own, because the CI policy and the
report use them, and `parallel` depends on both through the plan reader.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, cast

from .adapter import Handshake
from .execution import CheckExecution
from .isolation import ExecutionResult, Isolation
from .resources import ResourceControls
from .session import AdapterCommand, ExecutionControls


class PlanStop(StrEnum):
    """Why no other group followed.

    `finished` says only that every group was started. Its sessions can still
    have failed. `group-failed` is a failure of one group that concerns the
    others, and `cancelled` an interruption by the caller.
    """

    FINISHED = "finished"
    GROUP_FAILED = "group-failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class GroupExecution:
    """The execution of one group of a plan, whose checks keep their order.

    `result` is `None` for a group that was not started. All of its checks are
    then `not-run`.
    """

    executions: tuple[CheckExecution, ...]
    result: ExecutionResult | None


@dataclass(frozen=True, slots=True)
class PlanExecution:
    """The outcome of a plan.

    `groups` follows the order of the plan, whatever the order in which the
    groups ended. `handshake` is the reference handshake of all groups, the
    valid one of the first session of the first group, if any. `plan` is the
    verified document, and `plan_sha256` the hash of its bytes as given.
    `resources` are the limits as decided before the first group; each group
    records its own.
    """

    plan: dict[str, Any]
    plan_sha256: str
    command: AdapterCommand
    controls: ExecutionControls
    containment: str
    offered_versions: tuple[int, ...]
    isolation: Isolation
    resources: ResourceControls
    workers: int
    stop: PlanStop
    detail: str
    handshake: Handshake | None
    groups: tuple[GroupExecution, ...]

    @property
    def plan_digest(self) -> str:
        """The identity of the plan."""
        return cast(str, self.plan["digest"])

    @property
    def executions(self) -> tuple[CheckExecution, ...]:
        """The execution of each planned check, exactly once and in the order of the plan."""
        found = (execution for group in self.groups for execution in group.executions)
        return tuple(sorted(found, key=lambda execution: execution.check.check_id))

    @property
    def complete(self) -> bool:
        """Whether every applicable check was sent, and every session completed and was cleaned up."""
        return self.stop is PlanStop.FINISHED and all(
            group.result is not None and group.result.complete for group in self.groups
        )

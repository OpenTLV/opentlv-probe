# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Limits of the CPU time and memory of an adapter.

`ResourceLimits` is what a caller requests. `resolve_limits` decides once,
before an adapter starts, whether this platform can enforce each requested
limit, and returns the `ResourceControls` that `session.run_session`
applies to a process. A required limit that is unavailable starts no
adapter, and a best-effort one is left out and recorded as unavailable.

This module knows the platforms and the resource limits of Linux. The job
object that enforces both limits on Windows belongs to `session`, next to
the process that it contains. `docs/adapter-isolation.md` specifies the
units, the scope, and the evidence.
"""

from __future__ import annotations

import signal
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum

if sys.platform == "linux":
    import resource

MIB = 1024 * 1024
_MAX_INTEGER = 2**53 - 1
"""The largest integer that a JSON report can carry exactly."""

_MAX_RLIMIT_CPU = (2**64 - 1) // 10**9
"""The highest `RLIMIT_CPU`: Linux converts it to nanoseconds in 64 bits."""


class ResourceLimit(StrEnum):
    """The limits, in the order in which evidence lists their events."""

    CPU_TIME = "cpu-time"
    MEMORY = "memory"


@dataclass(frozen=True, slots=True)
class ResourceLimits:
    """The requested limits of each session: CPU time in seconds and memory in MiB.

    Both are whole numbers from 1, and `None` requests no limit. With
    `required` false, a limit that the platform cannot enforce is left out
    instead of preventing the start of the adapter.
    """

    cpu_time: int | None = None
    memory: int | None = None
    required: bool = True

    def __post_init__(self) -> None:
        for name, factor in (("cpu_time", 1000), ("memory", MIB)):
            value = getattr(self, name)
            if value is None:
                continue
            maximum = _MAX_INTEGER // factor
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
                raise ValueError(f"{name} must be an integer from 1 to {maximum}")
        if not isinstance(self.required, bool):
            raise ValueError("required must be a boolean")


class LimitState(StrEnum):
    """Whether the platform enforces a requested limit."""

    ENFORCED = "enforced"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class LimitControl:
    """A requested limit and how it is enforced.

    `requested` and `effective` are milliseconds of CPU time or bytes of
    memory. `effective`, `scope`, and `mechanism` are `None` when the limit
    is unavailable, and `detail` then says why.
    """

    requested: int
    required: bool
    effective: int | None = None
    scope: str | None = None
    mechanism: str | None = None
    detail: str = ""

    @property
    def state(self) -> LimitState:
        """Whether the limit is enforced."""
        return LimitState.UNAVAILABLE if self.effective is None else LimitState.ENFORCED


@dataclass(frozen=True, slots=True)
class ResourceControls:
    """The limits of a session as `resolve_limits` decided them; `None` was not requested."""

    cpu_time: LimitControl | None = None
    memory: LimitControl | None = None

    def effective(self, limit: ResourceLimit) -> int | None:
        """Return the enforced value of a limit, or `None` when it is not enforced."""
        control = self.cpu_time if limit is ResourceLimit.CPU_TIME else self.memory
        return None if control is None else control.effective

    @property
    def enforced(self) -> bool:
        """Whether any limit has to be applied to a process."""
        return any(self.effective(limit) is not None for limit in ResourceLimit)

    @property
    def refusal(self) -> str:
        """Why no adapter may start: the details of required limits that are unavailable, or empty."""
        controls = (self.cpu_time, self.memory)
        return "; ".join(
            control.detail
            for control in controls
            if control is not None and control.required and control.state is LimitState.UNAVAILABLE
        )

    def not_applied(self, detail: str) -> ResourceControls:
        """Return the controls of a process that could not get its limits and therefore did not run."""

        def failed(control: LimitControl | None) -> LimitControl | None:
            if control is None or control.state is LimitState.UNAVAILABLE:
                return control
            return replace(control, effective=None, scope=None, mechanism=None, detail=detail)

        return ResourceControls(failed(self.cpu_time), failed(self.memory))


class ControlUnavailable(Exception):
    """An enforceable limit could not be applied to a process, so the adapter did not run."""


# Scope and mechanism of each limit. A platform that is not listed has none.
_MECHANISMS = {
    "win32": {
        ResourceLimit.CPU_TIME: ("process-tree", "job-accounting"),
        ResourceLimit.MEMORY: ("process-tree", "job-memory"),
    },
    "linux": {
        ResourceLimit.CPU_TIME: ("process", "rlimit-cpu"),
        ResourceLimit.MEMORY: ("process", "rlimit-as"),
    },
}
_NAMES = {ResourceLimit.CPU_TIME: "CPU time", ResourceLimit.MEMORY: "memory"}


def describe(limit: ResourceLimit, value: int) -> str:
    """Return a limit with its value in milliseconds or bytes, as in `the memory limit of 64 MiB`."""
    amount = f"{value // 1000} s" if limit is ResourceLimit.CPU_TIME else f"{value // MIB} MiB"
    return f"the {_NAMES[limit]} limit of {amount}"


def _hard_cpu_limit(milliseconds: int) -> int:
    # The kernel sends SIGXCPU at the soft limit, and SIGKILL at the hard
    # limit to an adapter that survived it.
    return milliseconds // 1000 + 1


def _obstacle(limit: ResourceLimit, value: int, platform: str) -> str:
    """Return why the platform cannot enforce a limit, or an empty string."""
    if platform not in _MECHANISMS:
        return f"Probe has no {_NAMES[limit]} limit for this platform"
    if limit is ResourceLimit.MEMORY and value > sys.maxsize:
        return f"{describe(limit, value)} exceeds the address space of this platform"
    if sys.platform == "linux":
        if limit is ResourceLimit.CPU_TIME:
            kind, needed, unit = resource.RLIMIT_CPU, _hard_cpu_limit(value), "s"
            if needed > _MAX_RLIMIT_CPU:
                return f"{describe(limit, value)} exceeds the highest limit of the kernel"
        else:
            kind, needed, unit = resource.RLIMIT_AS, value, "bytes"
        hard = resource.getrlimit(kind)[1]
        if hard != resource.RLIM_INFINITY and hard < needed:
            return (
                f"{describe(limit, value)} needs a hard limit of {needed} {unit}, "
                f"but the inherited one is {hard} {unit}"
            )
    return ""


def resolve_limits(limits: ResourceLimits, platform: str = sys.platform) -> ResourceControls:
    """Decide which requested limits this platform enforces, without starting a process.

    Call it once for all sessions of a test execution, so that they have
    the same controls: a limit that is available now must then be applied
    to every process, also when it was requested as best effort.
    """

    def control(limit: ResourceLimit, value: int | None) -> LimitControl | None:
        if value is None:
            return None
        obstacle = _obstacle(limit, value, platform)
        if obstacle:
            return LimitControl(value, limits.required, detail=obstacle)
        scope, mechanism = _MECHANISMS[platform][limit]
        return LimitControl(value, limits.required, value, scope, mechanism)

    return ResourceControls(
        control(ResourceLimit.CPU_TIME, None if limits.cpu_time is None else limits.cpu_time * 1000),
        control(ResourceLimit.MEMORY, None if limits.memory is None else limits.memory * MIB),
    )


def rlimit_setup(controls: ResourceControls) -> Callable[[], None] | None:
    """Return the function that sets the enforced limits in a child process before it runs the adapter.

    It runs between fork and exec, so the limits never apply to Probe, and
    an exception in it prevents the exec. It returns `None` when there is
    nothing to set.
    """
    if sys.platform != "linux" or not controls.enforced:
        return None
    cpu_time = controls.effective(ResourceLimit.CPU_TIME)
    memory = controls.effective(ResourceLimit.MEMORY)

    def setup() -> None:
        if cpu_time is not None:
            # An ignored or blocked signal is inherited through exec, and the
            # soft limit would then have no effect.
            signal.signal(signal.SIGXCPU, signal.SIG_DFL)
            signal.pthread_sigmask(signal.SIG_UNBLOCK, (signal.SIGXCPU,))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_time // 1000, _hard_cpu_limit(cpu_time)))
        if memory is not None:
            # Last, because this copy of Probe may already exceed the limit
            # and could not allocate memory for anything else.
            resource.setrlimit(resource.RLIMIT_AS, (memory, memory))

    return setup

# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Generic execution of one bounded adapter session.

`run_session` starts an adapter as a child process, without a shell, and
runs one session of the adapter protocol with it: hello, handshake, one
request at a time for the subjects that its caller plans, and the end of
input. It returns a `SessionOutcome` with an execution status for every
subject.

This module makes no conformance decision. It knows no snapshot, case,
check, or expectation, so it neither refuses a subject of an invalid case
nor judges an observation. `execution` adds the checks that run before the
adapter starts and the support decisions; use its `execute` to run checks
of the Corpus. `docs/execution-boundary.md` describes the boundary.

Execution is bounded by `ExecutionControls`:

- Standard output and standard error are read concurrently by their own
  threads, and standard input is written by a third, so no full pipe can
  block Probe or the adapter.
- A line on standard output longer than `record_limit` bytes is a protocol
  error; Probe stops buffering it at the limit. Of standard error, Probe
  keeps the last `stderr_limit` bytes and discards the rest.
- The handshake, each response, and the exit after the end of input each
  have a timeout.
- The adapter runs in its own process container: a Windows job object, or
  a POSIX process group led by the adapter. When the session ends, Probe
  kills every process left in the container and confirms that none is left,
  see `Cleanup`. A POSIX descendant that leaves the process group, for
  example by starting its own session, escapes this cleanup.

`ResourceControls` can also limit the CPU time and memory of the adapter, see
`resources`. The limits are in effect before the adapter runs, and
`SessionOutcome.limit_events` lists those that the platform reported as
reached. Probe names a limit as the cause of a failure only with such an
event.
"""

from __future__ import annotations

import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import IO, Any

from .adapter import (
    PROTOCOL_VERSIONS,
    Handshake,
    ProtocolViolation,
    Response,
    ResponseStatus,
    Subject,
    encode,
    hello_record,
    parse_handshake,
    parse_response,
    read_record,
    request_record,
)
from .resources import (
    ControlUnavailable,
    ResourceControls,
    ResourceLimit,
    describe,
    rlimit_setup,
)

_POLL = 0.05
"""Seconds between checks whether the adapter has exited or reached a limit."""

_EXIT_GRACE = 0.5
"""Seconds to wait for output that an exited adapter left in a pipe."""

_CLEANUP = 5.0
"""Seconds to wait for a killed process tree, and for each stream thread."""

_CLEANUP_POLL = 0.01
"""Seconds between checks whether a killed process tree has ended."""

_CHUNK = 65536


@dataclass(frozen=True)
class AdapterCommand:
    """How to start an adapter: the same for every request.

    `environment` replaces Probe's environment when given; `None` passes
    Probe's environment unchanged. `working_directory` defaults to Probe's.
    """

    program: str
    arguments: tuple[str, ...] = ()
    environment: Mapping[str, str] | None = None
    working_directory: str | None = None


@dataclass(frozen=True, slots=True)
class ExecutionControls:
    """The timeouts, in seconds, and the stream bounds, in bytes, of a session."""

    handshake_timeout: float = 30.0
    response_timeout: float = 30.0
    exit_timeout: float = 10.0
    record_limit: int = 4 * 1024 * 1024
    stderr_limit: int = 64 * 1024

    def __post_init__(self) -> None:
        for name in ("handshake_timeout", "response_timeout", "exit_timeout", "record_limit", "stderr_limit"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
                raise ValueError(f"{name} must be a positive number")
        for name in ("record_limit", "stderr_limit"):
            if not isinstance(getattr(self, name), int):
                raise ValueError(f"{name} must be an integer")


class ExecutionStatus(StrEnum):
    """What happened to one subject, or to one check, in a session.

    `completed`, `unsupported`, and `bad-request` come from a valid
    response. For a check, `unsupported` and `not-applicable` also come
    from the support decision before its request. `protocol-error`,
    `crashed`, `timeout`, `resource-limit`, and `harness-error` are
    execution errors. `resource-limit` needs a limit event, so it occurs
    only in a session with resource controls. `not-run` marks a request
    that was not sent because the session failed or was terminated.
    """

    COMPLETED = "completed"
    UNSUPPORTED = "unsupported"
    NOT_APPLICABLE = "not-applicable"
    BAD_REQUEST = "bad-request"
    PROTOCOL_ERROR = "protocol-error"
    CRASHED = "crashed"
    TIMEOUT = "timeout"
    RESOURCE_LIMIT = "resource-limit"
    HARNESS_ERROR = "harness-error"
    NOT_RUN = "not-run"


class SessionStatus(StrEnum):
    """How a session ended.

    - `completed`: every planned request was answered, and the adapter
      exited with status 0 after the end of input.
    - `start-failed`: the adapter could not be started.
    - `handshake-failed`: no valid handshake, or one that the plan
      rejected, such as a declaration that cannot be applied. No request
      was sent.
    - `terminated`: a request ended in an execution error, and Probe
      terminated the adapter. Later requests were not sent.
    - `exit-failed`: after the end of input, the adapter wrote to standard
      output, did not exit in time, or exited with a nonzero status. The
      responses already received are kept.
    - `harness-error`: Probe itself failed during the session.
    """

    COMPLETED = "completed"
    START_FAILED = "start-failed"
    HANDSHAKE_FAILED = "handshake-failed"
    TERMINATED = "terminated"
    EXIT_FAILED = "exit-failed"
    HARNESS_ERROR = "harness-error"


class Cleanup(StrEnum):
    """Whether Probe confirmed that no process of a session is left.

    `confirmed` means that the job object has no active process, or that
    the process group has none apart from terminated ones that are not
    reaped yet. After `unconfirmed`, no other session may start.
    """

    CONFIRMED = "confirmed"
    UNCONFIRMED = "unconfirmed"


@dataclass(frozen=True, slots=True)
class StreamCapture:
    """The retained end of a stream that Probe does not parse.

    `data` holds the last bytes, at most the bound; `size` counts every
    byte that the stream carried, and `truncated` tells whether bytes were
    discarded.
    """

    data: bytes = b""
    size: int = 0
    truncated: bool = False

    @property
    def text(self) -> str:
        """The retained bytes, decoded as UTF-8 with replacement characters."""
        return self.data.decode("utf-8", errors="replace")


@dataclass(frozen=True, slots=True)
class SubjectOutcome:
    """What happened to one subject in a session.

    `request_id` is the opaque ID of the request, if one was sent or was
    being built when Probe failed, and `response` the valid response to it,
    if one was received. The status is never `not-applicable`.
    """

    status: ExecutionStatus
    request_id: str | None = None
    response: Response | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class SessionOutcome:
    """The outcome of one adapter session, without any judgment.

    `controls` and `containment` are the effective execution controls.
    `outcomes` follows the order of the planned subjects, and is empty when
    the session failed before the plan returned them. `exit_status` is the
    status with which the adapter exited by itself; it is `None` when the
    adapter did not start or Probe had to terminate it, which `terminated`
    records.

    `resources` are the resource controls of this session, and
    `limit_events` the limits that the platform reported as reached.
    `control_unavailable` tells that the adapter did not run because a limit
    could not be applied; the status is then `start-failed`. `cleanup` is
    `None` when no process started.

    `cancelled` tells that the caller interrupted the session; the status is
    then `harness-error`, and so is that of the outstanding request.
    """

    command: AdapterCommand
    controls: ExecutionControls
    containment: str
    offered_versions: tuple[int, ...]
    status: SessionStatus
    detail: str
    handshake: Handshake | None
    outcomes: tuple[SubjectOutcome, ...]
    exit_status: int | None
    terminated: bool
    stderr: StreamCapture
    resources: ResourceControls = ResourceControls()
    limit_events: tuple[ResourceLimit, ...] = ()
    control_unavailable: bool = False
    cleanup: Cleanup | None = None
    cancelled: bool = False


class HandshakeRejected(Exception):
    """Raised by a plan that cannot use a valid handshake.

    The session ends as `handshake-failed` with the message as its detail,
    and no request is sent.
    """


Plan = Callable[[Handshake], Sequence[Subject]]
"""Chooses the subjects to request, in order, from a valid handshake."""

CANCELLED = "the execution was cancelled"
"""The detail of a session, and of its outstanding request, that the caller interrupted."""


def never_cancelled() -> bool:
    return False


# Process containment ---------------------------------------------------------


class _Process:
    """An adapter process in its own container.

    `failure` is the error that stopped the enforcement of a limit while
    the adapter ran.
    """

    containment = "none"
    failure: Exception | None = None

    def __init__(self, command: AdapterCommand, creationflags: int = 0, **options: Any) -> None:
        environment = None if command.environment is None else dict(command.environment)
        self.popen = subprocess.Popen(
            [command.program, *command.arguments],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            env=environment,
            cwd=command.working_directory,
            shell=False,
            creationflags=creationflags,
            **options,
        )

    @property
    def streams(self) -> tuple[IO[bytes], IO[bytes], IO[bytes]]:
        popen = self.popen
        assert popen.stdin is not None and popen.stdout is not None and popen.stderr is not None
        return popen.stdin, popen.stdout, popen.stderr

    def poll(self) -> int | None:
        return self.popen.poll()

    def wait(self, timeout: float) -> int | None:
        try:
            return self.popen.wait(timeout)
        except subprocess.TimeoutExpired:
            return None

    def limit_exit(self, status: int | None) -> bool:
        """Whether an exit status comes from Probe, which terminated the adapter for a limit."""
        return False

    def stop_watching(self) -> None:
        """Stop the enforcement that Probe does itself, before `kill_tree`."""

    def limit_events(self, exit_status: int | None) -> tuple[ResourceLimit, ...]:
        """Return the limits that were reached, given the status with which the adapter exited by itself."""
        raise NotImplementedError

    def kill_tree(self) -> None:
        raise NotImplementedError

    def empty(self) -> bool:
        """Whether no running process is left in the container."""
        raise NotImplementedError

    def confirm(self, timeout: float) -> Cleanup:
        """Wait after `kill_tree` until the container is empty."""
        deadline = time.monotonic() + timeout
        self.wait(timeout)
        while not self.empty():
            if time.monotonic() >= deadline:
                return Cleanup.UNCONFIRMED
            time.sleep(_CLEANUP_POLL)
        return Cleanup.CONFIRMED

    def close(self) -> None:
        """Release the container after `kill_tree`."""


def _only_terminated(group: int) -> bool:
    """Whether Linux lists members of a process group, and all of them have terminated."""
    try:
        names = os.listdir("/proc")
    except OSError:
        return False
    members = 0
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat", "rb") as file:
                # The command name in parentheses can contain any byte. The
                # fields after it start with the state, field 3 of the file.
                fields = file.read().rpartition(b")")[2].split()
        except OSError:
            continue
        if int(fields[2]) != group:
            continue
        # A process whose main thread has ended is also shown as a zombie
        # while other threads, counted in field 20, still run.
        if fields[0] not in (b"Z", b"X") or int(fields[17]) > 1:
            return False
        members += 1
    # Without a member, the last one was reaped during the scan or is hidden.
    return members > 0


class _PosixProcess(_Process):
    """A POSIX process that leads a new session and process group.

    On Linux, it sets its own resource limits before it runs the adapter.
    """

    containment = "process-group"

    def __init__(self, command: AdapterCommand, resources: ResourceControls) -> None:
        self.cpu_limited = resources.effective(ResourceLimit.CPU_TIME) is not None
        setup = rlimit_setup(resources)
        try:
            super().__init__(command, start_new_session=True, preexec_fn=setup)
        except (subprocess.SubprocessError, RuntimeError) as error:
            if setup is None:
                raise
            raise ControlUnavailable(f"cannot set the resource limits of the adapter process: {error}") from None

    def limit_events(self, exit_status: int | None) -> tuple[ResourceLimit, ...]:
        # The signal alone decides. The CPU time that the kernel reports for
        # an ended process can be below the limit that ended it. A failed
        # allocation leaves no evidence.
        if self.cpu_limited and exit_status == -signal.SIGXCPU:
            return (ResourceLimit.CPU_TIME,)
        return ()

    def kill_tree(self) -> None:
        # The group ID is the adapter's process ID. Linux and macOS do not
        # reuse a process ID while a process group with that ID exists.
        try:
            os.killpg(self.popen.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def empty(self) -> bool:
        try:
            os.killpg(self.popen.pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        # The group exists, but its members can be terminated processes that
        # nobody has reaped. Elsewhere, wait until they are reaped.
        return sys.platform == "linux" and _only_terminated(self.popen.pid)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IoCounters(ctypes.Structure):
        _fields_ = [
            (name, ctypes.c_uint64)
            for name in ("Read", "Write", "Other", "ReadTransfer", "WriteTransfer", "OtherTransfer")
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class _BasicAccounting(ctypes.Structure):
        _fields_ = [
            ("TotalUserTime", ctypes.c_int64),
            ("TotalKernelTime", ctypes.c_int64),
            ("ThisPeriodTotalUserTime", ctypes.c_int64),
            ("ThisPeriodTotalKernelTime", ctypes.c_int64),
            ("TotalPageFaultCount", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    class _CompletionPort(ctypes.Structure):
        _fields_ = [("CompletionKey", ctypes.c_void_p), ("CompletionPort", wintypes.HANDLE)]

    class _ThreadEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ThreadID", wintypes.DWORD),
            ("th32OwnerProcessID", wintypes.DWORD),
            ("tpBasePri", wintypes.LONG),
            ("tpDeltaPri", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
        ]

    def _function(name: str, restype: Any, *argtypes: Any) -> Any:
        function = getattr(_kernel32, name)
        function.restype = restype
        function.argtypes = argtypes
        return function

    _CreateJobObjectW = _function("CreateJobObjectW", wintypes.HANDLE, wintypes.LPVOID, wintypes.LPCWSTR)
    _SetInformationJobObject = _function(
        "SetInformationJobObject", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD
    )
    _QueryInformationJobObject = _function(
        "QueryInformationJobObject",
        wintypes.BOOL,
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPVOID,
    )
    _CreateIoCompletionPort = _function(
        "CreateIoCompletionPort", wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.c_size_t, wintypes.DWORD
    )
    _GetQueuedCompletionStatus = _function(
        "GetQueuedCompletionStatus",
        wintypes.BOOL,
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.DWORD,
    )
    _AssignProcessToJobObject = _function("AssignProcessToJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE)
    _TerminateJobObject = _function("TerminateJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.UINT)
    _OpenProcess = _function("OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _OpenThread = _function("OpenThread", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _ResumeThread = _function("ResumeThread", wintypes.DWORD, wintypes.HANDLE)
    _CloseHandle = _function("CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    _CreateToolhelp32Snapshot = _function("CreateToolhelp32Snapshot", wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD)
    _Thread32First = _function("Thread32First", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
    _Thread32Next = _function("Thread32Next", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))

    _CREATE_SUSPENDED = 0x00000004
    _JOB_BASIC_ACCOUNTING = 1
    _JOB_COMPLETION_PORT = 7
    _JOB_EXTENDED_LIMITS = 9
    _JOB_LIMIT_MEMORY = 0x00000200
    _JOB_KILL_ON_CLOSE = 0x00002000
    _JOB_MESSAGE_MEMORY_LIMIT = 10
    _WAIT_TIMEOUT = 258
    _LIMIT_EXIT = 0xC0000044
    """The exit status of processes that Probe terminates for a limit, `STATUS_QUOTA_EXCEEDED`."""
    _PROCESS_SET_QUOTA = 0x0100
    _PROCESS_TERMINATE = 0x0001
    _THREAD_SUSPEND_RESUME = 0x0002
    _SNAP_THREAD = 0x00000004
    _INVALID_HANDLE = ctypes.c_void_p(-1).value

    def _check(result: Any, action: str) -> Any:
        if not result or result == _INVALID_HANDLE:
            raise ctypes.WinError(ctypes.get_last_error(), f"cannot {action}")
        return result

    def _resume(pid: int) -> None:
        """Resume the threads of a process that was created suspended."""
        snapshot = _check(_CreateToolhelp32Snapshot(_SNAP_THREAD, 0), "list threads")
        try:
            entry = _ThreadEntry()
            entry.dwSize = ctypes.sizeof(_ThreadEntry)
            found = _Thread32First(snapshot, ctypes.byref(entry))
            resumed = 0
            while found:
                if entry.th32OwnerProcessID == pid:
                    thread = _check(_OpenThread(_THREAD_SUSPEND_RESUME, False, entry.th32ThreadID), "open a thread")
                    try:
                        if _ResumeThread(thread) == 0xFFFFFFFF:
                            raise ctypes.WinError(ctypes.get_last_error(), "cannot resume a thread")
                    finally:
                        _CloseHandle(thread)
                    resumed += 1
                found = _Thread32Next(snapshot, ctypes.byref(entry))
            if resumed == 0:
                raise OSError("cannot find the thread of the adapter process")
        finally:
            _CloseHandle(snapshot)

    class _WindowsProcess(_Process):
        """A Windows process in a job object that kills its members when closed.

        The process starts suspended and runs only once it is in the job, so
        every descendant is created inside the job. A member cannot break
        away, because the job does not permit it.

        The job enforces the memory limit and reports it to a completion
        port. Its own CPU time limit takes effect seconds late, so a thread
        reads the accounting of the job and terminates it at the limit.
        """

        containment = "job-object"

        def __init__(self, command: AdapterCommand, resources: ResourceControls) -> None:
            self.cpu_limit = resources.effective(ResourceLimit.CPU_TIME)
            self.memory_limit = resources.effective(ResourceLimit.MEMORY)
            self.job: Any = None
            self.port: Any = None
            # The lock makes an event visible before the end of the adapter
            # that it caused: the watcher holds it while it terminates the job.
            self.lock = threading.Lock()
            self.events: set[ResourceLimit] = set()
            self.limited = False
            self.stopping = threading.Event()
            self.watcher: threading.Thread | None = None
            try:
                self._create_job()
            except BaseException as error:
                self.close()
                raise self._refusal(error, resources) from None
            try:
                super().__init__(command, creationflags=_CREATE_SUSPENDED)
            except BaseException:
                self.close()
                raise
            try:
                handle = _check(
                    _OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, self.popen.pid), "open the adapter"
                )
                try:
                    _check(_AssignProcessToJobObject(self.job, handle), "assign the adapter to the job object")
                finally:
                    _CloseHandle(handle)
                if resources.enforced:
                    watcher = threading.Thread(target=self._watch, name="adapter-limits", daemon=True)
                    watcher.start()
                    self.watcher = watcher
                _resume(self.popen.pid)
            except BaseException as error:
                self.popen.kill()
                self.popen.wait()
                for stream in self.streams:
                    stream.close()
                self.stop_watching()
                self.close()
                raise self._refusal(error, resources) from None

        @staticmethod
        def _refusal(error: BaseException, resources: ResourceControls) -> BaseException:
            """Return the error to raise when the adapter could not be put under its limits."""
            if resources.enforced and isinstance(error, (OSError, RuntimeError)):
                return ControlUnavailable(f"cannot apply the resource limits: {error}")
            return error

        def _create_job(self) -> None:
            self.job = _check(_CreateJobObjectW(None, None), "create a job object")
            limits = _ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = _JOB_KILL_ON_CLOSE
            if self.memory_limit is not None:
                # The watcher and the session read the port. With a concurrency
                # of 1, a read finds no message while the other thread still
                # runs, so the last read could miss an event.
                self.port = _check(
                    _CreateIoCompletionPort(_INVALID_HANDLE, None, 0, 2), "create the completion port of the job object"
                )
                port = _CompletionPort(None, self.port)
                self._set(_JOB_COMPLETION_PORT, port, "connect the job object to its completion port")
                limits.BasicLimitInformation.LimitFlags |= _JOB_LIMIT_MEMORY
                limits.JobMemoryLimit = self.memory_limit
            self._set(_JOB_EXTENDED_LIMITS, limits, "configure the job object")

        def _set(self, kind: int, information: ctypes.Structure, action: str) -> None:
            size = ctypes.sizeof(information)
            _check(_SetInformationJobObject(self.job, kind, ctypes.byref(information), size), action)

        def _accounting(self) -> _BasicAccounting:
            accounting = _BasicAccounting()
            size = ctypes.sizeof(accounting)
            _check(
                _QueryInformationJobObject(self.job, _JOB_BASIC_ACCOUNTING, ctypes.byref(accounting), size, None),
                "read the accounting of the job object",
            )
            return accounting

        # Limits. The caller of these methods holds the lock.

        def _read_messages(self) -> None:
            """Empty the completion port, which also reports each process of the job."""
            message, key, value = wintypes.DWORD(), ctypes.c_size_t(), ctypes.c_void_p()
            while _GetQueuedCompletionStatus(
                self.port, ctypes.byref(message), ctypes.byref(key), ctypes.byref(value), 0
            ):
                if message.value == _JOB_MESSAGE_MEMORY_LIMIT:
                    self.events.add(ResourceLimit.MEMORY)
            error = ctypes.get_last_error()
            if error != _WAIT_TIMEOUT:
                raise ctypes.WinError(error, "cannot read the messages of the job object")

        def _enforce(self) -> None:
            if self.memory_limit is not None:
                self._read_messages()
            if self.cpu_limit is not None and not self.limited:
                accounting = self._accounting()
                # The accounting counts units of 100 ns.
                if accounting.TotalUserTime + accounting.TotalKernelTime >= self.cpu_limit * 10_000:
                    self._terminate()
                    self.events.add(ResourceLimit.CPU_TIME)

        def _terminate(self) -> None:
            _check(_TerminateJobObject(self.job, _LIMIT_EXIT), "terminate the job object")
            self.limited = True

        def _watch(self) -> None:
            while not self.stopping.wait(_POLL):
                with self.lock:
                    try:
                        self._enforce()
                    except Exception as error:
                        # The adapter must not go on without its limits,
                        # whatever stopped this thread.
                        self.failure = error
                        self.limited = bool(_TerminateJobObject(self.job, _LIMIT_EXIT))
                        return

        def stop_watching(self) -> None:
            if self.watcher is not None:
                self.stopping.set()
                self.watcher.join()

        def limit_exit(self, status: int | None) -> bool:
            with self.lock:
                return self.limited and status == _LIMIT_EXIT

        def limit_events(self, exit_status: int | None) -> tuple[ResourceLimit, ...]:
            with self.lock:
                if self.port is not None and self.failure is None:
                    try:
                        self._read_messages()
                    except OSError as error:
                        self.failure = error
                return tuple(limit for limit in ResourceLimit if limit in self.events)

        # Cleanup

        def kill_tree(self) -> None:
            if self.job is not None:
                _TerminateJobObject(self.job, 1)

        def empty(self) -> bool:
            try:
                return self._accounting().ActiveProcesses == 0
            except OSError:
                return False

        def close(self) -> None:
            for handle in (self.job, self.port):
                if handle is not None:
                    _CloseHandle(handle)
            self.job = self.port = None


def _start(command: AdapterCommand, resources: ResourceControls) -> _Process:
    if sys.platform == "win32":
        return _WindowsProcess(command, resources)
    return _PosixProcess(command, resources)


def containment() -> str:
    """Return the name of the process container that this platform uses."""
    return "job-object" if sys.platform == "win32" else "process-group"


# Streams ---------------------------------------------------------------------


class _StdoutReader(threading.Thread):
    """Splits standard output into lines no longer than the record limit.

    Puts `("line", bytes)`, `("overlong", None)`, `("partial", None)` for
    bytes after the last line feed, and finally `("eof", None)` on the
    event queue.
    """

    def __init__(self, stream: IO[bytes], limit: int, events: queue.Queue[tuple[str, Any]]) -> None:
        super().__init__(name="adapter-stdout", daemon=True)
        self.stream = stream
        self.limit = limit
        self.events = events

    def run(self) -> None:
        buffer = bytearray()
        discarding = False
        while True:
            try:
                chunk = self.stream.read(_CHUNK)
            except (OSError, ValueError):
                chunk = b""
            if not chunk:
                break
            start = 0
            while start <= len(chunk):
                end = chunk.find(b"\n", start)
                piece = chunk[start:] if end < 0 else chunk[start:end]
                if not discarding:
                    buffer += piece
                    if len(buffer) > self.limit:
                        self.events.put(("overlong", None))
                        buffer.clear()
                        discarding = True
                    elif end >= 0:
                        self.events.put(("line", bytes(buffer)))
                        buffer.clear()
                if end < 0:
                    break
                discarding = False
                start = end + 1
        if buffer:
            self.events.put(("partial", None))
        self.events.put(("eof", None))


class _TailReader(threading.Thread):
    """Drains a stream and keeps its last bytes."""

    def __init__(self, stream: IO[bytes], limit: int) -> None:
        super().__init__(name="adapter-stderr", daemon=True)
        self.stream = stream
        self.limit = limit
        self.lock = threading.Lock()
        self.tail = bytearray()
        self.size = 0

    def run(self) -> None:
        while True:
            try:
                chunk = self.stream.read(_CHUNK)
            except (OSError, ValueError):
                return
            if not chunk:
                return
            with self.lock:
                self.size += len(chunk)
                self.tail += chunk
                if len(self.tail) > self.limit:
                    del self.tail[: len(self.tail) - self.limit]

    def capture(self) -> StreamCapture:
        with self.lock:
            return StreamCapture(bytes(self.tail), self.size, self.size > len(self.tail))


class _Writer(threading.Thread):
    """Writes records to standard input, so that a full pipe never blocks Probe.

    Once a write fails, every record that is not written puts
    `("write-error", message)` on the event queue.
    """

    def __init__(self, stream: IO[bytes], events: queue.Queue[tuple[str, Any]]) -> None:
        super().__init__(name="adapter-stdin", daemon=True)
        self.stream = stream
        self.events = events
        self.pending: queue.Queue[bytes | None] = queue.Queue()

    def send(self, data: bytes) -> None:
        self.pending.put(data)

    def finish(self) -> None:
        """Close standard input after the records already sent."""
        self.pending.put(None)

    def run(self) -> None:
        failure: str | None = None
        try:
            while True:
                data = self.pending.get()
                if data is None:
                    return
                if failure is None:
                    try:
                        view = memoryview(data)
                        while view:
                            written = self.stream.write(view)
                            view = view[written or 0 :]
                        self.stream.flush()
                        continue
                    except (OSError, ValueError) as error:
                        failure = str(error) or type(error).__name__
                self.events.put(("write-error", failure))
        finally:
            try:
                self.stream.close()
            except (OSError, ValueError):
                pass


# Session ---------------------------------------------------------------------


class _Failure(Exception):
    """Ends the session with a status and marks the outstanding request.

    `ended` tells that the adapter exited or closed standard output, so
    that a limit event can explain the failure.
    """

    def __init__(
        self, session: SessionStatus, detail: str, request: ExecutionStatus | None = None, *, ended: bool = False
    ) -> None:
        super().__init__(detail)
        self.session = session
        self.detail = detail
        self.request = request
        self.ended = ended


def _seconds(value: float) -> str:
    return f"{value:g} s"


class _Session:
    def __init__(
        self,
        command: AdapterCommand,
        plan: Plan,
        controls: ExecutionControls,
        resources: ResourceControls,
        cancelled: Callable[[], bool],
    ) -> None:
        self.command = command
        self.cancelled = cancelled
        self.interrupted = False
        self.plan = plan
        self.controls = controls
        self.resources = resources
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.outcomes: list[SubjectOutcome | None] = []
        self.handshake: Handshake | None = None
        self.process: _Process | None = None
        self.stderr: _TailReader | None = None
        self.limit_events: tuple[ResourceLimit, ...] = ()
        self.cleanup: Cleanup | None = None

    # Results

    def _result(
        self,
        status: SessionStatus,
        detail: str,
        exit_status: int | None = None,
        terminated: bool = False,
        control_unavailable: bool = False,
    ) -> SessionOutcome:
        not_run = SubjectOutcome(ExecutionStatus.NOT_RUN, detail=detail)
        return SessionOutcome(
            command=self.command,
            controls=self.controls,
            containment=containment(),
            offered_versions=PROTOCOL_VERSIONS,
            status=status,
            detail=detail,
            handshake=self.handshake,
            outcomes=tuple(outcome or not_run for outcome in self.outcomes),
            exit_status=exit_status,
            terminated=terminated,
            stderr=self.stderr.capture() if self.stderr is not None else StreamCapture(),
            resources=self.resources,
            limit_events=self.limit_events,
            control_unavailable=control_unavailable,
            cleanup=self.cleanup,
            cancelled=self.interrupted,
        )

    def _interrupt(self) -> _Failure:
        self.interrupted = True
        return _Failure(SessionStatus.HARNESS_ERROR, CANCELLED, ExecutionStatus.HARNESS_ERROR)

    def _reached(self, detail: str) -> str:
        """Put the limits that were reached before the description of an adapter that ended."""
        limits = [
            describe(limit, value)
            for limit in self.limit_events
            if (value := self.resources.effective(limit)) is not None
        ]
        if not limits:
            return detail
        return f"{' and '.join(limits)} {'was' if len(limits) == 1 else 'were'} reached: {detail}"

    # Waiting for standard output

    def _exited(self, status: int) -> str:
        assert self.process is not None
        if self.process.limit_exit(status):
            return "was terminated by Probe"
        return f"exited with status {status}"

    def _closed(self, what: str) -> str:
        """Describe an adapter that closed standard output, with its exit status if it exits."""
        assert self.process is not None
        status = self.process.wait(_EXIT_GRACE)
        return what if status is None else f"{what} and {self._exited(status)}"

    def _next(self, timeout: float, *, writing: bool = True) -> tuple[str, Any]:
        """Return the next event of standard output, or `exited`, `write-error`, or `timeout`.

        An adapter that has exited but whose standard output stays open,
        because a descendant holds it, is reported as exited once the
        output it left in the pipe has been read. A failed write to
        standard input is reported only if the adapter neither exits nor
        writes within the same grace period, so that a crash is reported as
        a crash. With `writing` false, after the end of input, write
        failures are ignored.

        Raises `_Failure` when the caller cancels the session. An event that
        the adapter caused before is still returned, so that no response
        that Probe already has is lost.
        """
        assert self.process is not None
        deadline = time.monotonic() + timeout
        exited_at: float | None = None
        write_error: tuple[float, str] | None = None
        while True:
            if self.cancelled():
                try:
                    event = self.events.get_nowait()
                except queue.Empty:
                    raise self._interrupt() from None
                if event[0] == "write-error":
                    raise self._interrupt()
                return event
            now = time.monotonic()
            if exited_at is None and self.process.poll() is not None:
                exited_at = now
            if exited_at is not None and now - exited_at >= _EXIT_GRACE:
                return ("exited", None)
            if exited_at is None and write_error is not None and now - write_error[0] >= _EXIT_GRACE:
                return ("write-error", write_error[1])
            if now >= deadline:
                if exited_at is not None:
                    return ("exited", None)
                if write_error is not None:
                    return ("write-error", write_error[1])
                return ("timeout", None)
            try:
                event = self.events.get(timeout=min(deadline - now, _POLL))
            except queue.Empty:
                continue
            if event[0] != "write-error":
                return event
            if writing and write_error is None:
                write_error = (now, event[1])

    # Phases

    def _handshake(self, writer: _Writer) -> Handshake:
        writer.send(encode(hello_record()))
        timeout = self.controls.handshake_timeout
        kind, value = self._next(timeout)
        failed = SessionStatus.HANDSHAKE_FAILED
        if kind == "line":
            try:
                return parse_handshake(read_record(value), PROTOCOL_VERSIONS)
            except ProtocolViolation as error:
                raise _Failure(failed, error.message) from None
        if kind == "overlong":
            raise _Failure(failed, f"the handshake exceeds the record limit of {self.controls.record_limit} bytes")
        if kind == "timeout":
            raise _Failure(failed, f"no handshake within {_seconds(timeout)}")
        if kind == "write-error":
            raise _Failure(failed, f"cannot write hello to the adapter's standard input ({value})")
        detail = self._closed("the adapter closed standard output") + " before the handshake"
        raise _Failure(failed, detail, ended=True)

    def _plan(self, handshake: Handshake) -> tuple[Subject, ...]:
        try:
            subjects = tuple(self.plan(handshake))
        except HandshakeRejected as error:
            raise _Failure(SessionStatus.HANDSHAKE_FAILED, str(error)) from None
        self.outcomes = [None] * len(subjects)
        return subjects

    def _request(self, writer: _Writer, handshake: Handshake, subject: Subject, request_id: str) -> Response:
        writer.send(encode(request_record(request_id, subject)))
        timeout = self.controls.response_timeout
        kind, value = self._next(timeout)
        terminated = SessionStatus.TERMINATED
        if kind == "line":
            try:
                return parse_response(read_record(value), request_id, handshake)
            except ProtocolViolation as error:
                raise _Failure(terminated, error.message, ExecutionStatus.PROTOCOL_ERROR) from None
        if kind == "overlong":
            limit = self.controls.record_limit
            raise _Failure(
                terminated, f"a line exceeds the record limit of {limit} bytes", ExecutionStatus.PROTOCOL_ERROR
            )
        if kind == "timeout":
            raise _Failure(terminated, f"no response within {_seconds(timeout)}", ExecutionStatus.TIMEOUT)
        if kind == "write-error":
            raise _Failure(
                terminated,
                f"cannot write the request to the adapter's standard input ({value})",
                ExecutionStatus.PROTOCOL_ERROR,
            )
        if kind == "partial":
            detail = self._closed("the adapter closed standard output inside a record")
        elif kind == "eof":
            detail = self._closed("the adapter closed standard output")
        else:
            assert self.process is not None
            status = self.process.poll()
            assert status is not None
            detail = f"the adapter {self._exited(status)}"
        raise _Failure(terminated, detail, ExecutionStatus.CRASHED, ended=True)

    def _finish(self, writer: _Writer) -> None:
        assert self.process is not None
        writer.finish()
        timeout = self.controls.exit_timeout
        deadline = time.monotonic() + timeout
        kind, _ = self._next(timeout, writing=False)
        failed = SessionStatus.EXIT_FAILED
        if kind in ("line", "overlong", "partial"):
            raise _Failure(failed, "the adapter wrote to standard output after the end of input")
        status: int | None = None
        if kind == "eof":
            while (left := deadline - time.monotonic()) > 0 and status is None:
                if self.cancelled():
                    raise self._interrupt()
                status = self.process.wait(min(left, _POLL))
            if status is None:
                status = self.process.poll()
        elif kind == "exited":
            status = self.process.poll()
        if status is None:
            raise _Failure(failed, f"the adapter did not exit within {_seconds(timeout)} after the end of input")
        if status != 0:
            raise _Failure(failed, f"the adapter {self._exited(status)} after the end of input", ended=True)

    def run(self) -> SessionOutcome:
        refusal = self.resources.refusal
        if refusal:
            return self._result(
                SessionStatus.START_FAILED, f"cannot start the adapter: {refusal}", control_unavailable=True
            )
        try:
            self.process = _start(self.command, self.resources)
        except ControlUnavailable as error:
            self.resources = self.resources.not_applied(str(error))
            return self._result(
                SessionStatus.START_FAILED, f"cannot start the adapter: {error}", control_unavailable=True
            )
        except (OSError, ValueError) as error:
            return self._result(SessionStatus.START_FAILED, f"cannot start the adapter: {error}")

        process = self.process
        stdin, stdout, stderr = process.streams
        writer = _Writer(stdin, self.events)
        self.stderr = _TailReader(stderr, self.controls.stderr_limit)
        threads: tuple[threading.Thread, ...] = (
            writer,
            _StdoutReader(stdout, self.controls.record_limit, self.events),
            self.stderr,
        )
        outstanding: tuple[int, str] | None = None
        failure: _Failure | None = None
        try:
            for thread in threads:
                thread.start()
            handshake = self.handshake = self._handshake(writer)
            for index, subject in enumerate(self._plan(handshake)):
                if self.cancelled():
                    raise self._interrupt()
                outstanding = (index, str(index + 1))
                response = self._request(writer, handshake, subject, outstanding[1])
                self.outcomes[index] = SubjectOutcome(
                    _RESPONSE_STATUS[response.status], outstanding[1], response, response.detail or ""
                )
                outstanding = None
            self._finish(writer)
        except _Failure as error:
            failure = error
        except Exception as error:  # A defect in Probe or the plan must not leave the adapter running.
            failure = self._defect(error)
        finally:
            process.stop_watching()
            exit_status = process.poll()
            if process.limit_exit(exit_status):
                exit_status = None
            process.kill_tree()
            self.cleanup = process.confirm(_CLEANUP)
            self.limit_events = process.limit_events(exit_status)
            writer.finish()
            for thread in threads:
                # When the system has no thread left, some did not start.
                if thread.ident is not None:
                    thread.join(_CLEANUP)
            # A stream that a surviving descendant still holds stays open
            # with its daemon thread, so that no thread reads a closed file.
            for thread, stream in zip(threads[1:], (stdout, stderr)):
                if not thread.is_alive():
                    stream.close()
            process.close()
        if process.failure is not None:
            failure = self._defect(process.failure)
        status, detail = SessionStatus.COMPLETED, ""
        if failure is not None:
            status, detail = failure.session, failure.detail
            request = failure.request
            if failure.ended and self.limit_events:
                detail = self._reached(detail)
                if request is not None:
                    request = ExecutionStatus.RESOURCE_LIMIT
            if request is not None and outstanding is not None:
                index, request_id = outstanding
                self.outcomes[index] = SubjectOutcome(request, request_id, detail=detail)
                if request is not ExecutionStatus.HARNESS_ERROR:
                    detail = f"request {request_id} ended in {request}: {detail}"
        return self._result(status, detail, exit_status, terminated=exit_status is None)

    @staticmethod
    def _defect(error: Exception) -> _Failure:
        detail = f"Probe failed during the session: {error!r}"
        return _Failure(SessionStatus.HARNESS_ERROR, detail, ExecutionStatus.HARNESS_ERROR)


_RESPONSE_STATUS = {
    ResponseStatus.COMPLETED: ExecutionStatus.COMPLETED,
    ResponseStatus.UNSUPPORTED: ExecutionStatus.UNSUPPORTED,
    ResponseStatus.BAD_REQUEST: ExecutionStatus.BAD_REQUEST,
}


def run_session(
    command: AdapterCommand,
    plan: Plan,
    controls: ExecutionControls | None = None,
    resources: ResourceControls | None = None,
    cancelled: Callable[[], bool] = never_cancelled,
) -> SessionOutcome:
    """Run the planned subjects in one session of an adapter.

    Calls `plan` once, after a valid handshake, and sends one request for
    each subject that it returns, in order, with the IDs `1`, `2`, and so
    on. A plan that raises `HandshakeRejected` ends the session as
    `handshake-failed`, and any other exception as `harness-error`; both
    send no request and clean up the adapter. The plan is not called when
    the start or the handshake fails.

    `resources` are the limits that `resolve_limits` decided. Without them,
    the adapter has none. If a required one is unavailable, or one could not
    be applied to the process, the adapter does not run, and the outcome is
    `start-failed` with `control_unavailable`.

    The session polls `cancelled`. Once it returns true, Probe sends no other
    request, ends the process tree as after every session, and returns an
    outcome with `cancelled` unless the session had already ended. A response
    that Probe has received is kept.

    Before starting another session, a caller must check that `cleanup` is
    not `unconfirmed`.

    This function makes no conformance decision: the caller decides whether
    a subject may be sent and what its outcome means.
    """
    return _Session(
        command, plan, controls or ExecutionControls(), resources or ResourceControls(), cancelled
    ).run()

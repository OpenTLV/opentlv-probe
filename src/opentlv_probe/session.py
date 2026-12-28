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
  kills every process left in the container, so no descendant outlives it.
  A POSIX descendant that leaves the process group, for example by starting
  its own session, escapes this cleanup.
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

_POLL = 0.05
"""Seconds between checks whether the adapter has exited."""

_EXIT_GRACE = 0.5
"""Seconds to wait for output that an exited adapter left in a pipe."""

_CLEANUP = 5.0
"""Seconds to wait for a killed process tree and the stream threads."""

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
    `crashed`, `timeout`, and `harness-error` are execution errors.
    `not-run` marks a request that was not sent because the session failed
    or was terminated.
    """

    COMPLETED = "completed"
    UNSUPPORTED = "unsupported"
    NOT_APPLICABLE = "not-applicable"
    BAD_REQUEST = "bad-request"
    PROTOCOL_ERROR = "protocol-error"
    CRASHED = "crashed"
    TIMEOUT = "timeout"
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


class HandshakeRejected(Exception):
    """Raised by a plan that cannot use a valid handshake.

    The session ends as `handshake-failed` with the message as its detail,
    and no request is sent.
    """


Plan = Callable[[Handshake], Sequence[Subject]]
"""Chooses the subjects to request, in order, from a valid handshake."""


# Process containment ---------------------------------------------------------


class _Process:
    """An adapter process in its own container."""

    containment = "none"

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

    def kill_tree(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        """Release the container after `kill_tree`."""


class _PosixProcess(_Process):
    """A POSIX process that leads a new session and process group."""

    containment = "process-group"

    def __init__(self, command: AdapterCommand) -> None:
        super().__init__(command, start_new_session=True)

    def kill_tree(self) -> None:
        # The group ID is the adapter's process ID. Linux and macOS do not
        # reuse a process ID while a process group with that ID exists.
        try:
            os.killpg(self.popen.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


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
    _JOB_EXTENDED_LIMITS = 9
    _JOB_KILL_ON_CLOSE = 0x00002000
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
        """

        containment = "job-object"

        def __init__(self, command: AdapterCommand) -> None:
            self.job = _check(_CreateJobObjectW(None, None), "create a job object")
            try:
                limits = _ExtendedLimits()
                limits.BasicLimitInformation.LimitFlags = _JOB_KILL_ON_CLOSE
                _check(
                    _SetInformationJobObject(
                        self.job, _JOB_EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
                    ),
                    "configure the job object",
                )
                super().__init__(command, creationflags=_CREATE_SUSPENDED)
            except BaseException:
                _CloseHandle(self.job)
                raise
            try:
                handle = _check(
                    _OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, self.popen.pid), "open the adapter"
                )
                try:
                    _check(_AssignProcessToJobObject(self.job, handle), "assign the adapter to the job object")
                finally:
                    _CloseHandle(handle)
                _resume(self.popen.pid)
            except BaseException:
                self.popen.kill()
                self.popen.wait()
                self.close()
                raise

        def kill_tree(self) -> None:
            if self.job is not None:
                _TerminateJobObject(self.job, 1)

        def close(self) -> None:
            if self.job is not None:
                _CloseHandle(self.job)
                self.job = None


def _start(command: AdapterCommand) -> _Process:
    if sys.platform == "win32":
        return _WindowsProcess(command)
    return _PosixProcess(command)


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
    """Ends the session with a status and marks the outstanding request."""

    def __init__(self, session: SessionStatus, detail: str, request: ExecutionStatus | None = None) -> None:
        super().__init__(detail)
        self.session = session
        self.detail = detail
        self.request = request


def _seconds(value: float) -> str:
    return f"{value:g} s"


class _Session:
    def __init__(self, command: AdapterCommand, plan: Plan, controls: ExecutionControls) -> None:
        self.command = command
        self.plan = plan
        self.controls = controls
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.outcomes: list[SubjectOutcome | None] = []
        self.handshake: Handshake | None = None
        self.process: _Process | None = None
        self.stderr: _TailReader | None = None

    # Results

    def _result(
        self, status: SessionStatus, detail: str, exit_status: int | None = None, terminated: bool = False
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
        )

    # Waiting for standard output

    def _closed(self, what: str) -> str:
        """Describe an adapter that closed standard output, with its exit status if it exits."""
        assert self.process is not None
        status = self.process.wait(_EXIT_GRACE)
        return what if status is None else f"{what} and exited with status {status}"

    def _next(self, timeout: float, *, writing: bool = True) -> tuple[str, Any]:
        """Return the next event of standard output, or `exited`, `write-error`, or `timeout`.

        An adapter that has exited but whose standard output stays open,
        because a descendant holds it, is reported as exited once the
        output it left in the pipe has been read. A failed write to
        standard input is reported only if the adapter neither exits nor
        writes within the same grace period, so that a crash is reported as
        a crash. With `writing` false, after the end of input, write
        failures are ignored.
        """
        assert self.process is not None
        deadline = time.monotonic() + timeout
        exited_at: float | None = None
        write_error: tuple[float, str] | None = None
        while True:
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
        raise _Failure(failed, self._closed("the adapter closed standard output") + " before the handshake")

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
            detail = f"the adapter exited with status {self.process.poll()}"
        raise _Failure(terminated, detail, ExecutionStatus.CRASHED)

    def _finish(self, writer: _Writer) -> tuple[SessionStatus, str]:
        assert self.process is not None
        writer.finish()
        timeout = self.controls.exit_timeout
        deadline = time.monotonic() + timeout
        kind, _ = self._next(timeout, writing=False)
        if kind in ("line", "overlong", "partial"):
            return SessionStatus.EXIT_FAILED, "the adapter wrote to standard output after the end of input"
        status: int | None = None
        if kind == "eof":
            status = self.process.wait(max(deadline - time.monotonic(), 0.0))
        elif kind == "exited":
            status = self.process.poll()
        if status is None:
            return SessionStatus.EXIT_FAILED, f"the adapter did not exit within {_seconds(timeout)} after the end of input"
        if status != 0:
            return SessionStatus.EXIT_FAILED, f"the adapter exited with status {status} after the end of input"
        return SessionStatus.COMPLETED, ""

    def run(self) -> SessionOutcome:
        try:
            self.process = _start(self.command)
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
        try:
            for thread in threads:
                thread.start()
            handshake = self.handshake = self._handshake(writer)
            for index, subject in enumerate(self._plan(handshake)):
                outstanding = (index, str(index + 1))
                response = self._request(writer, handshake, subject, outstanding[1])
                self.outcomes[index] = SubjectOutcome(
                    _RESPONSE_STATUS[response.status], outstanding[1], response, response.detail or ""
                )
                outstanding = None
            status, detail = self._finish(writer)
        except _Failure as failure:
            status, detail = failure.session, failure.detail
            if failure.request is not None and outstanding is not None:
                index, request_id = outstanding
                self.outcomes[index] = SubjectOutcome(failure.request, request_id, detail=failure.detail)
                detail = f"request {request_id} ended in {failure.request}: {failure.detail}"
        except Exception as error:  # A defect in Probe or the plan must not leave the adapter running.
            status, detail = SessionStatus.HARNESS_ERROR, f"Probe failed during the session: {error!r}"
            if outstanding is not None:
                index, request_id = outstanding
                self.outcomes[index] = SubjectOutcome(ExecutionStatus.HARNESS_ERROR, request_id, detail=detail)
        finally:
            exit_status = process.poll()
            process.kill_tree()
            process.wait(_CLEANUP)
            writer.finish()
            for thread in threads:
                thread.join(_CLEANUP)
            # A stream that a surviving descendant still holds stays open
            # with its daemon thread, so that no thread reads a closed file.
            for thread, stream in zip(threads[1:], (stdout, stderr)):
                if not thread.is_alive():
                    stream.close()
            process.close()
        return self._result(status, detail, exit_status, terminated=exit_status is None)


_RESPONSE_STATUS = {
    ResponseStatus.COMPLETED: ExecutionStatus.COMPLETED,
    ResponseStatus.UNSUPPORTED: ExecutionStatus.UNSUPPORTED,
    ResponseStatus.BAD_REQUEST: ExecutionStatus.BAD_REQUEST,
}


def run_session(command: AdapterCommand, plan: Plan, controls: ExecutionControls | None = None) -> SessionOutcome:
    """Run the planned subjects in one session of an adapter.

    Calls `plan` once, after a valid handshake, and sends one request for
    each subject that it returns, in order, with the IDs `1`, `2`, and so
    on. A plan that raises `HandshakeRejected` ends the session as
    `handshake-failed`, and any other exception as `harness-error`; both
    send no request and clean up the adapter. The plan is not called when
    the start or the handshake fails.

    This function makes no conformance decision: the caller decides whether
    a subject may be sent and what its outcome means.
    """
    return _Session(command, plan, controls or ExecutionControls()).run()

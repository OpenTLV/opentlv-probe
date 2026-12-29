<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Adapter isolation, continuation, and resource limits

This document specifies how Probe can run the checks of one test execution in
more than one adapter process, continue after a failed process, and limit the
CPU time and memory of an adapter ([#85], part of [#52]).

The [options](#options) of `run` and the experimental Python API request them
([#88]), and [usage](#usage) shows how to choose. The [resource
limits](#resource-limits) and the [cleanup](#cleanup) of a session come from
[#86], and the [modes](#modes), the [transitions](#transitions), and the [session
evidence](#session-evidence) in report version 4 from [#87]. `validate` and
`inspect` read version 4, and [`replay` and `compare`](#replay-and-comparison)
refuse it. Without these options, Probe runs one session as before, and its
reports and exit codes do not change.

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Terms](#terms)
- [Principles](#principles)
- [Modes](#modes)
- [Eligibility](#eligibility)
- [Transitions](#transitions)
- [Equal handshakes](#equal-handshakes)
- [Cleanup](#cleanup)
- [Accounting for checks](#accounting-for-checks)
- [Resource limits](#resource-limits)
- [Limit events](#limit-events)
- [Results](#results)
- [Session evidence](#session-evidence)
- [Replay and comparison](#replay-and-comparison)
- [Options](#options)
- [Usage](#usage)
- [Implementation](#implementation)
- [Examples](#examples)
- [Compatibility](#compatibility)

## Terms

| Term | Meaning |
| --- | --- |
| Session | The life of one adapter process, as the [adapter protocol](adapter-protocol.md#session) defines it |
| Isolation | A fresh session for each check, planned from the start |
| Continuation | A fresh session for the unsent checks after a session failed |
| Restart | One use of continuation. The restart budget is the highest number of restarts in a test execution |
| Unsent check | An applicable check whose request Probe has not begun to send in any session |
| Reference handshake | The first valid handshake of the test execution. Only the first session can give it |

## Principles

- **Opt-in.** A fresh process loses the state of the previous one. Probe must
  not change the session boundaries unless the user asks for it.
- **No retries.** Probe sends each check at most once in a test execution. A
  failed check stays failed, whatever the later sessions show.
- **One subject.** All sessions run the same command with the same controls
  and must declare the same handshake.
- **Known, or stated as unknown.** Probe reports a limit as enforced only where
  the platform enforces it, and names a limit as the cause of a failure only
  with evidence.
- **Sequential.** At most one session runs at a time.

Isolation is not a sandbox. It does not reset files, network services, or
other state outside of the process, and it does not protect the machine from a
hostile adapter.

## Modes

Two independent settings decide the session boundaries:

| Isolation | Restart budget | Behavior |
| --- | --- | --- |
| `none` | 0 | The default: one session for all checks, which ends at the first failure |
| `none` | 1 or more | Continuation: one session for all checks. After a failure, a fresh session gets the unsent checks |
| `check` | 0 | Isolation: a session for each applicable check. The test execution stops at the first failed session |
| `check` | 1 or more | Both: a session for each applicable check, also after failed sessions within the budget |

- With isolation, the next session after a completed one is planned and uses no
  restart. Only a session that follows a failed one does.
- The budget is an integer from 0 to 2^53 - 1. It applies to the whole test
  execution, and no value means "unlimited". Every restart follows a session
  that sent at least one check, so there are never more sessions than
  applicable checks, or one when there are none.
- The checks keep their order, by check ID, in every mode.

## Eligibility

Isolation and continuation are only for checks that do not depend on each
other. The [adapter protocol](adapter-protocol.md#process-and-streams) requires
this of every adapter, but Probe cannot verify it. By choosing either, the user
states that it holds. When results may depend on earlier requests, for example
while investigating such a dependency, use the default.

A check may be sent in a later session only when all of these hold:

1. It passed the [pre-launch safeguards](execution-boundary.md#pre-launch-safeguards),
   which run once for the whole selection before the first session.
2. The reference handshake makes it applicable. Probe decides the support of
   every check once, from that handshake.
3. It is unsent. A check whose request was being written when the session
   failed counts as sent, because the adapter may have read it.

## Transitions

After each session, and after its [cleanup](#cleanup), the first row that
applies decides what follows:

| Condition | What follows |
| --- | --- |
| A required limit could not be applied to the process | Stop: `control-unavailable` |
| The session is a `harness-error` | Stop: `harness-error` |
| The handshake is valid, but [not equal](#equal-handshakes) to the reference | Stop: `handshake-changed` |
| The first session is `start-failed` or `handshake-failed` | Stop: `setup-failed` |
| A later session is `start-failed` or `handshake-failed` | Stop: `restart-failed` |
| No check is unsent | Stop: `finished` |
| The cleanup is not confirmed | Stop: `cleanup-failed` |
| The session is `terminated` or `exit-failed`, and the budget is used up | Stop: `budget-exhausted` |
| The session is `terminated` or `exit-failed` | Use one restart and start a session |
| The session is `completed`, which leaves unsent checks only with isolation | Start the next planned session |

- `control-unavailable` can also be decided [before the first
  session](#unavailable-limits).
- A failed setup is not repeated, whatever is left of the budget: nothing was
  sent, so another attempt would be a retry.
- `finished` says only that every applicable check was sent. The last session can
  still have failed, or its cleanup can be unconfirmed. Both make the
  [CI result](#results) a failure.
- `cleanup-failed` says that an unconfirmed cleanup prevented another session.
- A `bad-request` response is an error of its check, but not of the session. It
  uses no restart.
- An `exit-failed` session keeps its responses. With isolation, it uses a
  restart, because the adapter did not end properly.
- A Probe defect stops the execution, because later evidence would not be
  trustworthy.

## Equal handshakes

The handshake of a later session must equal the reference handshake. Probe
compares the whole records, including the protocol version, both identities with
their revisions, the declared support with its capabilities, and the limits, by
canonical JSON:

- The order of object members and the layout carry no meaning.
- The order of array items does. An adapter must therefore write its lists in a
  fixed order.
- A member on one side only is a difference.

The comparison knows no member by name, so it also holds for later versions of
the protocol. Probe compares before it sends a request. A session with another
handshake has the status `handshake-failed` and no request, and its handshake is
kept as evidence.

Equal handshakes do not prove that the same binary ran. The adapter declares its
identity itself.

## Cleanup

Probe ends the process tree of every session as the
[adapter protocol](adapter-protocol.md#probes-execution-controls) describes,
also after a completed session. Before it starts another one, it must confirm
that no process is left:

| Platform | Confirmed when |
| --- | --- |
| Windows | The job object has no active process |
| Linux, macOS | The process group has no process, apart from terminated ones that are not reaped yet |

Probe waits at most 5 seconds. Without confirmation, no other session starts, and
the CI result is a failure. This also holds for the last session, when no check is
unsent: the stop reason is then `finished`, the cleanup is recorded as
`unconfirmed`, and the results of the checks stand.

On Linux and macOS, a descendant that left the process group is neither killed
nor detected. It can overlap with the next session.

On macOS, Probe cannot tell a terminated process from a running one that it may
not signal. It therefore waits until the group no longer exists, so a process
that nobody reaps leaves the cleanup unconfirmed.

## Accounting for checks

Every selected check has exactly one record in the test execution:

| Check | Execution status | Session |
| --- | --- | --- |
| Not supported or not applicable, by the reference handshake | `unsupported`, `not-applicable` | None |
| Answered | `completed`, `unsupported`, `bad-request` | The one that sent it |
| Outstanding when its session failed | `protocol-error`, `crashed`, `timeout`, `resource-limit`, `harness-error` | The one that sent it |
| Unsent when the execution stopped | `not-run`, with the stop reason in its detail and without a support decision | None |

Without a reference handshake, or when its declaration cannot be applied, every
check is `not-run`. For each edition and
request and for the whole execution, these counts must agree:

- `selected` = `attempted` + `not_run` + the `unsupported` and `not-applicable`
  checks without a request;
- `attempted` = the sum of the requests of all sessions;
- `selected` = `pass` + `fail` + `unsupported` + `not_applicable` + `error`,
  where `error` includes `not_run`.

## Resource limits

Two limits complement the timeouts and stream bounds, which do not change:

| Limit | Unit | Request | Limits |
| --- | --- | --- | --- |
| CPU time | Milliseconds in the evidence | Whole seconds, at least 1 | Processor time that is used, in user and kernel mode. Waiting does not count |
| Memory | Bytes in the evidence | Whole MiB (2^20 bytes), at least 1 | Memory that is reserved or committed, not the resident size |

Neither has a default. Both apply to each session anew and include the start of
the adapter. With isolation, a limit therefore applies to one check together
with the start; without it, to all checks of the session together. There is no
limit for the whole test execution.

### Platforms

| | Windows | Linux | macOS |
| --- | --- | --- | --- |
| CPU time | Probe reads the accounting of the job object while it waits, and terminates the job at the limit | `RLIMIT_CPU`: soft limit as requested, hard limit 1 second higher | Unavailable |
| Scope | `process-tree`, including descendants that have exited | `process`: the adapter and each descendant have the limit separately | |
| Mechanism | `job-accounting` | `rlimit-cpu` | |
| Memory | `JobMemoryLimit`: committed memory. An allocation above the limit fails | `RLIMIT_AS`: address space. An allocation above the limit fails | Unavailable |
| Scope | `process-tree` | `process` | |
| Mechanism | `job-memory` | `rlimit-as` | |

- **Accuracy.** A CPU time limit is a safeguard and not a measurement. On
  Windows, the use can exceed it by what the job uses between two readings, so
  Probe must read at least every 100 ms. The time limit of the job object itself
  is not used: Windows checks it only every few seconds. On Linux, the kernel
  checks the limit periodically, so the signal can come slightly before or after
  the reported CPU time reaches the limit.
- **Processes on Linux.** An adapter with descendants can use a multiple of a
  limit. The scope in the evidence says so.
- **Address space.** Some runtimes and sanitizers reserve far more address space
  than they use. They can fail at the start under `RLIMIT_AS`, although they
  would need little memory.
- **macOS.** Both limits stay unavailable until a test on macOS shows that they
  are enforced.
- **Containers.** Probe does not set up control groups or containers. A limit
  that the user sets around Probe is not recorded.

A limit must be in effect before the adapter runs its first instruction, and
must never apply to Probe itself. On Linux, a process can inherit an ignored or
blocked `SIGXCPU`, which would disable the CPU time limit, so Probe restores the
default for the adapter when it sets this limit.

### Unavailable limits

A requested limit is **required**, unless the user asks for best effort:

| Request | The platform cannot enforce it |
| --- | --- |
| Required | Probe starts no adapter. The execution stops with `control-unavailable`, every check is `not-run`, and the report is written. Exit code 1 |
| Best effort | The execution runs without this limit, and the evidence and standard error say so |

A limit is also unavailable when Probe may not set it, for example because
the inherited hard limit is lower than the one that it needs. Probe must not
enforce another value or another scope than it records. When this only shows at
the start of a process, the adapter must not run: a required limit gives
`start-failed` and `control-unavailable`. In the first session, the evidence then
has the limits as `unavailable`, because none was in effect. In a later one, they
stay `enforced`, as they were for the earlier sessions.

For best effort, availability is decided once, before the first session. A limit
that was available then is treated as required, so all sessions have the same
controls.

## Limit events

A limit event is evidence of the platform that a limit was reached:

| Limit | Event |
| --- | --- |
| CPU time, Windows | Probe read a use at or above the limit and terminated the job |
| CPU time, Linux | The limit is `enforced`, and the adapter was ended by `SIGXCPU`. The CPU time is not compared |
| Memory, Windows | The job object sent `JOB_OBJECT_MSG_JOB_MEMORY_LIMIT` |
| Memory, Linux | None: a failed allocation leaves no evidence |

On Linux, the signal alone decides, and Probe must not use a measured CPU time to
confirm or to refuse the event. The kernel decides about the signal with another
clock than the one behind the CPU time that it reports for an ended process, so
that time is often slightly below the limit although the limit ended the process.
It can also include descendants. The remaining uncertainty is accepted: a
`SIGXCPU` that the adapter or another process sends gives the same event.

The outstanding check has the status `resource-limit` when its session has an
event and the adapter ended without an answer: it exited, closed standard
output, or was terminated by Probe for the limit. In every other case, the usual
status applies:

- **No event.** The adapter `crashed`. This includes every crash after a failed
  allocation on Linux, and a CPU time limit that ended the adapter with
  `SIGKILL`, because other causes give the same signal. Windows does not
  guarantee the memory message either.
- **An answer.** A response that was received stands, and the event is recorded
  with the session. An adapter that survives a failed allocation must not report
  it as a rejection, as for any other
  [internal failure](adapter-protocol.md#completed).
- **A timeout or a protocol error.** Probe ended the session for that reason. It
  keeps that status, and the event is recorded.
- **A descendant on Linux.** Its end is not visible to Probe and gives no event.

A memory event shows that the limit was reached before the adapter ended, not
that it is the only cause. An event during the handshake makes the session
`handshake-failed`, and one after the end of input `exit-failed`.

## Results

`resource-limit` is an execution error with the verdict `error`, like a crash.
It is never a rejection, a mismatch, or an unsupported check, and an
[implementation limit](adapter-protocol.md#unsupported) is something else.

The [CI result](report.md#ci-result-and-exit-code) keeps its reasons and exit
codes. For these executions:

- `session-failed` applies when any session did not complete, when the stop
  reason is not `finished`, or when the cleanup of any session is `unconfirmed`.
- `execution-error` applies when any check has the verdict `error`, including
  `not-run`.
- `no-judged-checks` is decided over all sessions together.

An execution with a failed session or an unconfirmed cleanup therefore always has
the exit code 1, also when every other check passes. Mismatches stay visible in the reasons.

[Known-defect declarations](known-defects.md) are matched once, over the checks
of all sessions and the identity of the reference handshake. A declaration of a
check that failed to execute or was not run is `missing-evidence`. No
declaration tolerates an execution error, a limit event, or a stop reason.

## Session evidence

The objects of report versions 1 to 3 are closed, and each has room for one
session of the same checks. The evidence of this document therefore has a new
report version, [version 4](report.md#sessions-of-an-execution).

Version 4 has every member of [version 3](report.md#editions-and-requests), with
these changes in each element of `implementations`, which now records one test
execution of an adapter instead of one session:

| Member | Content |
| --- | --- |
| `session` | Removed |
| `isolation` | `mode`, `none` or `check`; `restart_budget`; `restarts_used`, including a failed restart; and `stop` with its `reason` and `detail` |
| `protocol`, `containment` | As in `session` of version 3, for all sessions |
| `controls` | The five controls of version 3, and `cpu_time` and `memory` |
| `handshake`, `adapter`, `implementation` | The reference handshake and its identities, or `null` |
| `sessions` | Every session in order. Empty when no process was to be started |
| `counts`, `groups` | Over all sessions, with the additional count `not_run` |
| `checks` | One record for each selected check, with the additional member `session`: the index in `sessions`, or `null` |

`cpu_time` and `memory` are `null` when not requested. Otherwise they have:

| Member | Content |
| --- | --- |
| `requested_ms` or `requested_bytes` | The requested value |
| `effective_ms` or `effective_bytes` | The enforced value, equal to the requested one, or `null` |
| `required` | `false` for best effort |
| `state` | `enforced` or `unavailable` |
| `scope`, `mechanism` | As in [platforms](#platforms), or `null` when unavailable |
| `detail` | Why the limit is unavailable, or empty |

Each element of `sessions` has:

| Member | Content |
| --- | --- |
| `status`, `detail` | The [session status](report.md#implementations), unchanged |
| `start` | `initial`, `planned` for the next session with isolation, or `restart` |
| `handshake` | `reference`, `equal`, `changed`, or `null` without a valid one |
| `changed_handshake` | The record when it is `changed`, otherwise `null` |
| `requests` | The number of requests that were sent |
| `exit_status`, `terminated`, `stderr` | As in `session` of version 3 |
| `cleanup` | `confirmed`, `unconfirmed`, or `null` when no process started |
| `limit_events` | The limits with an event, `cpu-time` or `memory`, in this order |

- Request IDs are unique within a session only. The session and the request ID
  together identify a request.
- The bound of standard error applies to each session, so a report with many
  sessions can become large.
- Version 4 has no durations or measured use, so that equal executions still give
  equal reports.

A reader of version 4 must check, besides the rules for version 3 (the
[reader](report-reader.md#sessions-of-version-4-reportsession) lists them in detail):

1. Each `session` of a check is an index of `sessions`, and is `null` exactly
   when `request_id` is.
2. The indexes do not decrease in the order of the checks, `requests` equals the
   checks of the session, and with the mode `check` it is at most 1.
3. The status of each session permits the statuses of its checks, by the
   [rules for one session](report-reader.md#sessions-reportsession). A
   `resource-limit` check belongs to a `terminated` session with a limit event.
4. The `start` of each session, `restarts_used`, and the stop reason follow from
   the [transitions](#transitions), and `restarts_used` is at most the budget.
5. Only the first session can have the `reference` handshake, and only the last
   one a `changed` handshake, whose record differs from the reference.
6. A limit event belongs to a limit with the state `enforced`. A required limit
   that is `unavailable` requires the stop reason `control-unavailable`. With the
   mechanism `rlimit-cpu`, a session has the event `cpu-time` exactly when its
   `exit_status` is that of `SIGXCPU`.
7. The [counts](#accounting-for-checks) agree.

## Replay and comparison

`replay` and `compare` refuse version 4 until they implement these rules. Both
the replay record and the comparison artifact record the status of a single
session, so each needs a new version for reports of version 4.

An execution with any of these [options](#options) therefore has a report that
Probe can validate and inspect, but not replay or compare. Where a report must be
replayed or compared, run the checks without these options as well.

**Replay.** The [replay](replay.md) contract applies with these additions:

- A full replay takes the mode and the restart budget from the source report,
  like the selection. They cannot weaken a bound: the number of checks limits
  the number of sessions.
- Resource limits come only from the options of the replay, like timeouts. A
  difference is an informational item.
- A focused replay runs one session with one request. Mode and budget do not
  apply.
- The sessions are compared by the stop reason and the statuses of all sessions
  in order. An execution is complete when it is `finished` and every session is
  `completed` with a `confirmed` cleanup.
- `resource-limit` is an execution error in the comparison of checks. Repeated,
  it is `failure-repeated` and never `reproduced`.
- Which session sent each check is an informational item. A difference can
  explain a changed observation when an adapter keeps state.

**Comparison.** Checks are [matched](report-comparison.md#matching-checks) and
compared as before, whatever the modes. `session-incomplete` applies to an
execution that is not complete in the sense above. The comparison shows the
mode, the stop reason, and the limits of each run, but does not count them as
differences.

## Options

`run` has these options, and the Python API has the [same settings](#python-api):

| Option | Default | Effect |
| --- | --- | --- |
| `--isolation none` or `check` | `none` | The isolation [mode](#modes) |
| `--restart-budget N` | 0 | The restart budget |
| `--cpu-time-limit SECONDS` | None | The CPU time limit of each session |
| `--memory-limit MIB` | None | The memory limit of each session |
| `--best-effort-limits` | Not given | Both limits are best effort instead of required |
| `--report-version 4` | | Write version 4, also without any other of these options |

- Any other of these options also selects version 4, even with its default value.
  Together with `--report-version 3`, it is command-line misuse.
- A value out of range, and `--best-effort-limits` without a limit, are misuse,
  with exit code 2 and no report. An unavailable limit is not misuse.
- `replay` has none of these options yet. A limit needs the evidence of version 4,
  so the three options for limits come with the [replay](#replay-and-comparison)
  of that version. It will not have the first two.

## Usage

Isolation and continuation answer different questions:

| Aim | Options | Limitation |
| --- | --- | --- |
| No check can affect a later one through the state of the process | `--isolation check` | The execution still stops at the first failed session |
| A crash or a timeout does not prevent the later checks | `--restart-budget N` | Checks before and after a failure run in different processes, and checks between two failures share one |
| Both | `--isolation check --restart-budget N` | One process for each check, so the start of the adapter is repeated for each |

Both need [independent checks](#eligibility), which Probe cannot verify. Neither
repeats a failed check, and neither makes a failed execution successful: the exit
code is 1 as soon as one session failed.

Continue after at most 3 failed sessions:

```sh
opentlv-probe run --corpus path/to/opentlv-corpus --restart-budget 3 --report report.json -- path/to/adapter
```

Run each check in its own process, with at most 10 seconds of CPU time and 512 MiB
of memory for each:

```sh
opentlv-probe run --corpus path/to/opentlv-corpus --isolation check --restart-budget 3 --cpu-time-limit 10 --memory-limit 512 --report report.json -- path/to/adapter
```

On [platforms](#platforms) without these limits, such as macOS, the second command
starts no adapter and exits with 1. With `--best-effort-limits`, it runs there
without them. The scope also differs: on Windows, a limit applies to the
whole process tree, and on Linux to each process separately.

### Output

Instead of the one session line of the other versions, standard error shows the
execution, here for a crash in the second of three checks:

```text
sessions: 2 sessions, isolation none, 1 of 3 restarts used
session 0: terminated: request 2 ended in crashed: the adapter closed standard output and exited with status 70
stop: finished
summary: 3 selected, 3 attempted, 2 judged, 2 passed, 0 failed, 0 unsupported, 0 not applicable, 1 errors, 0 not run
result: failure (exit code 1); reasons: session-failed, execution-error
```

- A line `limit:` for each unavailable limit comes first. It says why, and whether
  the adapter ran without the limit or did not run.
- Only sessions that did not complete, reached a limit, or have an unconfirmed
  cleanup are listed, with their index in `sessions` of the report.
- The checks that were not run are also counted as errors.

This output is informational. The report has the [evidence](#session-evidence).

### Python API

The experimental Python API has the same settings. `resolve_limits` tells before an
execution whether the platform enforces the limits. `execute_sessions` decides it
again and starts no adapter without a required one:

```python
from opentlv_probe import (
    AdapterCommand,
    Isolation,
    IsolationMode,
    ResourceLimits,
    SelectionPolicy,
    build_report,
    execute_sessions,
    load_snapshot,
    resolve_limits,
    select,
)

limits = ResourceLimits(cpu_time=10, memory=512)
refusal = resolve_limits(limits).refusal
if refusal:
    raise SystemExit(refusal)

snapshot = load_snapshot("path/to/opentlv-corpus")
selection = select(snapshot)
result = execute_sessions(
    AdapterCommand("path/to/adapter"),
    snapshot,
    selection.checks,
    isolation=Isolation(IsolationMode.CHECK, restart_budget=3),
    limits=limits,
)
report = build_report(snapshot, SelectionPolicy(), selection, [result], report_version=4)
```

- `Isolation()` and `ResourceLimits()` are one session without limits, like the
  defaults of the options.
- `execute` still runs one session and returns a `SessionResult`, for report
  versions 1 to 3. `execute_sessions` returns an `ExecutionResult`, only for version
  4. `build_report` raises `ValueError` for any other combination.
- Values out of range raise `ValueError`.

## Implementation

This section describes the current code. Apart from the names that
[`opentlv_probe` exports](#python-api), it is internal and can change:

- `resources.resolve_limits` decides once, before the first session, which
  requested limits are enforced. Its result, `ResourceControls`, has the evidence
  of each limit and the reason to refuse the start.
- `session.run_session` takes these controls and applies them to its process.
  Its `SessionOutcome` has the limit events, the result of the cleanup, and
  whether a limit could not be applied.
- `isolation.execute_sessions` runs the sessions of one test execution and accounts
  for its checks. `isolation.next_step` holds the [transitions](#transitions). The
  offline reader applies the same function to the recorded sessions.
- `build_report` writes the result of `execute_sessions` only as version 4, and the
  result of `execute` only as versions 1 to 3.
- `run` uses `execute_sessions` for version 4. `execute`, which `replay` and `run`
  without these options use, still runs one session. It passes no controls and does
  not report the cleanup, because versions 1 to 3 have no place for this evidence.

On Windows, a thread reads the accounting and the messages of the job object every
50 ms while the adapter runs. If a reading fails, Probe terminates the job, and
the session is a `harness-error`: the adapter must not go on without its limits.
On Linux, the child process of Probe sets its own limits before it runs the
adapter.

The limits are tested on Windows and Linux. The hosted CI covers only Linux.

## Examples

### Executions

Each execution selects the checks a, b, and c, in this order. All are applicable
and pass, unless the table says otherwise. "Sessions" lists the checks that each
session sent, and `-` a session without a request:

| Isolation, budget | Event | Sessions | Statuses of a, b, c | Restarts | Stop reason | Exit code |
| --- | --- | --- | --- | --- | --- | --- |
| `none`, 0 | None | abc | completed, completed, completed | 0 | `finished` | 0 |
| `none`, 0 | b crashes | ab | completed, crashed, not-run | 0 | `budget-exhausted` | 1 |
| `none`, 1 | b crashes | ab, c | completed, crashed, completed | 1 | `finished` | 1 |
| `none`, 1 | b times out | ab, c | completed, timeout, completed | 1 | `finished` | 1 |
| `none`, 1 | b reaches the CPU time limit | ab, c | completed, resource-limit, completed | 1 | `finished` | 1 |
| `none`, 1 | a and b crash | a, b | crashed, crashed, not-run | 1 | `budget-exhausted` | 1 |
| `none`, 1 | c crashes | abc | completed, completed, crashed | 0 | `finished` | 1 |
| `none`, 1 | b crashes, the restart does not start | ab, - | completed, crashed, not-run | 1 | `restart-failed` | 1 |
| `none`, 1 | b crashes, the restart has another handshake | ab, - | completed, crashed, not-run | 1 | `handshake-changed` | 1 |
| `none`, 1 | b crashes, a process survives the cleanup | ab | completed, crashed, not-run | 0 | `cleanup-failed` | 1 |
| `none`, 1 | A process survives the cleanup of the only session | abc | completed, completed, completed | 0 | `finished` | 1 |
| `none`, 1 | The first process does not start | - | not-run, not-run, not-run | 0 | `setup-failed` | 1 |
| `none`, 1 | A required limit is unavailable | None | not-run, not-run, not-run | 0 | `control-unavailable` | 1 |
| `check`, 0 | None | a, b, c | completed, completed, completed | 0 | `finished` | 0 |
| `check`, 0 | b crashes | a, b | completed, crashed, not-run | 0 | `budget-exhausted` | 1 |
| `check`, 1 | b crashes | a, b, c | completed, crashed, completed | 1 | `finished` | 1 |
| `check`, 1 | a exits with an error after its response | a, b, c | completed, completed, completed | 1 | `finished` | 1 |

### Evidence of a restart

This is the third execution on Linux, with a required CPU time limit of 10
seconds and a best-effort memory limit that is not requested. It shows the
members of version 4 that differ from version 3, without the timeouts and stream
bounds in `controls`, and reduces the checks to four members:

```json
{
  "isolation": {
    "mode": "none",
    "restart_budget": 1,
    "restarts_used": 1,
    "stop": {"reason": "finished", "detail": ""}
  },
  "controls": {
    "cpu_time": {
      "requested_ms": 10000,
      "effective_ms": 10000,
      "required": true,
      "state": "enforced",
      "scope": "process",
      "mechanism": "rlimit-cpu",
      "detail": ""
    },
    "memory": null
  },
  "sessions": [
    {
      "status": "terminated",
      "detail": "request 2 ended in crashed: the adapter closed standard output and exited with status -6",
      "start": "initial",
      "handshake": "reference",
      "changed_handshake": null,
      "requests": 2,
      "exit_status": -6,
      "terminated": false,
      "stderr": {"text": "", "size": 0, "truncated": false},
      "cleanup": "confirmed",
      "limit_events": []
    },
    {
      "status": "completed",
      "detail": "",
      "start": "restart",
      "handshake": "equal",
      "changed_handshake": null,
      "requests": 1,
      "exit_status": 0,
      "terminated": false,
      "stderr": {"text": "", "size": 0, "truncated": false},
      "cleanup": "confirmed",
      "limit_events": []
    }
  ],
  "counts": {
    "selected": 3, "attempted": 3, "not_run": 0, "judged": 2,
    "pass": 2, "fail": 0, "unsupported": 0, "not_applicable": 0, "error": 1,
    "undeclared_limit": 0, "support_conflict": 0, "known": 0, "unresolved": 0
  },
  "checks": [
    {"check_id": "example.case.000001/a", "session": 0, "request_id": "1", "verdict": "pass"},
    {"check_id": "example.case.000001/b", "session": 0, "request_id": "2", "verdict": "error"},
    {"check_id": "example.case.000001/c", "session": 1, "request_id": "1", "verdict": "pass"}
  ]
}
```

The CI result is `failure` with the reasons `session-failed` and
`execution-error`, and the exit code 1.

### Evidence of an unavailable limit

A best-effort memory limit of 512 MiB on macOS. If it were required, `required`
would be `true`, `sessions` would be empty, and the stop reason would be
`control-unavailable`:

```json
{
  "requested_bytes": 536870912,
  "effective_bytes": null,
  "required": false,
  "state": "unavailable",
  "scope": null,
  "mechanism": null,
  "detail": "Probe has no memory limit for this platform"
}
```

## Compatibility

- **Default.** A command without the new options keeps its one session, its
  report version, and its exit codes. The status `resource-limit`, the stop
  reasons, and the confirmation of the cleanup never appear in versions 1 to 3.
- **Adapter protocol.** Version 1 does not change, and an adapter needs no
  change: it already has to accept requests in any order and in more than one
  process. It learns neither the mode nor the limits.
- **Report versions 1 to 3.** Their schemas, rules, and meaning do not change.
- **Corpus contract.** Nothing here depends on editions or on the numbering of
  Corpus schemas. [#83] changes the handshake, the grouping, and the report for
  the release-versioned Corpus. It can land before or after this work: the
  comparison of handshakes covers whole records, and the members of
  [session evidence](#session-evidence) are separate from those that [#83]
  revises. Only the report version number has to be coordinated.

[#52]: https://github.com/OpenTLV/opentlv-probe/issues/52
[#83]: https://github.com/OpenTLV/opentlv-probe/issues/83
[#85]: https://github.com/OpenTLV/opentlv-probe/issues/85
[#86]: https://github.com/OpenTLV/opentlv-probe/issues/86
[#87]: https://github.com/OpenTLV/opentlv-probe/issues/87
[#88]: https://github.com/OpenTLV/opentlv-probe/issues/88
[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119

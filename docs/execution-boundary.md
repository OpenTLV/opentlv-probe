<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Execution boundary

This document describes the boundary between running an adapter and judging
Corpus conformance, and the reference runs that a refactoring must keep
([#54], part of [#46]). [#55] implemented the boundary in the `session` and
`execution` modules, and [#56] verified it against v0.1.0, see
[compatibility](#compatibility-with-v010).

The boundary adds no transport, execution mode, or public contract. The
[adapter protocol](adapter-protocol.md), the [report](report.md), and the
command-line interface stay as v0.1.0 published them.

In short:

- **Execution** answers "what did the adapter do?". It owns the process, the
  streams and their bounds, the timeouts, the protocol records, request
  correlation, cleanup, and every execution failure.
- **Conformance** answers "what may run, and what does the result mean?". It
  owns the snapshot, selection, lifecycle safeguards, support decisions,
  expectations, verdicts, known defects, and the CI result.

The [ownership](#ownership) section lists each responsibility.

## Runner of v0.1.0

This section records the starting point of the separation.

`opentlv-probe run` and a caller of the experimental Python API used the
same functions, as they still do. The CLI calls them in this order:

| Step | Function | Module | Corpus-specific |
| --- | --- | --- | --- |
| 1 | `load_known_defects`, with `--known-defects` | `known_defects` | Yes |
| 2 | `load_snapshot`, including the lifecycle projection | `snapshot`, `lifecycle` | Yes |
| 3 | `select` | `selection` | Yes |
| 4 | `execute` | `execution`, `adapter`, `support` | Partly |
| 5 | `build_report`, which calls `assess`, which calls `evaluate` and matches declarations | `reporting`, `policy`, `evaluation`, `known_defects` | Yes |

Steps 1 to 3 finish before any adapter starts, and step 5 starts after the
session has ended. Only `execute` mixed both concerns:

| Part of step 4 | Corpus data it uses | Concern |
| --- | --- | --- |
| `execute`: each check belongs to a loaded case, equals one of its checks, and is not invalid | `Snapshot`, `Case`, `Check`, `State` | Conformance |
| `_Session.run`, `_handshake`, `_next`, `_finish`, the process containers, and the stream threads | None | Execution |
| `_Session._decide`: the support decision for each check | `Case`, `Check`, `SupportDecision` | Conformance |
| `_Session._request`: send one request and await its response | `Case` and `Check`, only to build the record | Both |
| `adapter.subject` and `adapter.request_record`: copy the subject from the case, then add `type` and `id` and validate | `Case`, `Check` | Both |
| `CheckExecution` and `SessionResult`: outcomes keyed by `Check` | `Check`, `SupportDecision` | Both |

Evaluation, policy, and reporting read `SessionResult` and never call back
into the session. They needed no change.

## Boundary

Generic execution, in the module `session`, runs one adapter session for an
ordered list of subjects. A subject is the `standard`, `configuration`,
`input`, and `request` of one request. Conformance, which starts in
`execute`, decides which subjects to send and what the outcomes mean.

The support decision needs the handshake, so the list cannot be complete
before the adapter starts. The boundary is therefore one callback between
the handshake and the first request:

```text
conformance                             generic execution
-----------                             -----------------
check membership and lifecycle
start the session  ------------------>  start the process, send hello,
                                        validate the handshake
decide support for every check  <-----  plan(handshake)
return the applicable subjects  ----->  send each request, validate each
                                        response, end the input, clean up
map the outcomes back to checks  <----  outcomes in subject order
```

In types:

```python
Plan = Callable[[Handshake], Sequence[Subject]]

def run_session(
    command: AdapterCommand, plan: Plan, controls: ExecutionControls | None = None
) -> SessionOutcome: ...
```

- `run_session` calls `plan` once, after a valid handshake. It does not call
  it when the start or the handshake fails.
- `SessionOutcome` has the session members of `SessionResult` and one
  outcome for each subject: status, request ID, response, and detail. It
  has no outcomes when the session failed before the plan returned.
- `execute` keeps its signature and its result. It validates the checks,
  passes a plan that applies `decide`, and builds `CheckExecution` from the
  outcomes and its own support decisions.
- `tests/test_session.py` calls `run_session` with literal subjects, without
  a snapshot, a check, or an expectation.

`run_session` is not exported from the `opentlv_probe` package. The CLI and
callers of the Python API reach it only through `execute`, so the
[pre-launch safeguards](#pre-launch-safeguards) always apply to them.

This is the smallest useful separation. It moved the four mixed parts and
left every other module in place. Two alternatives do not fit:

- **Deciding support before the start.** The declaration arrives in the
  handshake. A separate probing session would start the adapter twice.
- **A callback for each request.** It would let conformance code run between
  requests. The runner decides every check before the first request,
  and an invalid declaration must fail the session before any request.

## Ownership

### Validation

| Validation | Owner | When it fails |
| --- | --- | --- |
| Command line and report path | CLI | Exit code 2, no report, no adapter |
| Known-defect document | Conformance | Exit code 2, no report, no adapter |
| Registry, lifecycle log, schemas, and digests | Conformance | Corpus defect. An unusable collection starts no adapter |
| Check membership, equality with the loaded case, and the invalid state | Conformance | `ValueError` from `execute`, no adapter |
| Hello, handshake, and response records, including the declared configuration schemas and limit IDs | Execution | `handshake-failed` or `protocol-error` |
| Request record against the request schema | Execution | `harness-error`, and the request is not sent |
| Session ran exactly the checks of the selection | Conformance, in `assess` | `ValueError` |

### Pre-launch safeguards

These must run before `run_session`, in this order for each check, so that
a refused check never starts a process:

1. Its case is one that the snapshot loaded. This refuses foreign checks and
   unusable cases.
2. The check equals a check of that case, in every member including the
   digest and the state. This refuses changed checks.
3. The case is not invalid, whatever the selection says.

They stay in `execute`, not only in `select`, because an API caller can pass
any sequence of checks. Generic execution cannot provide them: it receives
subjects and knows no lifecycle. The documentation of `run_session` says
that it makes no conformance decision.

Two cases do start an adapter: an empty selection, and a selection without
applicable checks. The session then has a handshake and no request.

### Support decisions

| Decision | Owner |
| --- | --- |
| Read the declaration from the handshake | Execution |
| Apply it to a check: applicable, unsupported, or not applicable | Conformance, `decide` in the plan |
| A declaration that cannot be applied, `InvalidDeclaration` | Conformance detects it, and the session records `handshake-failed` |
| An `unsupported` response, with its cause and limit | Execution validates and records it |
| Whether an `unsupported` response contradicts the declaration, `support_conflict` | Conformance, in `policy` |

A plan rejects the handshake with `HandshakeRejected`. It ends the session
as `handshake-failed`, without a request, and `execute` discards the support
decisions already made. Any other exception from the plan is a
`harness-error`, and `execute` keeps the decisions made before it.

### Request construction

Conformance copies the subject from the case, `execution.subject`. Execution
assigns the ID, adds `type`, validates the record, encodes it, and correlates the
response. IDs are `1`, `2`, and so on over the sent requests, so checks that
are not applicable leave no gap. Generic execution never receives a check
ID, digest, expectation, or finding, so it cannot leak one to an adapter.

### Failures

| Failure | Session status | Status of the outstanding request | Owner |
| --- | --- | --- | --- |
| The adapter cannot start | `start-failed` | None | Execution |
| No valid handshake | `handshake-failed` | None | Execution |
| The declaration cannot be applied | `handshake-failed` | None | Conformance, recorded by execution |
| Invalid, uncorrelated, or overlong response, or a failed write | `terminated` | `protocol-error` | Execution |
| Standard output closed or the process exited | `terminated` | `crashed` | Execution |
| No response in time | `terminated` | `timeout` | Execution |
| The adapter ended after a [limit event](adapter-isolation.md#limit-events). `execute` requests no limit, only `execute_sessions` does | `terminated` | `resource-limit` | Execution |
| Output, a delay, or a nonzero status after the end of input | `exit-failed` | None, and the responses are kept | Execution |
| A defect in Probe | `harness-error` | `harness-error` | Execution |
| `bad-request` response | Continues | `bad-request` | Execution |

Checks without a request after a failure are `not-run`, with the detail of
the session. `not-applicable` is never a status of generic execution, and
`unsupported` has two sources: a support decision, without a request ID, or
a response, with one.

### Verdicts

Execution never sees an expectation and reports no verdict. `evaluate` maps
an execution status to a verdict and compares observations, `assess` applies
declarations and decides the CI result, and `build_report` records both. A
failure of execution takes precedence over a mismatch in `assess` only.

## Notes for the refactoring

- **A check ID in a generic error.** In v0.1.0, the detail of a request that
  is invalid against its schema named the check ID. Generic execution has no
  check ID, so the detail now names the request ID, for example
  `request 1 is invalid`. This `harness-error` detail is the only intentional
  difference. The report still records the check ID and the request ID next
  to it.
- **Validation time.** Each request is built just before it is sent, so a
  request that Probe cannot build keeps the earlier observations. Validating
  every subject in the plan would lose them.
- **Module dependencies.** The generic modules `session`, `adapter`, and
  `resources`, which has the [resource limits](adapter-isolation.md#implementation), import
  neither `snapshot`, `Case`, nor `Check`. The declaration types
  `SupportDeclaration`, `StandardSupport`, and `Request` are protocol data
  and are shared.
- **Cleanup.** The process tree is also killed when the plan raises.
- **More than one session.** `isolation.execute_sessions` is on the conformance side,
  like `execute`. It applies the same [pre-launch safeguards](#pre-launch-safeguards)
  once, before the first session, and calls `run_session` for each
  [session](adapter-isolation.md). `run` uses it for report version 6.

## Compatibility with v0.1.0

[#56] compared the refactored runner with the published v0.1.0 wheel.

| Compared | Result |
| --- | --- |
| [Reference runs](#reference-runs) through the installed CLI | Equal to the v0.1.0 baseline: adapter input, whole normalized reports, and exit codes |
| The same scenarios through the Python API, except the two of command-line misuse | Equal to the same baseline, with v0.1.0 and with the refactored runner |
| Adapter protocol, report, and known-defect schemas and specifications | Unchanged |
| Names, signatures, fields, and enumeration values that `opentlv_probe` exports | Unchanged |

The comparison ran on Windows and Linux. Hosted CI covers Linux. Cleanup on
macOS uses the same process group code as on Linux, but has not been tested
there.

### Differences

- **Diagnostic detail.** The detail of a `harness-error` for a request that
  Probe cannot build names the request ID instead of the check ID, see
  [notes for the refactoring](#notes-for-the-refactoring). Statuses, verdicts,
  and exit codes do not depend on it.

### Experimental Python API

Code that imports only from `opentlv_probe` needs no change. The submodules
are internal, but code that imports from them is affected as follows:

| v0.1.0 | Now |
| --- | --- |
| `adapter.subject(case, check)` returns a dictionary | `execution.subject(case, check)` returns an `adapter.Subject` |
| `adapter.request_record(request_id, case, check)` | `adapter.request_record(request_id, subject)` |
| `execution` defines `AdapterCommand`, `ExecutionControls`, `ExecutionStatus`, `SessionStatus`, and `StreamCapture` | `session` defines them |
| `execution.containment()` | `session.containment()` |

`session.run_session` is new and also internal.

## Reference runs

`tests/reference_runs.py` runs the installed `opentlv-probe` with the stub
adapter `tests/stub_adapter.py` on a synthetic snapshot.
`tests/data/reference-runs.json` holds the baseline, captured from the
v0.1.0 runner. Each run records:

- the exit code;
- every line that the adapter received, unchanged and in order, or `null`
  if it received none;
- the whole report, or `null` if none was written. It contains the
  observations, verdicts, reason matches, dispositions, and declaration
  outcomes, and its member order is compared too.

| Scenario | Report | Exit code | Shows |
| --- | --- | --- | --- |
| `success-v1` | 1 | 0 | Request order, each reason match, permitted alternatives, unsupported and not applicable checks, and excluded deprecated and invalid cases |
| `success-v2` | 2 | 0 | The same run with an empty known-defect document |
| `mismatch-v1` | 1 | 3 | Four kinds of mismatch, all `unresolved` |
| `known-defects-v2` | 2 | 0 | The same mismatches, all `known` |
| `changed-finding-v2` | 2 | 3 | One stale, not required declaration and one matched |
| `proposed-declaration-v2` | 2 | 3 | A match that tolerates nothing |
| `stale-declaration-v2` | 2 | 1 | A required declaration of a fixed defect |
| `zero-judged-v1`, `zero-judged-v2` | 1, 2 | 1 | Only unsupported and not applicable checks. Version 2 adds a required declaration without evidence |
| `empty-selection` | 1 | 1 | A session without checks |
| `unsupported-responses` | 1 | 1 | A declared limit, an undeclared limit, and a support conflict |
| `start-failed`, `handshake-failed` | 1 | 1 | Failures before the plan |
| `declaration-not-applicable` | 1 | 1 | A declaration that the support decision cannot apply |
| `bad-request` | 1 | 1 | An execution error after which the session continues |
| `protocol-error`, `timeout` | 1 | 1 | Failures of the second request, after one judged check |
| `crash-after-mismatch-v1`, `crash-after-mismatch-v2` | 1, 2 | 1 | Failure precedence over an unresolved mismatch, and a crash with a known finding |
| `exit-failed-after-mismatch` | 1 | 1 | A failure after every response was received |
| `unusable-collection` | 1 | 1 | A report without a session |
| `misuse-unknown-case`, `misuse-known-defects` | None | 2 | Misuse before an adapter starts |

`tests/test_reference_runs.py` also runs every scenario except the two of
misuse through `load_snapshot`, `select`, `execute`, and `build_report` of the
Python API, and compares the result with the same baseline.

The `refusals` member records that `execute` refuses a foreign check, a
changed check, and a check of an invalid case, without starting the adapter.

### Reproduce the runs

Prepare the [test environment](development.md#run-the-tests) with Probe
installed and the reviewed Corpus checkout, which provides the schemas,
registry, and lifecycle log that the synthetic snapshot extends. TestLab is
not needed. Then compare a new capture with the baseline:

```sh
python tests/reference_runs.py
```

The command prints a diff and exits with 1 when the runs differ. The test
`tests/test_reference_runs.py` makes the same comparison for the CLI and the
Python API and is part of the
suite, so the hosted [`quality` job](ci.md#quality) repeats it for every
pull request. The test also compares the baseline with the exit codes and
reasons that the scenario definitions state.

### Normalization

Only these values are replaced, because they depend on the machine, the
platform, or the version:

- the Probe, Python, and jsonschema versions, and the platform;
- the paths of the run, the snapshot, the stub, and the interpreter;
- the process containment;
- the line endings of standard error, with its size;
- the operating system's message when an adapter cannot start.

### Update the baseline

A refactoring must not change the baseline. For an intended change, run
`python tests/reference_runs.py --write`, review the diff, and explain it in
the pull request. A new Corpus pin can change the recorded registry hash,
and a new jsonschema or referencing version can change the message in
`declaration-not-applicable`.

### Covered elsewhere

The reference runs do not repeat the suite. `test_session.py` covers generic
sessions and failed plans, and checks that the generic modules import nothing
of the conformance side. `test_execution.py` covers the stream bounds, the timeouts of the handshake and the exit, the cleanup of
descendant processes, and `harness-error`. `test_phase1.py` and
`test_known_defect_cli.py` cover the 18 pinned Fixed checks.

[#46]: https://github.com/OpenTLV/opentlv-probe/issues/46
[#54]: https://github.com/OpenTLV/opentlv-probe/issues/54
[#55]: https://github.com/OpenTLV/opentlv-probe/issues/55
[#56]: https://github.com/OpenTLV/opentlv-probe/issues/56

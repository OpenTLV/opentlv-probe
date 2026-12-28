<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Execution boundary

This document proposes the boundary between running an adapter and judging
Corpus conformance, and describes the reference runs that a refactoring
must keep ([#54], part of [#46]). It covers the runner of Probe v0.1.0.
[#55] implements the boundary and [#56] verifies it.

The proposal adds no transport, execution mode, or public contract. The
[adapter protocol](adapter-protocol.md), the [report](report.md), and the
command-line interface stay as v0.1.0 published them.

## Current runner

`opentlv-probe run` and a caller of the experimental Python API use the
same functions. The CLI calls them in this order:

| Step | Function | Module | Corpus-specific |
| --- | --- | --- | --- |
| 1 | `load_known_defects`, with `--known-defects` | `known_defects` | Yes |
| 2 | `load_snapshot`, including the lifecycle projection | `snapshot`, `lifecycle` | Yes |
| 3 | `select` | `selection` | Yes |
| 4 | `execute` | `execution`, `adapter`, `support` | Partly |
| 5 | `build_report`, which calls `assess`, which calls `evaluate` and matches declarations | `reporting`, `policy`, `evaluation`, `known_defects` | Yes |

Steps 1 to 3 finish before any adapter starts, and step 5 starts after the
session has ended. Only `execute` mixes both concerns:

| Part of step 4 | Corpus data it uses | Concern |
| --- | --- | --- |
| `execute`: each check belongs to a loaded case, equals one of its checks, and is not invalid | `Snapshot`, `Case`, `Check`, `State` | Conformance |
| `_Session.run`, `_handshake`, `_next`, `_finish`, the process containers, and the stream threads | None | Execution |
| `_Session._decide`: the support decision for each check | `Case`, `Check`, `SupportDecision` | Conformance |
| `_Session._request`: send one request and await its response | `Case` and `Check`, only to build the record | Both |
| `adapter.subject` and `adapter.request_record`: copy the subject from the case, then add `type` and `id` and validate | `Case`, `Check` | Both |
| `CheckExecution` and `SessionResult`: outcomes keyed by `Check` | `Check`, `SupportDecision` | Both |

Evaluation, policy, and reporting read `SessionResult` and never call back
into the session. They need no change.

## Proposed boundary

Generic execution runs one adapter session for an ordered list of subjects.
A subject is the `standard`, `configuration`, `input`, and `request` of one
request. Conformance decides which subjects to send and what the outcomes
mean.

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

In types, with names that [#55] may change:

```python
Plan = Callable[[Handshake], Sequence[Subject]]

def run_session(command: AdapterCommand, plan: Plan, controls: ExecutionControls) -> SessionOutcome: ...
```

- `run_session` calls `plan` once, after a valid handshake. It does not call
  it when the start or the handshake fails.
- `SessionOutcome` has the session members of `SessionResult` and one
  outcome for each subject: status, request ID, response, and detail.
- `execute` keeps its signature and its result. It validates the checks,
  passes a plan that applies `decide`, and builds `CheckExecution` from the
  outcomes and its own support decisions.
- A stub test can call `run_session` with literal subjects, without a
  snapshot, a check, or an expectation.

This is the smallest useful separation. It moves the four mixed parts and
leaves every other module in place. Two alternatives do not fit:

- **Deciding support before the start.** The declaration arrives in the
  handshake. A separate probing session would start the adapter twice.
- **A callback for each request.** It would let conformance code run between
  requests. The current runner decides every check before the first request,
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
subjects and knows no lifecycle. If [#55] exports `run_session`, its
documentation must say that it makes no conformance decision.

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

`run_session` needs one documented exception through which a plan rejects
the handshake. It ends the session as `handshake-failed`, without a request,
and discards the support decisions already made. Any other exception from
the plan is a `harness-error`, as a defect in `_decide` is now.

### Request construction

Conformance copies the subject from the case, `subject`. Execution assigns
the ID, adds `type`, validates the record, encodes it, and correlates the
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

- **A check ID in a generic error.** `request_record` names the check ID when
  a request is invalid against its schema, and the detail reaches the
  report. Generic execution has no check ID. Either `execute` adds it when
  it maps the outcome, or the changed detail is recorded in [#56] as an
  intentional difference.
- **Validation time.** Each request is built just before it is sent, so a
  request that Probe cannot build keeps the earlier observations. Validating
  every subject in the plan would lose them.
- **Module dependencies.** `execution` imports `snapshot` and `support`, and
  `adapter` imports `Case` and `Check` from `model`. The generic side should
  import neither `snapshot`, `Case`, nor `Check`. The declaration types
  `SupportDeclaration`, `StandardSupport`, and `Request` are protocol data
  and can be shared.
- **Cleanup.** The process tree must also be killed when the plan raises.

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
`tests/test_reference_runs.py` makes the same comparison and is part of the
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

The reference runs do not repeat the suite. `test_execution.py` covers the
stream bounds, the timeouts of the handshake and the exit, the cleanup of
descendant processes, and `harness-error`. `test_phase1.py` and
`test_known_defect_cli.py` cover the 18 pinned Fixed checks.

[#46]: https://github.com/OpenTLV/opentlv-probe/issues/46
[#54]: https://github.com/OpenTLV/opentlv-probe/issues/54
[#55]: https://github.com/OpenTLV/opentlv-probe/issues/55
[#56]: https://github.com/OpenTLV/opentlv-probe/issues/56

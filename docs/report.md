<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Report

This document specifies version 1 of the JSON report that Probe writes for
a test execution, how Probe evaluates each check, and how the report
decides the exit code. With this document and the
[report schema](#published-file), a consumer such as TestLab can validate
and read a report without reading Probe source code.

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Overview](#overview)
- [Published file](#published-file)
- [Writing a report](#writing-a-report)
- [Five separate results](#five-separate-results)
- [Evaluation](#evaluation)
- [CI result and exit code](#ci-result-and-exit-code)
- [Document](#document)
- [Implementations](#implementations)
- [Checks](#checks)
- [Reproducibility](#reproducibility)
- [Versioning and compatibility](#versioning-and-compatibility)

## Overview

`opentlv-probe run` loads one collection of a Corpus snapshot, selects its
checks, runs them in one session of an adapter, as the
[adapter protocol] specifies, evaluates every observation, and writes one
report. The report records the evidence of every selected check, the
adapter and implementation identities, the effective execution controls,
and the CI result, which is also the exit code of the command.

Probe writes a report for every test execution that reaches the snapshot,
including one whose collection is unusable or whose adapter fails. It
writes no report for command-line misuse, and never writes a report that
is invalid against the schema.

## Published file

| File | Content |
| --- | --- |
| [`report-1.schema.json`][report schema] | The report, `urn:opentlv:probe:schema:report:1` |

The schema uses JSON Schema Draft 2020-12, refers only within itself, and
is part of the Probe package. Every object that it defines is closed,
except the objects that Probe copies unchanged from the Corpus or the
adapter: `expect`, `handshake`, and `response`. Probe validates the exact
text of each report against the schema before it writes it. A report that
fails this check, which only a defect in Probe can cause, is not written:
the command reports the first violation on standard error and exits with
status 1. The tests validate success and failure reports in CI.

## Writing a report

```sh
opentlv-probe run --corpus path/to/opentlv-corpus --report report.json -- path/to/adapter --option
```

| Option | Effect |
| --- | --- |
| `--corpus DIR` | The directory of the Corpus snapshot. Required |
| `--collection NAME` | `conformance`, the default, or `example`. Example cases are never conformance evidence |
| `--case ID` | Consider only the named case. Repeat it to name several. The lifecycle rules still apply |
| `--include-deprecated` | Also select deprecated cases |
| `--report FILE` | The file to write the report to, or `-` for standard output. Required. Its directory must exist |
| `--handshake-timeout SECONDS` | The handshake timeout, 30 by default |
| `--response-timeout SECONDS` | The timeout for each response, 30 by default |
| `--exit-timeout SECONDS` | The timeout for the exit after the end of input, 10 by default |

Everything after `--` is the adapter command: the program and its
arguments. Probe starts it directly, without a shell, with Probe's
environment and working directory. Standard error lists Corpus defects,
excluded cases, the session status, a summary of the counts, and the CI
result. Standard output is empty unless the report is written to it.

## Five separate results

The report keeps five results apart, so that no result is inferred from
another:

| Result | Member | Values | Scope |
| --- | --- | --- | --- |
| Execution status | `execution.status` | `completed`, `unsupported`, `not-applicable`, `bad-request`, `protocol-error`, `crashed`, `timeout`, `harness-error`, `not-run` | Check |
| Conformance verdict | `verdict` | `pass`, `fail`, `not-applicable`, `unsupported`, `error` | Check |
| Reason match | `reason_match` | `exact`, `ancestor`, `mismatch`, `unavailable`, or `null` | Check |
| Finding disposition | `disposition` | `unresolved`, or `null` | Check |
| CI result | `ci.result` | `success`, `failure`, `mismatch` | Report |

The execution statuses are defined by the [adapter protocol] and the
Python API. They are execution detail, not Corpus verdicts. The verdicts
are the results of the Corpus [consumer contract]: only `pass` and `fail`
judge the implementation, and only a check with one of them is judged.

## Evaluation

Probe evaluates every check generically, from the common members of the
case and the observation, without any domain-specific logic.

### Verdict

| Execution status | Verdict |
| --- | --- |
| `completed` | `pass` or `fail`, by comparison |
| `unsupported` | `unsupported` |
| `not-applicable` | `not-applicable` |
| `bad-request`, `protocol-error`, `crashed`, `timeout`, `harness-error`, `not-run` | `error` |

A completed observation is compared with the `expect` member of the
assertion. The expected results are `result`, or the alternatives of
`one_of`, in order:

- **Acceptance.** An observed acceptance passes when an expected result is
  an acceptance that is structurally equal to it: their canonical JSON
  texts are equal. The order of members carries no meaning, the order of
  array items does, and `true` never equals `1`. A result in another
  representation does not match.
- **Rejection.** An observed rejection passes when an expected result is a
  rejection, whatever the reasons.
- **Otherwise** the check fails.

`detail`, `native_code`, and standard error are recorded, but they never
affect a verdict or a reason match.

### Reason match

The reason match is decided only for an observed rejection when at least
one expected result is a rejection; otherwise it is `null`. It never
changes the verdict or the CI result:

| Value | The observed `reason` |
| --- | --- |
| `exact` | Equals the reason of an expected rejection |
| `ancestor` | Is a registered ancestor of the reason of an expected rejection |
| `mismatch` | Is any other reason, including one that is not registered |
| `unavailable` | Is absent: the implementation reports no reason |

Probe accepts a registry only when the parent of each reason is the reason
without its last segment, so a registered ancestor is a dotted prefix: for
the expected reason `truncated.value`, `truncated` is an ancestor, and
`trunc` and `truncated.header` are mismatches.

### Differences

A failed check records `differences`: for each expected result, its index
and the changes from it to the observation. A change has the RFC 6901 JSON
Pointer of a location, the `expected` value, and the `observed` value. A
location that exists on one side only omits the other member. Probe
compares objects member by member and arrays item by item, and records at
most 100 changes for each expected result; `truncated` tells whether more
were left out. A check that does not fail has no differences.

### Findings

A failed check is a finding. Report version 1 records no known-defect
declarations, so the disposition of every finding is `unresolved`. A check
that does not fail has the disposition `null`. The
[known-defect declaration contract] specifies the `known` disposition of a
finding that a reviewed declaration matches, and the experimental Python
API decides it; a later report version records it.

### Unsupported checks, limits, and conflicts

An unsupported check is neither a pass nor a fail. The report keeps the
details:

- `support` records the decision that Probe made from the handshake, with
  its reason. A check that the declaration does not support is never sent.
- `response` records an unsupported response with its `cause`, `limit`,
  and diagnostics, unchanged.
- `undeclared_limit` is `true` when the adapter reports an implementation
  limit that its handshake does not declare.
- `support_conflict` is `true` when the adapter reports a standard,
  configuration, or request as unsupported although its handshake declares
  it supported. A support conflict makes the evidence insufficient; see the
  [CI result](#ci-result-and-exit-code).

## CI result and exit code

Probe collects every condition that it finds, in this order, in
`ci.reasons`:

| Reason | Condition |
| --- | --- |
| `corpus-unusable` | The registry or the lifecycle log is invalid, so no case was executed |
| `corpus-defect` | The collection has a Corpus defect |
| `session-failed` | An adapter session did not complete, as its `session.status` records |
| `execution-error` | A check has the verdict `error` |
| `support-conflict` | A check has a support conflict |
| `no-judged-checks` | An implementation has no judged check, or no adapter ran; this includes an empty selection and selections that are all unsupported or not applicable |
| `unresolved-mismatch` | A check has an unresolved finding |

The CI result follows from the reasons:

| `ci.result` | Exit code | When |
| --- | --- | --- |
| `failure` | 1 | Any reason other than `unresolved-mismatch`: failed execution or insufficient evidence |
| `mismatch` | 3 | Only `unresolved-mismatch` |
| `success` | 0 | No reason: successful, judged execution |

An execution failure therefore takes precedence over a mismatch, and
`ci.reasons` still lists `unresolved-mismatch` when a failure hides it.
Exit code 2 means command-line misuse, such as a missing option, a case ID
that the collection does not contain, a snapshot path that is not a
directory, or a report path whose directory does not exist; then Probe
writes no report. Exit code 1 is also used when the report cannot be
written, or is invalid against its schema and therefore not written.

A deprecated case is still correct and is judged like an active one when
it is selected. Invalid cases are never selected or executed. A report of
the example collection has `conformance_evidence` `false`: its CI result
follows the same rules, but it never states conformance.

## Document

The top-level members of a report:

| Member | Content |
| --- | --- |
| `schema` | `urn:opentlv:probe:schema:report:1` |
| `probe` | `name`, `opentlv-probe`, and the `version` of the Probe package |
| `reproduction` | `command`, the command line that ran Probe, or `null` when the Python API built the report; `python`, the Python version; `platform`, the value of `sys.platform`; and `dependencies`, the versions of the runtime dependencies |
| `corpus` | The snapshot: `path` as given, the resolved `root`, the `collection`, `conformance_evidence`, `usable`, `files`, and `defects` |
| `selection` | The named `cases`, `include_deprecated`, the number of selected `checks`, and the `excluded` cases with their reason |
| `implementations` | One element for each adapter session, empty when the collection is unusable |
| `ci` | `result`, `exit_code`, and `reasons` |

`corpus.files` records the SHA-256 of the raw bytes of `registry.json` and
of the collection's lifecycle log, or `null` for a file that cannot be
read. `corpus.defects` lists each Corpus defect with its `path`, `code`,
`message`, and, when it concerns one case, `case_id`. The definition
digest of each executed case is recorded with its check.

## Implementations

Each element of `implementations` records one adapter session:

| Member | Content |
| --- | --- |
| `adapter`, `implementation` | `name`, `version`, and optional `revision` from the handshake, or `null` without a valid handshake |
| `command` | The adapter `program` and `arguments`; `environment`, `inherited` or `replaced`, without the values; and `working_directory`, or `null` for Probe's |
| `session` | The session `status` and `detail`; the `protocol` versions `offered` and `selected`; the process `containment`; the effective `controls`; the adapter's `exit_status` and whether Probe `terminated` it; and the retained end of standard error |
| `handshake` | The handshake record as the adapter wrote it, or `null` |
| `counts` | The counts below |
| `checks` | One element for each selected check, ordered by check ID |

The session statuses are those of the Python API: `completed`,
`start-failed`, `handshake-failed`, `terminated`, `exit-failed`, and
`harness-error`. The controls are `handshake_timeout_ms`,
`response_timeout_ms`, and `exit_timeout_ms` in milliseconds, and
`record_limit` and `stderr_limit` in bytes. `stderr` has the retained
`text`, decoded as UTF-8 with replacement characters, the `size` of
everything that standard error carried, and whether it was `truncated`.
Standard error is diagnostic only.

Probe counts the checks of each implementation itself:

| Count | Checks |
| --- | --- |
| `selected` | Selected for the session |
| `attempted` | Whose request Probe sent |
| `judged` | With the verdict `pass` or `fail` |
| `pass`, `fail`, `unsupported`, `not_applicable`, `error` | With that verdict |
| `undeclared_limit`, `support_conflict` | With that flag |

Probe does not group checks by domain or by any other Corpus metadata.

## Checks

Each element of `checks` records one check:

| Member | Content |
| --- | --- |
| `check_id`, `case_id`, `key` | The identity of the check: the case ID and the assertion key |
| `digest` | The verified current definition digest of the case |
| `state` | The projected lifecycle state, `active` or `deprecated` |
| `request`, `requires` | The request and the required capabilities of the assertion |
| `expect` | The `expect` member of the assertion, unchanged |
| `support` | The support decision, `applicability` and `detail`, or `null` without a valid handshake |
| `request_id` | The opaque ID of the request, or `null` when none was sent |
| `execution` | The execution `status` and its `detail` |
| `response` | The valid response record as the adapter wrote it, with the observation and its diagnostics, or `null` |
| `undeclared_limit`, `support_conflict` | See [unsupported checks](#unsupported-checks-limits-and-conflicts) |
| `verdict`, `reason_match`, `differences`, `disposition` | See [evaluation](#evaluation) |

The check ID and the definition digest keep each result attributable after
a revision of the case, as the Corpus requires.

## Reproducibility

A report contains no time stamps and no durations, and Probe writes its
members in a fixed order with fixed formatting. The same snapshot,
selection, adapter, and observations yield the same report, except for the
diagnostics that the adapter writes, such as standard error, and the
fields of `reproduction` and `corpus` that describe the machine. To
reproduce a test execution, use the recorded command line, Probe version,
and adapter command with a snapshot whose `corpus.files` hashes and check
digests are the same.

## Versioning and compatibility

- **Versions.** The report version is a positive integer, part of the
  schema identity `urn:opentlv:probe:schema:report:<version>`.
- **Incompatible changes.** Because the objects are closed, any change to
  the members or the values of the report, including a new optional
  member or a new value, such as a new finding disposition, needs a new
  report version. A consumer must check `schema` and reject an identity
  that it does not support.
- **Before the first release.** Probe has no release yet. Until a release
  writes version 1, a correction to version 1 is still possible. Each one
  is listed in the changelog, and a consumer that pins a Probe revision
  keeps the exact schema of that revision.

[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119
[adapter protocol]: adapter-protocol.md
[consumer contract]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/architecture.md#consumer-contract
[known-defect declaration contract]: known-defects.md
[report schema]: ../src/opentlv_probe/report/schemas/report-1.schema.json

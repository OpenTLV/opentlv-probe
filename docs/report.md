<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Report

Report versions 5 and 6 record the [known-defect declarations](#known-defect-declarations)
and [request groups](#formats-and-requests) of an execution. Version 6 also records
the [sessions of an execution](#sessions-of-an-execution), and version 7 the
[execution of a plan](#execution-of-a-plan). With this document and the
[report schemas](#published-files), a consumer such as TestLab can validate
and read a report without reading Probe source code.

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Overview](#overview)
- [Published files](#published-files)
- [Writing a report](#writing-a-report)
- [Five separate results](#five-separate-results)
- [Evaluation](#evaluation)
- [CI result and exit code](#ci-result-and-exit-code)
- [Document](#document)
- [Implementations](#implementations)
- [Checks](#checks)
- [Formats and requests](#formats-and-requests)
- [Known-defect declarations](#known-defect-declarations)
- [Sessions of an execution](#sessions-of-an-execution)
- [Execution of a plan](#execution-of-a-plan)
- [Reproducibility](#reproducibility)
- [Versioning and compatibility](#versioning-and-compatibility)

## Overview

`opentlv-probe run` loads one collection of a Corpus snapshot, selects its
checks, runs them in one session of an adapter, as the
[adapter protocol] specifies, or on request in
[more than one](#sessions-of-an-execution), evaluates every observation, and writes one
report. The report records the evidence of every selected check, the
adapter and implementation identities, the effective execution controls,
and the CI result, which is also the exit code of the command.

Probe writes a report for every test execution that reaches the snapshot,
including one whose collection is unusable or whose adapter fails. It
writes no report for command-line misuse, and never writes a report that
is invalid against its schema.

## Published files

| Execution | Report schema |
| --- | --- |
| Single adapter process | [Version 5](../src/opentlv_probe/report/schemas/report-5.schema.json) |
| Isolation, continuation or resource controls | [Version 6](../src/opentlv_probe/report/schemas/report-6.schema.json) |
| Execution plan, with `run-plan` | [Version 7](../src/opentlv_probe/report/schemas/report-7.schema.json) |

All reports record the complete request groups, the selected descriptors and the
known-defect document when supplied. Each usable snapshot has a manifest of the
raw file hashes in `corpus.files`. The SHA-256 of the UTF-8 canonical JSON object
mapping each path to its hash is `corpus.snapshot.sha256`. A matching Git checkout
also records its commit and any matching release tag. Each check has a separate
definition digest. See the [upgrade guide](release-scoped-upgrade.md).

## Writing a report

```sh
opentlv-probe run --corpus path/to/opentlv-corpus --report report.json -- path/to/adapter --option
```

| Option | Effect |
| --- | --- |
| `--corpus DIR` | The directory of the Corpus snapshot. Required |
| `--collection NAME` | `conformance`, the default, or `example`. Example cases are never conformance evidence |
| `--case ID` | Consider only the named case. Repeat it to name several. The lifecycle rules still apply |
| `--request`, `--format`, `--rules`, `--tag`, `--required-capability` | Select checks by their [request or metadata](selection.md) |
| `--include-deprecated` | Also select deprecated cases |
| `--known-defects FILE` | The [known-defect document][known-defect declaration contract] to apply. The report records the declaration document and its hash |
| `--report-version N` | Write [version 5](#formats-and-requests) or [version 6](#sessions-of-an-execution), with or without `--known-defects`. No other version can be requested |
| `--isolation MODE`, `--restart-budget N` | Run the checks in [more than one session](adapter-isolation.md#options). Selects version 6 |
| `--cpu-time-limit SECONDS`, `--memory-limit MIB`, `--best-effort-limits` | [Limit](adapter-isolation.md#resource-limits) each session. Selects version 6 |
| `--report FILE` | The file to write the report to, or `-` for standard output. Required. Its directory must exist |
| `--handshake-timeout SECONDS` | The handshake timeout, 30 by default |
| `--response-timeout SECONDS` | The timeout for each response, 30 by default |
| `--exit-timeout SECONDS` | The timeout for the exit after the end of input, 10 by default |

Everything after `--` is the adapter command: the program and its
arguments. Probe starts it directly, without a shell, with Probe's
environment and working directory. Standard error lists Corpus defects,
excluded cases, the session status, or for version 6 the
[execution](adapter-isolation.md#output), a summary of the counts, each selected
[combination without a judged check](#combinations-without-a-judged-check),
and the CI result. With `--known-defects`, the summary also counts known and
unresolved findings, followed by one line for each stale declaration and
each declaration without evidence, and a summary of the declaration
outcomes. Standard output is empty unless the report is written to it.

Probe reads and validates the known-defect document before it loads the
snapshot or starts the adapter. A document that cannot be read or that the
contract refuses is command-line misuse: Probe names the file and the
`InvalidKnownDefects` code on standard error, exits with status 2, and
writes no report.

## Five separate results

The report keeps five results apart, so that no result is inferred from
another:

| Result | Member | Values | Scope |
| --- | --- | --- | --- |
| Execution status | `execution.status` | `completed`, `unsupported`, `not-applicable`, `bad-request`, `protocol-error`, `crashed`, `timeout`, `harness-error`, `not-run`, and from version 6 `resource-limit` | Check |
| Conformance verdict | `verdict` | `pass`, `fail`, `not-applicable`, `unsupported`, `error` | Check |
| Reason match | `reason_match` | `exact`, `ancestor`, `mismatch`, `unavailable`, or `null` | Check |
| Finding disposition | `disposition` | `unresolved`, `known`, or `null` | Check |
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
| `bad-request`, `protocol-error`, `crashed`, `timeout`, `resource-limit`, `harness-error`, `not-run` | `error` |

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

A failed check is a finding. A check that does not fail has the
disposition `null`. A finding is `known` when a reviewed declaration
matches it, as the [known-defect declaration contract] specifies, and
`unresolved` otherwise. A known finding keeps
its verdict `fail`, its response, its reason match, and its differences.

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
| `session-failed` | An adapter session did not complete, as its `session.status` records. In version 6, see [sessions of an execution](#sessions-of-an-execution), and in version 7 [execution of a plan](#execution-of-a-plan) |
| `execution-error` | A check has the verdict `error` |
| `support-conflict` | A check has a support conflict |
| `no-judged-checks` | An implementation has no judged check, or no adapter ran; this includes an empty selection and selections that are all unsupported or not applicable |
| `stale-declaration` | a required declaration is `stale` |
| `missing-evidence` | a required declaration has the outcome `missing-evidence` |
| `unresolved-mismatch` | A check has an unresolved finding |

The CI result follows from the reasons:

| `ci.result` | Exit code | When |
| --- | --- | --- |
| `failure` | 1 | Any reason other than `unresolved-mismatch`: failed execution or insufficient evidence |
| `mismatch` | 3 | Only `unresolved-mismatch` |
| `success` | 0 | No reason: successful, judged execution |

An execution failure therefore takes precedence over a mismatch, and
`ci.reasons` still lists `unresolved-mismatch` when a failure hides it.
A known finding is not an unresolved mismatch, so a test execution whose
findings are all known, without any other reason, succeeds. No declaration
tolerates a reason other than `unresolved-mismatch`. Exit code 2 means
command-line misuse, such as a missing option, a case ID that the
collection does not contain, a snapshot path that is not a directory, a
report path whose directory does not exist, or a known-defect document
that cannot be read or is invalid; then Probe writes no report. Exit code 1 is also used when the report cannot be
written, or is invalid against its schema and therefore not written.

The CI result does not say which formats or requests were judged. One
judged check is enough for `success`, also when every check of another
format is unsupported. The
[groups](#formats-and-requests) of version 5 and the summary on standard
error show that. They never change the CI result.

A deprecated case is still correct and is judged like an active one when
it is selected. Invalid cases are never selected or executed. A report of
the example collection has `conformance_evidence` `false`: its CI result
follows the same rules, but it never states conformance.

## Document

The top-level members of a report:

| Member | Content |
| --- | --- |
| `schema` | The [schema identity](#overview) of the report version |
| `probe` | `name`, `opentlv-probe`, and the `version` of the Probe package |
| `reproduction` | `command`, the command line that ran Probe, or `null` when the Python API built the report; `python`, the Python version; `platform`, the value of `sys.platform`; and `dependencies`, the versions of the runtime dependencies |
| `corpus` | The snapshot: `path` as given, the resolved `root`, the `collection`, `conformance_evidence`, `usable`, `files`, and `defects` |
| `selection` | The named `cases`, `include_deprecated`, the selected `requests`, the number of selected `checks`, and the `excluded` cases with their reason. With a metadata filter, `cases` and `requests` have [what it selected](selection.md#reports) |
| `known_defects` | the [known-defect document](#document-of-declarations). In version 5, `null` when none was given |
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
| `groups`, `not_judged` | From version 5: the [results of each format and request](#formats-and-requests) |
| `declarations` | the [outcome of each declaration](#outcomes-in-each-session) in this session |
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
| `known`, `unresolved` | failed checks with that disposition. Together they equal `fail` |

Version 5 also has these counts for each
[format and request](#formats-and-requests). Probe does not group checks
by domain or by any other Corpus metadata.

## Checks

Each element of `checks` records one check:

| Member | Content |
| --- | --- |
| `check_id`, `case_id`, `key` | The identity of the check: the case ID and the assertion key |
| `digest` | The verified current definition digest of the case |
| `state` | The projected lifecycle state, `active` or `deprecated` |
| `standard` | From version 5: `normative.standard` of the case, `ref` and `rules`, unchanged |
| `request`, `requires` | The request and the required capabilities of the assertion |
| `expect` | The `expect` member of the assertion, unchanged |
| `support` | The support decision, `applicability` and `detail`, or `null` for a check that is `not-run`, as every check is without a valid handshake |
| `request_id` | The opaque ID of the request, or `null` when none was sent |
| `execution` | The execution `status` and its `detail` |
| `response` | The valid response record as the adapter wrote it, with the observation and its diagnostics, or `null` |
| `undeclared_limit`, `support_conflict` | See [unsupported checks](#unsupported-checks-limits-and-conflicts) |
| `verdict`, `reason_match`, `differences`, `disposition` | See [evaluation](#evaluation) |
| `declaration` | the index of the declaration in scope for the check, whatever its outcome, or `null` when no declaration is in scope |

The check ID and the definition digest keep each result attributable after
a revision of the case, as the Corpus requires.

## Formats and requests

An implementation can support one format of a standard and not another, or
only some requests of a format. Report version 5 states the results of
each separately, so that a reader needs no Corpus checkout to tell them
apart.

A combination is the `ref` and `rules` of `standard` together with the
`operation`, `strictness`, and `view` of `request`. Probe takes the
combinations from the selected checks and knows none of them itself.

### Groups

`groups` of each implementation has one element for each combination of its
checks:

| Member | Content |
| --- | --- |
| `standard` | `ref` and `rules` |
| `request` | `operation`, `strictness`, and `view` |
| `counts` | Every [count](#implementations) of the session, for the checks of this combination only |

The elements are in ascending order of `ref`, `rules`, `operation`,
`strictness`, and `view`, compared by code point. Each check belongs to
exactly one group, so the groups add up to `counts` of the session, whose
meaning does not change. A session without checks has no groups.

### Combinations without a judged check

`not_judged` lists the `standard` and `request` of every group whose
`judged` is 0, in the order of `groups`. It is empty when every combination
has a judged check. The counts of the group tell why: its checks are
unsupported, not applicable, or errors. A combination that is not listed can
still have checks that were not judged.

A combination in this list is neither a pass nor a failure, and it does not
affect the CI result. When no combination has a judged check, the reason
`no-judged-checks` applies as in every version.

`run` also writes one line for each of these combinations to standard error,
for every report version. For example, for an adapter that supports only one
view of a second format:

```text
summary: 641 selected, 77 attempted, 77 judged, 77 passed, 0 failed, 564 unsupported, 0 not applicable, 0 errors
not judged: urn:opentlv:corpus:standard:fixed flat decode strict sequence: 410 selected, 410 unsupported
not judged: urn:opentlv:corpus:standard:fixed:2 flat lookup strict any: 77 selected, 77 unsupported
not judged: urn:opentlv:corpus:standard:fixed:2 flat lookup strict first: 77 selected, 77 unsupported
result: success (exit code 0); reasons: none
```

### Validating groups

A schema cannot compare the groups with the checks. A report from version 5 is
valid only when these rules hold for each implementation:

1. `groups` has exactly the combinations of `checks`, in ascending order.
2. The `counts` of each group are those of its checks.
3. For each count, the groups add up to `counts` of the session.
4. `not_judged` has exactly the combinations of the groups whose `judged` is
   0, in the same order.

`report_error` checks these rules too.

## Known-defect declarations

The report records the known-defect document of the test execution,
the outcome of each of its declarations in each session, and the
declaration in scope for each check. The
[known-defect declaration contract] defines the document, the matching
rules, and the outcomes. Declarations never change the evidence: every
member of a check other than `disposition` and `declaration` is the same as
in the same run without declarations.

### Document of declarations

`known_defects` records the document as Probe read it:

| Member | Content |
| --- | --- |
| `path` | The document file as given on the command line, or `null` when the Python API built the report |
| `schema` | The schema identity of the document, `urn:opentlv:probe:schema:known-defects:2` |
| `sha256` | The SHA-256 of the raw bytes of the document |
| `declarations` | Every declaration, in document order, with the members of the contract: `finding`, `implementation`, `check_id`, `digest`, `descriptor`, `snapshot_sha256`, `observation`, `review`, and `required` |

A declaration is identified by its index, its position in
`known_defects.declarations`, counted from 0. Probe copies the finding
reference unchanged and never resolves it. An empty document is valid:
its declaration list is empty. `known_defects` is `null`
when no document was given, which differs from a document without
declarations. In both cases, `declarations` of each implementation is empty,
`declaration` of each check is `null`, and `known` is 0.

### Outcomes in each session

`declarations` of each implementation has one element for each declaration,
in document order, including the declarations out of scope:

| Member | Content |
| --- | --- |
| `index` | The index of the declaration |
| `outcome` | `matched`, `stale`, `missing-evidence`, or `out-of-scope` |
| `cause` | For a `stale` declaration, `digest-changed`, `passed`, or `observation-changed`; otherwise `null` |

Each session matches every declaration separately. Without a valid
handshake, every declaration is `out-of-scope`. A declaration for another
implementation, or for a check that the selection does not contain, is
`out-of-scope` and never affects the CI result.

### Declaration of a check

At most one declaration is in scope for each check of a session. The
check's `declaration` is its index, whatever its outcome, so that a
consumer can tell a known finding from a proposed match, a stale
declaration, or missing evidence. A check whose `disposition` is `known`
always has a `declaration`. Consumers must not infer the disposition from
the declaration; the report records both.

### Validating declaration references

A schema can check the form of each index, but not what it refers to. A
report is valid only when it is valid against its schema and
these references hold for each implementation:

1. `declarations` has one element for each declaration of
   `known_defects.declarations`, and the `index` of each element is its
   position.
2. A declaration whose outcome is not `out-of-scope` names the
   `implementation` of the session, member by member, and its `check_id`
   is the ID of one of the session's checks. No two such declarations name
   the same check ID.
3. The `declaration` of each check is the index of the declaration in scope
   for its check ID, or `null` when there is none.
4. The `disposition` of a check is `known` exactly when its declaration is
   `matched` and reviewed. Because only a failed check can be `known`, a
   matched, reviewed declaration always belongs to a failed check.

`report_error` of the experimental Python API checks the schema and these
references, and names the JSON Pointer of the first violation. A consumer
that validates a report with the schema alone must check the references
itself. Neither check evaluates the evidence again: whether an outcome
follows from the digest, the verdict, and the observation of its check is
decided by the [matching rules][known-defect declaration contract], which
`report_error` does not apply. The
[offline report reader](report-reader.md) compares the recorded outcomes,
verdicts, counts, and CI result with the recorded evidence.

## Sessions of an execution

An execution can use more than one adapter session, as
[adapter isolation](adapter-isolation.md) specifies: a session for each check, or
a new session after a failed one. Version 6 records it with one element of
`implementations`, whose counts, groups, declaration outcomes, and checks cover
all of its sessions. Every selected check still has exactly one record.

Version 6 has the members of version 5 with these changes. The
[session evidence](adapter-isolation.md#session-evidence) defines the new ones:

| Place | Change |
| --- | --- |
| `implementations` | `session` is removed. `isolation`, `protocol`, `containment`, `controls`, and `sessions` are new, and `handshake` is the reference handshake |
| `counts`, also of each group | `not_run`, the checks with the status `not-run`, is new. They also count as `error` |
| `checks` | `session`, the index of the session that sent the check, or `null`, is new |
| `execution.status` | `resource-limit` is new |

The reason `session-failed` applies when the stop reason is not `finished`, any
session did not complete, or the cleanup of any session is `unconfirmed`. A later
session that passes therefore never hides an earlier failure. `no-judged-checks`
is decided over all sessions together.

Declarations are matched once for the execution, with the identity of the reference
handshake. A check that failed to execute or was not run is no evidence for its
declaration.

`report_error` checks the schema, the declaration references, and the groups. The
[offline report reader](report-reader.md#sessions-of-version-6-reportsession) also
compares the sessions with the checks and with each other.

## Execution of a plan

`run-plan` runs the groups of an [execution plan](execution-plan.md) in separate adapter
sessions, one after the other or several at the same time. Version 7 records it with one
element of `implementations`, whose counts, groups, declaration outcomes, and checks cover
all groups of the plan. Every planned check has exactly one record, in the order of check
IDs, whatever the order in which the groups ended.

Two kinds of groups are in this report: `groups` has the counts of each
[format and request](#formats-and-requests), and `plan_groups` the sessions of each group
of the plan.

Version 7 has the members of version 6 with these changes:

| Place | Change |
| --- | --- |
| The report | `plan` is new: the `path` as given, or `null` from the Python API; the `sha256` of the raw bytes; and `document`, the complete plan |
| `implementations` | Always one element. `workers`, `stop`, and `plan_groups` are new, and `sessions` is removed |
| `isolation` | Only the requested `mode` and `restart_budget`, which apply to each group |
| `controls` | `cpu_time` and `memory` are the limits as decided before the first group |
| `handshake` | The reference of all groups: the valid handshake of the first session of the first group |
| `checks` | `plan_group`, the index of the group, is new. `session` is an index in the sessions of that group |

`workers` is the bound that was given, not a number of adapters that Probe observed. `stop`
has the `reason`, `finished`, `group-failed`, or `cancelled`, and its `detail`, as
[running a plan](execution-plan.md#when-a-group-fails) specifies.

`plan_groups` has one element for each group, in the order of `plan.document.groups`:

| Member | Content |
| --- | --- |
| `stop` | The `reason` and `detail` of the [stop](adapter-isolation.md#transitions) of this group, or `null` when it was not started |
| `interruption` | `cancelled` when the caller ended the group, `probe-failed` when a defect in Probe ended it, or `null` |
| `restarts_used` | The restarts in this group |
| `limits` | `cpu_time` and `memory` in effect for the group, in the form of `controls`, or `null` when it was not started |
| `sessions` | The sessions of the group, in the form of [version 6](adapter-isolation.md#session-evidence) |

After `probe-failed`, Probe does not know which of the remaining checks it sent. They are
`harness-error` without a request, which no other report permits.

The reason `session-failed` applies when the stop reason of the plan or of a group is not
`finished`, a session did not complete, or a cleanup is `unconfirmed`. `no-judged-checks`
is decided over all groups together.

The report must agree with the plan that it contains. The
[offline report reader](report-reader.md#plan-of-version-7-reportplan) checks this, and
[run a recorded plan again](execution-plan.md#run-a-recorded-plan-again) describes what
the report can and cannot reproduce.

## Reproducibility

A report contains no time stamps and no durations, and Probe writes its
members in a fixed order with fixed formatting. The same snapshot,
selection, known-defect document, adapter, and observations yield the same
report, except for the diagnostics that the adapter writes, such as
standard error, and the fields of `reproduction`, `corpus`, and
`known_defects` that describe the machine, such as paths. To reproduce a
test execution, use the recorded command line, Probe version, and adapter
command with a snapshot whose `corpus.files` hashes and check digests are
the same, and a known-defect document with the same
`known_defects.sha256`. The recorded commands and paths are data: check
them before you use them. The [replay](replay.md) specification defines which
of this evidence can be verified, and what a report does not record. The
[report comparison](report-comparison.md) specification defines how reports of
different runs are compared.

## Versioning and compatibility

- **Versions.** The report version is a positive integer, part of the
  schema identity `urn:opentlv:probe:schema:report:<version>`.
- **Incompatible changes.** Because the objects are closed, any change to
  the members or the values of the report, including a new optional
  member or a new value, such as a new finding disposition, needs a new
  report version. A consumer must check `schema` and reject an identity
  that it does not support.
Use version 5 for single-session replay and comparison. Version 6 retains the
individual process and resource evidence for inspection, and version 7 also the
plan and its groups. Historical reports require
the matching pinned tools listed in the [upgrade guide](release-scoped-upgrade.md).

[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119
[adapter protocol]: adapter-protocol.md
[consumer contract]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/architecture.md#consumer-contract
[known-defect declaration contract]: known-defects.md

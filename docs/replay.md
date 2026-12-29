<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Run provenance and replay

This document specifies how Probe verifies the inputs of a recorded run and
runs its checks again: which evidence a [report](report.md) of version 1, 2,
or 3 provides, when each part can be verified, how a full or a focused replay
runs, and what its result means ([#68], part of [#48]).

Probe implements the commands `preflight` ([#69]) and `replay` with its
record ([#70]). The [replay guide](replay-guide.md) shows full and focused
replays with examples that you can run ([#71]).

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Terms](#terms)
- [Principles](#principles)
- [Evidence states](#evidence-states)
- [Verification stages](#verification-stages)
- [Evidence](#evidence)
- [Scope](#scope)
- [Adapter command](#adapter-command)
- [Comparing checks](#comparing-checks)
- [Result of a replay](#result-of-a-replay)
- [Commands and exit codes](#commands-and-exit-codes)
- [Replay record](#replay-record)
- [Session state](#session-state)
- [Gaps of the report versions](#gaps-of-the-report-versions)
- [Examples](#examples)
- [Compatibility](#compatibility)

## Terms

| Term | Meaning |
| --- | --- |
| Source report | The saved report whose run is replayed |
| Supplied input | A snapshot, a known-defect document, or an adapter command that the user names for the replay |
| Preflight | The verification of the source report and the supplied inputs before an adapter starts |
| Fresh report | The report of the new run, an ordinary report with its own CI result |
| Replay record | The separate document that compares both reports |

## Principles

- **The source report is only read.** Probe reads it once, never changes it,
  and identifies it by the SHA-256 of its bytes.
- **Recorded text is data.** Probe never executes, opens, or resolves a
  command, path, reference, or diagnostic of the source report, and never
  uses one as a default. The user supplies every input explicitly.
- **Known, or stated as unknown.** Evidence that the report does not record
  is never treated as verified.
- **One execution path.** A replay uses the bounds, the
  [safeguards](execution-boundary.md#pre-launch-safeguards), the evaluation,
  and the CI policy of `run`.
- **Reproduced is not passed.** A reproduced mismatch still has the verdict
  `fail`. The replay result and the CI result are separate.

A replay does not download, build, or install anything. It repeats one run
with the same inputs and does not compare arbitrary reports.

## Evidence states

Each item of [evidence](#evidence) has one state:

| State | Meaning |
| --- | --- |
| `verified` | The report records the item, and the supplied or observed value equals it |
| `changed` | Both values exist and differ |
| `missing` | The report records the item, but the user did not supply it, or the supplied input does not contain it |
| `unavailable` | The source report does not record the item, so nothing can verify it |
| `unchecked` | Nothing compared the item, because the replay ended before the stage that verifies it or another item prevents the comparison. A preflight leaves every later item `unchecked` that the source report records |

`missing` is a gap of the supplied inputs, which the user can close.
`unavailable` is a gap of the source report, which nobody can close
afterwards. An absence can itself be recorded: a source run without a
known-defect document is `verified` when none is supplied, and `changed`
when one is.

An item is either **required** or **informational**. Only required items
affect the result. Informational items are always shown with their state,
because they can explain a changed observation.

## Verification stages

| Stage | Verifies | Adapter |
| --- | --- | --- |
| 1. Source | The report is valid for the [offline reader](report-reader.md) and can be replayed | Not started |
| 2. Preflight | The snapshot, the checks in scope, and the known-defect document | Not started |
| 3. Handshake | The adapter and implementation identities | Running |
| 4. After the run | The session, the observations, and that the snapshot files did not change during the run | Ended |

- Stage 1 stops at an invalid or unsupported report, with the
  [diagnostics](report-reader.md#diagnostics) of the reader.
- Stage 2 finds every problem before it stops. The replay is **refused**, and
  no adapter starts, when a required item is `missing` or `changed`, or when
  a check is [not eligible](#eligibility). There is no option to override it.
  To test with other inputs, use `run`.
- An `unavailable` required item does not refuse the replay, but the result
  can then not be `reproduced`.
- Stage 3 verifies the handshake that the session recorded. A changed identity
  does not end the session: its observations are valid evidence for the
  identity that the fresh report names, but they do not reproduce the source.

## Evidence

### Required items

| Item | Recorded in | Stage | Verified when |
| --- | --- | --- | --- |
| Source session | `implementations` | 1 | There is exactly one session, with at least one check. Otherwise the replay is refused |
| Collection | `corpus.collection`, `corpus.usable` | 2 | The snapshot has a usable collection of that name |
| Snapshot files | `corpus.files` | 2, 4 | The SHA-256 of the raw bytes of the registry and of the lifecycle log are equal, before the run and in the fresh report |
| Selection | `selection` | 2 | Full replay only: the recorded policy selects exactly the recorded checks, and excludes the same cases for the same reasons |
| Corpus defects | `corpus.defects` | 2 | Full replay only: the same defects, compared by `path`, `code`, and `case_id` |
| Check definition | `digest`, `state`, `request`, `requires`, and `expect` of each check, and `standard` in version 3 | 2 | The case of the snapshot has the same verified digest and state, and its assertion has the same members |
| Check result | `execution.status` of each check | 2 | The status is not `not-run`. Otherwise the item is `unavailable`: there is no result to reproduce |
| Known-defect document | `known_defects` | 2 | The SHA-256 of the raw bytes and the declarations are equal, or neither run has a document |
| Adapter identity | `adapter` | 3 | `name`, `version`, and `revision` are equal |
| Implementation identity | `implementation` | 3 | `name`, `version`, and `revision` are equal |

- **Digests and members.** A valid source report can have been changed
  consistently, which the reader cannot detect. Comparing the members as well
  as the digest finds a check whose recorded expectation is not the one that
  its digest identifies.
- **Snapshot files.** Any change to the registry or the lifecycle log makes
  the item `changed`, also when it does not concern a check in scope. The run
  is then not a replay of the same snapshot.
- **Unusable collection.** The collection is `missing` when the snapshot has
  no registry or no lifecycle log, and otherwise `changed`. Probe loads no
  case of such a collection, so the selection and the check definitions stay
  `unchecked`.
- **Unrecorded hashes.** The hash of a snapshot file is `unavailable` when the
  report has `null`, no entry, or contradicting entries for it. Probe reads
  only its own two paths and never a recorded one.
- **Missing cases.** A check or case that the snapshot does not contain is
  `missing`. A check whose case the loader refuses as defective or
  unsupported is `changed`.
- **Known-defect document.** Version 1 has no `known_defects`, because a run
  with a document never writes version 1. In version 3, `null` states the
  same. Probe compares the hash before it parses the document. When the
  source report has a document, the user must supply it, also when no
  declaration concerns the scope. Probe must not rebuild it from the
  recorded declarations.
- **Identities.** They are compared by exact string equality, as
  [declarations](known-defects.md#implementation-identity) are. A `revision`
  on one side only is a change. An identity is `unavailable` when the source
  run had no valid handshake. The adapter declares its identity itself:
  Probe does not verify the binary behind it.

### Informational items

| Item | Recorded in | Stage | Note |
| --- | --- | --- | --- |
| Probe, Python, platform, and dependencies | `probe`, `reproduction` | 2 | Another version or platform is `changed`. The reader has already checked that the recorded verdicts follow from the evidence under the rules of the running Probe |
| Execution controls | `session.controls` | 2 | See [adapter command](#adapter-command) |
| Adapter command | `command` | 2 | The program and the arguments, compared as text. Paths usually differ between machines |
| Command line of the source run | `reproduction.command` | 1 | `unavailable` when it is `null`, because the Python API built the report. Shown only |
| Paths | `corpus.path`, `corpus.root`, `known_defects.path` | 1 | Shown only |
| Revision | `revision` of each identity | 3 | `unavailable` when neither handshake declares one. The version alone may not identify the build |
| Protocol and declared support | `session.protocol.selected`, `handshake` | 3 | A different declaration also shows as changed checks where it matters |

An item that is shown only is never compared, so its state is `unchecked` or
`unavailable`.

### Eligibility

A check is eligible when the lifecycle rules of `run` permit it in the
supplied snapshot. An invalidated case is never replayed, whatever the source
report says: its old result is not conformance evidence. A case that was
deprecated after the source run has a changed state and is refused too. A
deprecated check is eligible when the source run included deprecated cases.

A check of the example collection can be replayed. The fresh report then has
`conformance_evidence` `false`, like the source report.

## Scope

| | Full replay | Focused replay |
| --- | --- | --- |
| Checks | Every check of the source report, in the same order | The one check that `--check` names |
| Session | One new session | One new session with at most one request |
| Fresh report | `selection` as in the source report | `selection.cases` has the case of the check, `selection.checks` is 1, and `selection.excluded` is empty |
| Statement | About the recorded run | Only about this check |

The user names a check by its ID. Its digest comes from the source report, so
the pair identifies the exact definition.

- **Report version.** The fresh report has the version of the source report.
- **CI result.** The fresh report has its own CI result for its own scope. For
  example, a focused replay of an unsupported check has the reason
  `no-judged-checks`, although the source run succeeded.
- **Declarations.** The fresh report records the whole known-defect document,
  with the same hash. The [matching rules](known-defects.md#scope) already
  limit it to the selection: a declaration of another check is `out-of-scope`,
  so it is never stale and never missing evidence.
- **Not coverage.** `selection` names cases, not checks. The fresh report of a
  focused replay does not say that other assertions of the case were left
  out; the [replay record](#replay-record) does. Such a report must not be
  used as evidence for the whole case.
- **Replaying a focused report.** The recorded policy can select more checks
  than such a report has. A full replay of it is then refused with a changed
  selection. Name the check with `--check` instead.

## Adapter command

The user must give the adapter command after `--`, as for `run`. Probe starts
it without a shell, with its own environment and working directory. When it
is not given, the command is misuse, and Probe must not fall back to the
recorded one.

A report can come from anyone. Its `command` and `reproduction.command` can
name any program, and its text can contain shell syntax or terminal control
characters. Probe therefore shows them only as
[escaped strings](report-reader.md#text-from-the-report), labeled as recorded
data, and must not print them as a command to copy.

The timeouts have the options and the defaults of `run`. The controls of the
source report are not applied, because an untrusted report could then raise
the bounds of the execution. Probe shows each control that differs, so that
the user can choose the same timeouts.

## Comparing checks

Probe compares the recorded evidence of each check in both reports. The
compared evidence is:

- `support.applicability` and `execution.status`;
- `status`, `observation`, `cause`, and `limit` of `response`, by canonical
  JSON, where an absent member equals only an absent member.

The definition of the check is verified, so equal evidence gives the same
`verdict`, `reason_match`, and `differences`.

Execution errors are the statuses with the verdict `error`. The first row that
applies decides:

| Source | Fresh | Comparison |
| --- | --- | --- |
| `not-run` | Any | `not-comparable` |
| An execution error | The same status | `failure-repeated` |
| Any | An execution error | `execution-failed` |
| An execution error | Any other status | `changed` |
| Any other status | The same evidence | `reproduced` |
| Any other status | Other evidence | `changed` |

- **Kinds of change.** A `changed` check lists which of `support`, `status`,
  `response`, `reason_match`, and `verdict` differ. An observation can change
  while the verdict stays the same, for example a rejection with another
  reason. That is still a change.
- **Repeated failures.** Two crashes have no observation that could show the
  same cause. A repeated failure is therefore reported as such and never as
  `reproduced`.
- **Diagnostics.** `detail`, `native_code`, `support.detail`,
  `execution.detail`, and standard error never affect the comparison. Probe
  states separately whether the diagnostics of a check differ.
- **Not compared.** `request_id` is opaque and depends on the scope.
  `disposition` and `declaration` follow from the verdict, the identity, and
  the known-defect document.

## Result of a replay

Probe collects every reason that applies, in this order:

| Reason | Condition | Result |
| --- | --- | --- |
| `source-not-replayable` | The source report does not have exactly one session with a check | `unverified` |
| `input-missing` | A required item is `missing` | `unverified` |
| `input-changed` | A required item of stage 2 is `changed`, before the run or after it | `unverified` |
| `check-ineligible` | A check in scope is [not eligible](#eligibility) | `unverified` |
| `evidence-unavailable` | A required item is `unavailable`, including a check that is `not-comparable` | `unverified` |
| `identity-changed` | The adapter or implementation identity is `changed` | `unverified` |
| `execution-failed` | A check is `execution-failed`, or the fresh session did not complete and its status is not that of the source session | `unverified` |
| `failure-repeated` | A check is `failure-repeated`, or neither session completed and both have the same status | `unverified` |
| `session-changed` | Full replay only: the source session did not complete, and the fresh one did | `changed` |
| `check-changed` | A check is `changed` | `changed` |

| Result | When | Meaning |
| --- | --- | --- |
| `unverified` | Any reason with that result | The replay does not show whether the recorded result still holds |
| `changed` | Otherwise, any reason | With verified inputs and identities, the outcome differs |
| `reproduced` | No reason | Every check in scope gave the recorded evidence again, with every required item `verified` |

`unverified` takes precedence, as an execution failure takes precedence over a
mismatch in `run`. The reasons still list every change.

A focused replay does not compare a source session that failed with a fresh one
that completed, because another check may have caused the failure.

`reproduced` is a statement about recorded evidence. It does not prove that
the same binary ran, that the implementation is deterministic, or that the
source report is authentic.

## Commands and exit codes

```sh
opentlv-probe preflight SOURCE --corpus DIR [--known-defects FILE] [--check ID]
opentlv-probe replay SOURCE --corpus DIR [--known-defects FILE] [--check ID] --report FILE --record FILE -- ADAPTER [ARGUMENT ...]
```

`preflight` runs stages 1 and 2, writes each item with its state to standard
output, and never starts a process. It takes no adapter command and no
timeouts, so these two informational items stay `unchecked`. The layout of
the output is for people and may change. `replay` runs all stages, writes the fresh
report to `--report` and the [replay record](#replay-record) to `--record`,
and writes the CI result and the replay result as separate lines to standard
error, after the evidence and the checks that differ. It also has the timeout
options of `run`. The collection, the policy,
and the report version come from the source report and have no option.

| Exit code | `preflight` | `replay` |
| --- | --- | --- |
| 0 | Every required item of stages 1 and 2 is `verified`, every check is eligible, and the source report records both identities | `reproduced` |
| 1 | Anything else, including an invalid or unsupported source report, or output that cannot be written | `unverified`, including a refused replay, an invalid or unsupported source report, or output that cannot be written |
| 2 | Command-line misuse | Command-line misuse |
| 3 | Never | `changed` |

The exit code of `replay` describes the reproduction and not conformance. A
reproduced mismatch exits with 0, while the CI result of its fresh report is
`mismatch` with the exit code 3. A CI job that decides conformance must use
`run`, or read `ci` of the fresh report.

Command-line misuse is decided before an adapter starts, and nothing is
written. It includes:

- a source report or known-defect document that cannot be read, and a
  document with the recorded hash that this Probe refuses;
- a snapshot path that is not a directory;
- a malformed check ID, or one that the valid source report does not contain;
- no adapter command after `--` for `replay`;
- an output path that is a directory or whose directory does not exist;
- an output that is the source report, the known-defect document, or the other
  output, also through a link, and `-` for both outputs.

An invalid source report takes precedence over a check ID that it does not
contain.

## Replay record

The fresh report stays an ordinary report, so it cannot say that it is a
replay. The replay record is a separate JSON document that ties both reports
together. It has these contents:

| Content | Members of evidence |
| --- | --- |
| Source report | SHA-256 of its bytes, its schema identity, and its path as given |
| Fresh report | The same, or `null` when none was written |
| Scope | Full or focused, and the ID and digest of a focused check |
| Sessions | The status of the source session and of the fresh one, each `null` when there is none. The source status is also `null` for a report with several sessions |
| Items | Each required and informational item with its stage, its state, the recorded and found values where they exist, and an explanation. The hashes of the snapshot files appear twice, for the stages `preflight` and `after-run` |
| Checks | The ID, digest, comparison, and kinds of change of each check in scope, and whether its diagnostics differ. There is none when the source report does not have exactly one session |
| Result | The result, every reason, and the exit code |

- The record has a schema identity of its own,
  `urn:opentlv:probe:schema:replay:1`, closed objects, no time stamps, and a
  fixed order. The package contains the schema as
  [`replay-1.schema.json`][replay schema]. Probe validates each record
  before it writes it.
- Probe writes the fresh report first and then the record with its hash. When
  the fresh report cannot be written, Probe writes no record.
- A refused replay of a valid source report writes a record without a fresh
  report, in which the comparison of every check is `null`. A file that already
  exists at `--report` is then left as it is, so read `fresh` of the record. An invalid or unsupported source report gives only diagnostics.
- `reproduction.command` of the fresh report has the command line of the
  replay. It is reproduction information and does not replace the record.

## Session state

The [adapter protocol](adapter-protocol.md#process-and-streams) requires that
an observation does not depend on earlier requests. Probe cannot verify this,
and a replay can expose a violation:

- A full replay sends the same requests in the same order in a new process, as
  long as the declared support is the same.
- A focused replay sends one request to a new process. Requests that preceded
  it in the source run are left out.

When a focused replay is `changed`, run a full replay. If that reproduces the
source, the check probably depends on earlier requests, which is a defect of
the adapter or the implementation. A focused replay that is `reproduced` says
nothing about the other checks.

Neither scope restores state outside of the process, such as files, caches,
environment variables, the load of the machine, or the time. A replay is one
more run: it can miss an intermittent result, and a timeout can depend on the
machine.

## Gaps of the report versions

These gaps limit what any replay can verify. This document does not change
the report contract:

| Gap | Versions | Consequence |
| --- | --- | --- |
| The edition and rule set of a check | 1, 2 | Taken from the snapshot, where the digest covers them |
| Groups and combinations without a judged check | 1, 2 | Not compared. Version 3 derives them from the checks |
| The known-defect document | 1 | None: version 1 means that no document was applied |
| Corpus revision, and hashes of the schemas | 1, 2, 3 | A changed schema is not detected when the snapshot still loads |
| Digests of cases that were not selected | 1, 2, 3 | A change to such a case is not detected. The lifecycle log names the digest of a case only from its first event on |
| `informative` of a case | 1, 2, 3 | Never affects a check, and is not part of the digest |
| Hash or build of the adapter and the implementation | 1, 2, 3 | Only the declared identities are compared |
| Values of environment variables, and Probe's working directory | 1, 2, 3 | A replay uses the current ones. With `environment` `replaced`, the source run used others |
| Exact build of Probe | 1, 2, 3 | Only the package version is recorded |
| Selection of single checks, and the origin of a replay | 1, 2, 3 | Recorded in the replay record |
| Time of the file hashes | 1, 2, 3 | `run` hashes the registry and the log when it builds the report, after the session. A replay hashes them before the run too |

The definition digests of the selected checks are not affected: Probe computes
them from the documents that it executes. Closing a gap in the report itself
needs a new [report version](report.md#versioning-and-compatibility).

## Examples

The names are the [reference runs](execution-boundary.md#reference-runs). With
unchanged inputs and the same adapter:

| Source | Scope | Replay | Fresh CI result |
| --- | --- | --- | --- |
| `success-v1` | Full | `reproduced`, 0 | `success`, 0 |
| `mismatch-v1` | Full | `reproduced`, 0 | `mismatch`, 3 |
| `known-defects-v2` | `demo.flat.000001/first`, one of two assertions | `reproduced`, 0. One declaration is `matched`, three are `out-of-scope` | `success`, 0, with the verdict `fail` |
| `success-v1` | `demo.flat.000009/decode`, which is unsupported | `reproduced`, 0 | `failure`, 1, `no-judged-checks` |
| `bad-request` | Full | `unverified`, 1, `failure-repeated` | `failure`, 1 |
| `crash-after-mismatch-v1` | Full | `unverified`, 1, `evidence-unavailable` for the `not-run` checks and `failure-repeated` | `failure`, 1 |
| `crash-after-mismatch-v1` | `demo.flat.000001/sequence`, which crashed as the second request | `changed`, 3: as the first request, it does not crash | `success`, 0 |

With other inputs:

| Source and change | Replay |
| --- | --- |
| `mismatch-v1`, and the handshake declares another implementation version | `unverified`, 1, `identity-changed` |
| `mismatch-v1`, and an observation differs | `changed`, 3, `check-changed` |
| `mismatch-v1`, and the input of a selected case differs | Refused, 1, `input-changed` for the digest, although the hashes of `corpus.files` are equal |
| `mismatch-v1`, and a selected case was invalidated since | Refused, 1, `input-changed` and `check-ineligible` |
| `known-defects-v2` without `--known-defects` | Refused, 1, `input-missing` |
| `empty-selection` or `unusable-collection` | Refused, 1, `source-not-replayable` |
| `mismatch-v1` without an adapter command | Misuse, 2. The recorded command is not used |

## Compatibility

- **Existing contracts.** The report, the adapter protocol, the known-defect
  declarations, and the commands `run`, `select`, `validate`, and `inspect`
  do not change.
- **Reports of the Python API.** They are replayed under the same rules. A
  report with several sessions, which `run` never writes, is refused.
- **New report versions.** Until this document specifies a version, its
  reports cannot be replayed, even when the reader accepts them. This applies to
  version 4, which `run` writes with an option for
  [sessions or limits](adapter-isolation.md#options): `preflight` and `replay` exit
  with 1 and start no adapter. `replay` has none of these options. The
  [additions for version 4](adapter-isolation.md#replay-and-comparison) need a new
  version of the replay record.
- **Replay record.** Any change to its members or values needs a new version of
  its schema identity.

[#48]: https://github.com/OpenTLV/opentlv-probe/issues/48
[#68]: https://github.com/OpenTLV/opentlv-probe/issues/68
[#69]: https://github.com/OpenTLV/opentlv-probe/issues/69
[#70]: https://github.com/OpenTLV/opentlv-probe/issues/70
[#71]: https://github.com/OpenTLV/opentlv-probe/issues/71
[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119
[replay schema]: ../src/opentlv_probe/record/schemas/replay-1.schema.json

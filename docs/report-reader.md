<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Offline report reader

This document specifies how Probe reads a saved [report](report.md) of
version 5, 6, or 7: when it accepts the report, how it describes an invalid
one, what it shows, and how its commands exit ([#60], part of [#47]).

`opentlv-probe validate` and `opentlv-probe inspect` implement validation
and inspection as specified here ([#61]), and `inspect --format markdown`
writes the same views as Markdown ([#62]). Version 5 has rules and views of
its own for the [results of each format and request](report.md#formats-and-requests)
([#63]), and version 6 for the [sessions of an
execution](report.md#sessions-of-an-execution) ([#87]), and version 7 for the
[execution of a plan](report.md#execution-of-a-plan) ([#109]).

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Principles](#principles)
- [Existing validation](#existing-validation)
- [Reading a report](#reading-a-report)
- [Consistency rules](#consistency-rules)
- [What the reader does not verify](#what-the-reader-does-not-verify)
- [Diagnostics](#diagnostics)
- [Commands and exit codes](#commands-and-exit-codes)
- [Views](#views)
- [Examples](#examples)
- [Compatibility](#compatibility)

## Principles

- **The report is the evidence.** The reader opens the file only for
  reading, reads it once, and never writes, reformats, or repairs it.
- **Offline.** The reader needs the report file and the installed Probe
  package. It must not need a Corpus snapshot, an adapter, or a network
  connection, and it starts no process.
- **A failed run is a valid report.** Validity says that the records agree
  with each other. It says nothing about the CI result: a report of a
  crash, of zero judged checks, or of an unusable collection is valid when
  it records that consistently.
- **No guesses.** The reader shows a view only of a valid report, and
  distinguishes missing information from zero.

## Existing validation

The reader reuses these checks, which `run` applies too:

| Check | Function | Covers |
| --- | --- | --- |
| Strict JSON | `strictjson.parse` | UTF-8 without a byte order mark, unique member names, integers within -(2^53 - 1) through 2^53 - 1, no fraction, exponent, or `-0`, and no lone surrogates |
| Schema identity and schema | `report_error` | The members, types, and values of the version, the `ci.exit_code` of each `ci.result`, and most combinations of execution status, verdict, reason match, differences, and disposition within one check |
| Declaration references | `report_error`, from version 2 | The [four reference rules](report.md#validating-declaration-references) |
| Groups | `report_error`, from version 5 | The [four rules for groups](report.md#validating-groups) |
| Protocol records | `adapter.parse_handshake`, `adapter.parse_response` | The schema of each record, unique standards and limits, usable configuration schemas, the answered request, and declared limits |

They leave these gaps, which the [consistency rules](#consistency-rules)
close:

- Before version 5, nothing compares `counts` with the checks, and in no
  version `selection.checks`, `ci.reasons`, or
  `ci.result` with the checks.
- Nothing requires unique or ordered check IDs.
- Nothing relates the session status to the statuses of its checks.
- Nothing compares a verdict, a reason match, or a declaration outcome with
  the recorded observation.
- `report_error` takes a parsed document. `run` passes it the result of
  `json.loads`, which accepts duplicate members and other text that strict
  JSON refuses.

## Reading a report

The reader takes the bytes of the file and works in stages. A stage runs
only when the stages before it found nothing:

| Stage | Requirement | Diagnostics |
| --- | --- | --- |
| 1. JSON | The bytes are strict JSON | The first violation |
| 2. Version | The document is an object with a string `schema`, which is an identity in `REPORT_SCHEMAS` | One |
| 3. Schema | The document is valid against the schema of its version | The most relevant violation, as `report_error` selects it |
| 4. Protocol | The reader supports the protocol version of every recorded handshake | One for each session |
| 5. Consistency | Every [consistency rule](#consistency-rules) of the version holds | Every violation |

The result is one of three:

| Result | Meaning |
| --- | --- |
| Valid | Every stage passed |
| Unsupported | Stage 2 or 4 found a version that this reader does not know. The report may be valid for a newer Probe |
| Invalid | Any other violation, including a document that is not an object or has no string `schema` |

Whitespace outside of strings, including the line endings, and the order of
object members have no effect on validity.

## Consistency rules

Unless a rule names a version, it applies to all of them, and a rule for
version 2 or 3 also applies to the later versions. "Session" means one
element of `implementations`. In version 6, such an element is an execution with
any number of sessions: the rules for sessions are [separate](#sessions-of-version-6-reportsession),
and every other rule applies to the execution, unless it says otherwise.

Each rule compares recorded values with each other. It never uses a value
that the reader derived for another rule. For example, when a verdict
contradicts its observation, the counts are still compared with the
recorded verdict. Changing one record can still break several rules, and
the reader reports each of them.

### Identities: `report.identity`

1. `check_id` is `case_id`, `/`, and `key`.
2. The checks of a session are in strictly ascending order of `check_id`,
   compared by code point. Check IDs are therefore unique in a session.
3. Checks of the same case in a session have the same `digest` and `state`,
   and, in version 5, the same `standard`.
4. The `request_id` values of a session, other than `null`, are unique. They
   are otherwise opaque. In version 6, two sessions of an execution can use the
   same ones.

### Selection: `report.selection`

1. The `case_id` values of `selection.excluded` are unique, and no check
   belongs to an excluded case.
2. When `selection.cases` is not empty, it contains the case of every check
   and every excluded case.
3. With `include_deprecated` `false`, no check has the state `deprecated`.
   With `true`, no case is excluded as `deprecated`.
4. When `corpus.usable` is `false`, `corpus.defects` is not empty,
   `implementations` and `selection.excluded` are empty, and
   `selection.checks` is 0.
5. Every session has the same checks as the first one: the same check IDs,
   with equal `digest`, `state`, `request`, `requires`, and `expect`, and, in
   version 5, equal `standard`.

### Sessions: `report.session`

These rules apply to version 5:

1. **Handshake.** `handshake`, `adapter`, `implementation`, and
   `session.protocol.selected` are all `null` or all present. When present,
   `adapter`, `implementation`, and the selected version equal the members
   of the handshake record.
2. **Handshake and status.** Without a handshake, the status is
   `start-failed`, `handshake-failed`, or `harness-error`. With one, it is
   not `start-failed`. A `handshake-failed` session can have a handshake:
   a valid one whose declaration could not be applied.
3. **Exit.** `terminated` is `true` exactly when `exit_status` is `null`,
   except for `start-failed`, which has `false` and `null`. A `completed`
   session has the exit status 0.
4. **Standard error.** `stderr.truncated` is `true` exactly when
   `stderr.size` is greater than `controls.stderr_limit`.
5. **Checks.** The session status permits only these execution statuses:

   | Session status | Checks |
   | --- | --- |
   | `completed`, `exit-failed` | `completed`, `unsupported`, `not-applicable`, `bad-request` |
   | `start-failed`, `handshake-failed` | Only `not-run` |
   | `terminated` | Exactly one `protocol-error`, `crashed`, or `timeout`. Before it, the statuses of a `completed` session. After it, only `unsupported` and `not-applicable` without a request, and `not-run` |
   | `harness-error` | At most one `harness-error`, and no check after it has a request. Otherwise the statuses of a `completed` session and `not-run`. Without a handshake, only `not-run` |

An incomplete session therefore keeps the checks that it judged before it
failed, and they count as judged.

### Sessions of version 6: `report.session`

Rule 1 of the [sessions](#sessions-reportsession) applies to the reference
handshake and `protocol.selected`, and rules 3 and 4 to each element of
`sessions`. Without a session, there is no handshake. These rules replace the
others:

1. **Session of a check.** `session` of a check is an index of `sessions`, and is
   `null` exactly when `request_id` is.
2. **Requests.** The indexes do not decrease in the order of the checks.
   `requests` of a session is the number of its checks, at most 1 with the mode
   `check`.
3. **Checks that were not run.** No check after a `not-run` check has a request,
   and no check is `not-run` when the stop reason is `finished`. Every check is
   `not-run` when there is no session, or when the first one has no handshake or
   is `handshake-failed`.
4. **Status.** The status of a session permits the statuses of its checks:

   | Session status | Its checks |
   | --- | --- |
   | `completed`, `exit-failed` | `completed`, `unsupported`, `bad-request`. With the mode `none`, the session sent every check that was left, and with `check`, one if any was left. A session after the first sent at least one |
   | `terminated` | The last one is `protocol-error`, `crashed`, `timeout`, or `resource-limit`, and the others are as in a `completed` session |
   | `harness-error` | The last one can be `harness-error`, and the others are as in a `completed` session |
   | `start-failed`, `handshake-failed` | None |

   `cleanup` is `null` exactly for `start-failed`.
5. **Handshakes.** The first session has the relation `reference`, or `null`
   without a reference handshake. A later one has `equal`, `changed`, or `null`, and
   only the last one can be `changed`. `null` and `changed` require the status
   `handshake-failed`, `harness-error`, or, for `null`, `start-failed`. A later
   session that is `handshake-failed` has no `equal` handshake.
   `changed_handshake` is present exactly for `changed`, and differs from the
   reference.
6. **Transitions.** The `start` of each session and the stop reason are those that
   the [transitions](adapter-isolation.md#transitions) give for the session before.
   `restarts_used` is the number of sessions with the start `restart`, and at most
   the budget. Without a session, the stop reason is `control-unavailable`, and a
   required limit is `unavailable`.
7. **Limits.** The effective value of an enforced limit is the requested one. A
   required limit that is `unavailable` requires the stop reason
   `control-unavailable`.
8. **Limit events.** Only an enforced limit has an event, and only in a session that
   started. The mechanism `rlimit-as` gives no event, and `rlimit-cpu` gives one
   exactly with the exit status of `SIGXCPU`. A check that ended its session is
   `resource-limit`, and not `crashed`, exactly when the session has a limit event.

### Plan of version 7: `report.plan`

1. `plan.document` is valid by the [rules of the plan](execution-plan.md#verification)
   that need no snapshot. Otherwise, the reader reports only this, with the code of the
   plan in the message.
2. `corpus` has the collection and the snapshot digest of the plan, and no defect.
3. `selection` has the `include_deprecated` and the excluded cases of the plan, with their
   reasons. Without a metadata filter, it also has the cases and requests of the plan.
4. The checks have exactly the IDs, digests, and lifecycle states of the plan.
5. `plan_groups` has one element for each group of the plan, and `plan_group` of each
   check is the group that has it.

### Groups of version 7: `report.session`

The rules for the [sessions of version 6](#sessions-of-version-6-reportsession) apply to
the sessions and checks of each started group, with these changes:

1. Only the first group can have the `reference` handshake. A group with an `interruption`
   has the stop reason `harness-error`. It can have no session, and it can have ended
   between two sessions.
2. The checks of a group that was not started are `not-run`, without `support` and
   `session`.
3. The groups that were not started are the last ones. Without a reference handshake, only
   the first group was started.
4. The stop reason `finished` requires that every group was started, that none was
   cancelled, and that none has a
   [failure that concerns the others](execution-plan.md#when-a-group-fails).
5. `cancelled` requires a cancelled group or one that was not started, and `group-failed`
   a failure that concerns the others or a group that was not started.

Only in a group with the interruption `probe-failed`, a `harness-error` check can have no
request. Its `support` is then `null`, and no check of the group is `not-run`.

### Executions: `report.execution`

The execution status decides which evidence a check has:

| `execution.status` | `support.applicability` | `request_id` | `response` |
| --- | --- | --- | --- |
| `completed` | `applicable` | Present | Status `completed` |
| `unsupported`, before the request | `unsupported` | `null` | `null` |
| `unsupported`, by the adapter | `applicable` | Present | Status `unsupported` |
| `not-applicable` | `not-applicable` | `null` | `null` |
| `bad-request` | `applicable` | Present | Status `bad-request` |
| `protocol-error`, `crashed`, `timeout`, `harness-error` | `applicable` | Present | `null` |
| `not-run` | `support` is `null`, or `applicable` | `null` | `null` |

1. Each check has the evidence that the table requires.
2. The `id` of a response is the `request_id` of its check.
3. `undeclared_limit` is `true` exactly when the response is `unsupported`
   with the cause `limit` and without a `limit`.
4. `support_conflict` is `true` exactly when the response is `unsupported`
   with another cause.

Probe records `support` `null` for every `not-run` check, also when the
session had a valid handshake. A `null` therefore does not show that the
handshake is missing.

### Protocol records: `report.record`

1. `handshake` is a valid handshake record of a version in
   `session.protocol.offered`, as the [adapter protocol] specifies. In version 6,
   the versions are in `protocol.offered`, and the rule also applies to each
   `changed_handshake`.
2. `response` is a valid response record of the selected version, and names
   only a limit that the handshake declares.

### Evaluation: `report.evaluation`

The report has everything that [evaluation](report.md#evaluation) uses, so
the reader compares each recorded evaluation with `expect` and the
observation of the response:

1. `verdict` is the one that the [verdict](report.md#verdict) rules give.
2. `reason_match` is the one that the [reason match](report.md#reason-match)
   rules give.
3. A failed check has one element of `differences` for each expected result,
   in order. The locations of its `changes` are unique, and each change
   agrees with the expected result and the observation. The changes are
   complete, or `truncated` is `true` and there are 100 of more than 100.

This shows that the record is consistent. It is not a new test execution and
never replaces a recorded verdict. The disposition of version 1 follows
from the verdict and is checked by the schema.

### Counts: `report.count`

1. `selection.checks` and `counts.selected` equal the number of checks of
   the session.
2. `attempted` is the number of checks with a `request_id`. This includes a
   `harness-error` check whose request Probe could not build.
3. `judged` is the number of checks with the verdict `pass` or `fail`.
4. `pass`, `fail`, `unsupported`, `not_applicable`, and `error` are the
   numbers of checks with that verdict.
5. `undeclared_limit` and `support_conflict` are the numbers of checks with
   that flag.
6. Version 2: `known` and `unresolved` are the numbers of checks with that
   disposition.
7. Version 5: `groups` has exactly the combinations of the checks, in
   ascending order.
8. Version 5: the `counts` of each group are those of its checks.
9. Version 5: the groups add up to the `counts` of the session. The reader
   compares them only when rules 7 and 8 hold, and does not repeat a total
   that rules 1 to 6 report.
10. Version 5: `not_judged` has exactly the combinations of the groups whose
    `judged` is 0, in the same order.
11. From version 6: `not_run` is the number of checks with the status `not-run`.

Zero judged checks are consistent when no check has the verdict `pass` or
`fail`. The CI rules then require the reason `no-judged-checks`.

### Declarations: `report.declaration`

These rules apply to version 2:

1. The [declaration references](report.md#validating-declaration-references)
   hold.
2. No two declarations have the same `implementation` and `check_id`, as the
   [known-defect declaration contract] requires.
3. The `outcome` and `cause` of each declaration in each session are those
   that the [matching rules](known-defects.md#matching) give for the
   recorded identity, digest, verdict, and observation.

With the reference rules, a `known` disposition therefore always has a
reviewed declaration of exactly the recorded observation.

### CI result: `report.ci`

1. `ci.reasons` has exactly the reasons whose
   [condition](report.md#ci-result-and-exit-code) the records meet, in the
   order of that table.
2. `ci.result` is the one that those conditions give. The schema checks the
   matching `exit_code`, but it accepts `failure` with only
   `unresolved-mismatch`; the reader does not.

## What the reader does not verify

A valid report is consistent. The reader cannot show that it is true or
unmodified:

- It does not compare the case data, digests, lifecycle states, or file
  hashes with a Corpus, nor the declarations with their document or its
  hash.
- It does not decide again whether the handshake supports a check. The
  report does not have the configuration of the case, and only version 5 has
  its standard.
- It does not compare diagnostics with other records: every `detail`,
  `native_code`, the text of standard error, and the messages of defects.
- It does not check that every case in `selection.cases` has a check or an
  exclusion. The experimental Python API can record a case ID that the
  collection does not contain.
- It does not authenticate the file. A report that was changed consistently
  is valid.

## Diagnostics

Each diagnostic has a code, a message, and, where one exists, a location:

| Code | Violation | Location |
| --- | --- | --- |
| `json.encoding`, `json.duplicate-member`, `json.number`, `json.string` | Strict JSON | None. The message names the member or the value where it is known |
| `json.syntax` | JSON syntax | Line and column, counted from 1, except for a document that is nested too deeply |
| `report.snapshot` | Incomplete manifest or content pin mismatch | `/corpus/snapshot` |
| `report.unsupported` | Unknown report or protocol version | `/schema`, or `session/protocol/selected` of the session. In version 6, `protocol/selected` of the execution or `changed_handshake` of the session, and in version 7 the same |
| `report.schema` | The report schema, or no object with a string `schema` | The value that violates it |
| `report.plan`, `report.identity`, `report.selection`, `report.session`, `report.execution`, `report.record`, `report.evaluation`, `report.count`, `report.declaration`, `report.ci` | The [consistency rules](#consistency-rules) of that name | The record that contradicts the others |

- A location in the document is an RFC 6901 JSON Pointer, with `~` and `/`
  in member names escaped. The document as a whole is written as
  `(document)`, because its pointer is empty.
- When two records contradict each other, the location is the derived one:
  the count and not the checks, the reason and not its cause, the verdict
  and not the observation.
- The message states the recorded value and the value that the other records
  require. For a check, it also names the check ID.
- Consistency diagnostics are ordered by the position of their location in
  the file, then by code in the order of the table. Each rule reports a
  location at most once.

A diagnostic is one line on standard error, with the file name as given:

```text
report.json: json.syntax: line 14 column 3: Expecting property name enclosed in double quotes
report.json: report.count: /implementations/0/counts/judged: recorded 7, but 8 checks have the verdict pass or fail
report.json: report.ci: /ci/result: recorded success, but the reasons session-failed, execution-error require failure
```

Codes and locations of consistency diagnostics are stable. Messages are
not, and neither is the violation that stage 3 selects, which depends on the
installed `jsonschema`. Text from the report is [escaped](#text-from-the-report)
and shortened.

For `json.encoding`, the message should say that a report is UTF-8 and that
a shell may have converted it. Windows PowerShell 5.1, for example, writes
UTF-16 when `>` redirects `--report -`. The reader must not try other
encodings. `run --report FILE` always writes UTF-8.

## Commands and exit codes

| Command | Standard output |
| --- | --- |
| `opentlv-probe validate REPORT` | One line for a valid report: its version and the recorded CI result |
| `opentlv-probe inspect REPORT` | The [run view](#run-view) |
| `opentlv-probe inspect REPORT --check ID` | The [check view](#check-view) of one check |

`inspect` takes `--format text`, the default, or `--format markdown`, which
writes the same view as [Markdown](#markdown).

Both commands validate the whole report first. When it is not valid, they
write the diagnostics to standard error and nothing to standard output:
there is no partial view.

The exit code describes the command, never the recorded run:

| Exit code | Meaning |
| --- | --- |
| 0 | The report is valid, whatever its CI result, and the output was written |
| 1 | The report is invalid or unsupported, or the output cannot be written |
| 2 | Command-line misuse, including a file that cannot be read, a malformed check ID, and a check ID that a valid report does not contain |

The commands never exit with 3, which `run` uses for an unresolved
mismatch. A script that needs the recorded result must read `ci.result` or
`ci.exit_code` from the report, not the exit code of the reader. An invalid
report takes precedence over an unknown check ID.

The format does not affect the exit code.

For example, with the saved reports of the tests:

```sh
opentlv-probe validate tests/data/reports/report-1.json
opentlv-probe inspect tests/data/reports/report-1.json
opentlv-probe inspect tests/data/reports/report-1.json --check demo.flat.000001/first
opentlv-probe inspect tests/data/reports/report-1.json --format markdown
opentlv-probe inspect tests/data/reports/report-1.json --check demo.flat.000001/first --format markdown
```

The first command writes this line and exits with 0, although the recorded
run failed:

```text
valid: report version 1, recorded CI result failure (exit code 1)
```

## Views

A view is derived from a valid report and has no evidence of its own. The
same report bytes and options must yield the same output on every platform:
UTF-8 with LF line endings, without a time, a locale, the file name, or
anything else from the environment.

This document defines the content and the order of the views. The layout is
for people and is not a report format: it may change in any release, and
programs must read the report itself. Each line has a label, which is the
member name of the report where there is one, and a value. The run view
shows the checks of a session as a table; below it, one line for each
column that contains `null` explains that `null`.
[`report-1.run.txt`][run example] and [`report-1.check.txt`][check example]
show both views of one report.

### Run view

In this order:

1. **Source.** The report version, and the size and SHA-256 of the report
   bytes, which bind the view to its evidence.
2. **CI result.** `result`, `exit_code`, and each reason with the locations
   of the records that cause it. For a known finding, the view shows the
   verdict `fail` beside the disposition `known`, so that a successful CI
   result with failed checks is explained.
3. **Run.** The Probe version, the reproduction information, the Corpus
   path, root, collection, files, and defects, and whether the collection is
   conformance evidence and usable.
4. **Selection.** The named cases, `include_deprecated`, the number of
   checks, and the excluded cases with their reasons.
5. **Declarations.** Version 2: the document path, schema, and hash, and each
   declaration by index. In version 5, `null` when no document was given.
6. **Each session**, in report order: the identities, command, protocol,
   controls, status, and exit; every count; the declaration outcomes of
   version 2; the groups and the combinations without a judged check of version
   5, as tables; and one row for each check with its ID, execution status,
   verdict, in version 6 the index of its session, reason match, disposition, and,
   in version 2, declaration index. In version 6, "Execution" with the isolation,
   the stop reason, the limits, and the evidence of each of its sessions takes the
   place of the session. Version 7 shows the sessions under each group of the plan, and
   the group of each check. Before the selection, it has a section with the plan.
7. **Diagnostics.** The session details and the retained standard error,
   labeled as diagnostics that never affect a result.

### Check view

For each session, in report order: every member of the check, including
`standard` in version 5, and, in version 2, the declaration in scope with its outcome. The execution status,
verdict, reason match, and disposition are separate fields. Native
diagnostics, `execution.detail`, `support.detail`, and the `detail` and
`native_code` of the response, come last and are labeled as diagnostics.

### Order

The view keeps the order of the report for checks, declarations, defects,
files, reasons, arguments, `expect` alternatives, differences, and changes.
Members of a view have the fixed order of this document. Members of the open
objects `expect`, `observation`, `handshake`, and `response` are sorted by
name, because their order carries no meaning.

### Missing information

| In the report | In the view | Example |
| --- | --- | --- |
| The version has no such member | `not recorded` | `known` in version 1, `groups` before version 5 |
| An optional member is absent | `not recorded` | `revision`, or the `observed` value of a change |
| `null` | `null`, with its meaning for that member | `exit_status`: the adapter did not start or was terminated |
| `0` | `0` | `judged` |
| An empty string or array | `""`, or an explicit empty list | `selection.cases` |

Members that version 5 does not have, such as `not_run`, are not shown for it, and
neither are those of version 7 for version 6. Their views stay as they are.

The view must not replace one of these with another. In particular, it must
not show `known` as 0 for version 1, or compute a count or a group that the
report does not record.

### Text from the report

Reports contain text from adapters, the Corpus, and the command line, which
is not trusted. Views and diagnostics write each free text as a JSON string
in quotation marks. Besides the escapes that JSON requires, they escape
U+007F to U+009F, U+061C, U+200B to U+200F, U+2028 to U+202E, U+2060 to
U+206F, and U+FEFF as `\uXXXX`. Such text can then neither control a terminal
nor imitate another field. The words of the table above and the values of
enumerations have no quotation marks. [Markdown](#markdown) needs more
escaping.

### Markdown

`--format markdown` writes the same values in the same order as the text
view. Sections are headings, lines are nested lists, and the checks are a
table. [`report-1.run.md`][markdown run example] and
[`report-1.check.md`][markdown check example] show both views.

The run view has one addition. For each session with checks, "Checks not
judged" lists every check without the verdict `pass` or `fail`, with its
execution status, `support.applicability`, and the `cause` and `limit` of the
response. These are the coverage gaps and the execution errors of the
session. Excluded cases are in the selection, and known findings in the CI
result, as in the text view.

Every value, and every label that comes from the report, is a code span,
where Markdown and HTML have no effect. Two characters could still end the
span or a table cell, so inside JSON strings a backtick is written as
`\u0060` and a vertical bar as `\u007c`. Line breaks are always escaped,
so no value can start a new block. A renderer may show consecutive spaces of a
code span as one; the Markdown source has all of them.

The output is UTF-8. Windows PowerShell 5.1 converts it when `>` redirects
it to a file; Command Prompt and PowerShell 7.4 or later do not. The command
only writes to standard output. Publishing the summary is up to the caller.

## Examples

The names are the [reference runs](execution-boundary.md#reference-runs).

### Valid reports

`validate` and `inspect` exit with 0 for each of them:

| Report | Recorded CI result | What the view shows |
| --- | --- | --- |
| `success-v1` | `success`, 0 | Every selected check that applies is judged. `known` is not recorded |
| `success-v2` | `success`, 0 | The same evidence, with `known` recorded as 0 |
| `known-defects-v2` | `success`, 0 | Failed checks, all with the disposition `known` |
| `mismatch-v1` | `mismatch`, 3 | Failed checks, all `unresolved` |
| `zero-judged-v1` | `failure`, 1 | A completed session with `judged` 0, from `not-applicable` and `unsupported` checks |
| `crash-after-mismatch-v1` | `failure`, 1 | One judged check, one `crashed`, and the rest `not-run`. `unresolved-mismatch` is listed although the failure hides it |
| `unusable-collection` | `failure`, 1 | Corpus defects and no session, so no counts are recorded |

### Invalid and unsupported reports

`validate` and `inspect` exit with 1 for each of them:

| Change | Diagnostics |
| --- | --- |
| Any report cut off after some bytes | `json.syntax` |
| Any report converted to UTF-16 | `json.encoding` |
| `success-v1` with a second `schema` member | `json.duplicate-member` |
| `success-v1` with the count `0.0` | `json.number` |
| `success-v1` with the identity `urn:opentlv:probe:schema:report:1` | `report.unsupported` at `/schema` |
| `success-v1` with `judged` 7 | `report.count` at `/implementations/0/counts/judged` |
| `success-v1` with its first check repeated | `report.identity` at `/implementations/0/checks/1/check_id`, and others, such as the counts |
| `success-v1` with another `request_id` in its first check | `report.execution` at `/implementations/0/checks/0/response/id` |
| `mismatch-v1` with its first check changed to `pass`, without differences and disposition | `report.evaluation` at `/implementations/0/checks/0/verdict`, and `report.count` for `pass` and `fail` |
| `crash-after-mismatch-v1` with the session status `completed` | `report.session` for the exit status and for each check that is `crashed` or `not-run`, and `report.ci` at `/ci/reasons` |
| `zero-judged-v1` with the CI result `success`, 0, and no reasons | `report.ci` at `/ci/reasons` and `/ci/result` |
| `proposed-declaration-v2` with the disposition `known` | `report.declaration` at `/implementations/0/checks/0/disposition`, `report.count` for `known` and `unresolved`, and `report.ci` |

## Compatibility

- **Report contract.** The rules follow from the [report](report.md), the
  [adapter protocol], and the [known-defect declaration contract]. They add
  no member and no value, and need no new report version.
- **No false rejection.** A rule must accept every report of a session that
  `execute` or `execute_sessions` returned, from any release of Probe that writes
  its version, apart from the limitation below. A rule that refuses such a report is a
  defect of the reader.
- **Python API.** `build_report` also accepts sessions that a caller built
  itself, and a policy that did not yield the selection. The reader refuses
  such a report when no test execution could have produced it, for example a
  `completed` session with `not-run` checks. `tests/test_report.py` and
  `tests/test_policy.py` build a few such reports.
- **Writer.** `run` and `report_error` keep their behavior. The tests of
  the reader read every report that the reference runs write.
- **New versions.** A new report version needs its own rules. Until the
  reader has them, the report is unsupported, never invalid.

**Known limitation.** `run` accepts a timeout above about 285,000 years.
It then writes milliseconds beyond 2^53 - 1, which the report schema permits
and strict JSON refuses with `json.number`.

[#47]: https://github.com/OpenTLV/opentlv-probe/issues/47
[#60]: https://github.com/OpenTLV/opentlv-probe/issues/60
[#61]: https://github.com/OpenTLV/opentlv-probe/issues/61
[#62]: https://github.com/OpenTLV/opentlv-probe/issues/62
[#63]: https://github.com/OpenTLV/opentlv-probe/issues/63
[#87]: https://github.com/OpenTLV/opentlv-probe/issues/87
[#109]: https://github.com/OpenTLV/opentlv-probe/issues/109
[run example]: ../tests/data/reports/report-1.run.txt
[check example]: ../tests/data/reports/report-1.check.txt
[markdown run example]: ../tests/data/reports/report-1.run.md
[markdown check example]: ../tests/data/reports/report-1.check.md
[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119
[adapter protocol]: adapter-protocol.md
[known-defect declaration contract]: known-defects.md

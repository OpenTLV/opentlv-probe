<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Report comparison

This document specifies how two or more saved [reports](report.md) of version
1, 2, or 3 are compared offline: which checks can be compared, what counts as
a difference, and what a comparison must not conclude ([#76], part of [#49]).

The module `opentlv_probe.compare` implements the comparison and its artifact
([#77]), and [`opentlv-probe compare`](#command) writes the artifact and its
Markdown summary ([#78]). The [comparison guide](comparison-guide.md) shows
complete workflows and the use in TestLab ([#79]). The report, the other
commands, and their exit codes do not change.

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Terms](#terms)
- [Principles](#principles)
- [Inputs](#inputs)
- [Matching checks](#matching-checks)
- [Coverage](#coverage)
- [Differences](#differences)
- [Peer and baseline comparison](#peer-and-baseline-comparison)
- [Known defects and CI policy](#known-defects-and-ci-policy)
- [Result](#result)
- [Limits of the evidence](#limits-of-the-evidence)
- [Comparison artifact](#comparison-artifact)
- [Command](#command)
- [Examples](#examples)
- [Compatibility](#compatibility)

## Terms

| Term | Meaning |
| --- | --- |
| Run | One input report with its session |
| Entry | One pair of check ID and definition digest that at least one run has |
| Common entry | An entry that every run has, with the same recorded definition |
| Shared judged check | A common entry that every run judged, so its verdict is `pass` or `fail` in each |
| Peer comparison | A comparison of two or more runs without a direction |
| Baseline comparison | A comparison of exactly two runs that the user named as baseline and candidate |

## Principles

- **The reports are the evidence.** They are only read. A comparison never
  changes, repeats, or replaces a verdict, and it runs no adapter.
- **Definitions first.** Observations are compared only when the runs
  answered the same question: the same check with the same definition.
- **Gaps stay visible.** A check that a run did not judge is never counted as
  agreement, a pass, a regression, or an improvement.
- **Agreement is not conformance.** Runs can agree and all fail, or pass with
  different observations. There is no majority: the number of runs that agree
  says nothing about which one is right.
- **Generic.** Values are compared by canonical JSON, as in the
  [evaluation](report.md#evaluation), without rules for any domain.
- **No gate.** A comparison is information. It decides no CI result.

## Inputs

Each input must be valid for the [offline reader](report-reader.md). No
comparison is made, and no artifact is written, when:

- an input is invalid or unsupported;
- an input has more than one session. `run` never writes such a report, and its
  CI result cannot be attributed to one session;
- the inputs have different values of `corpus.collection`. Example cases are
  never conformance evidence.

A report without a session, such as one of an unusable collection, is a run
without checks. A failed run can be compared as far as its evidence goes.

The runs may differ in everything else, including the report version, the
implementation, the platform, the selection, and the Corpus files. Each run
keeps its own identity. Two runs may name the same implementation, for example
on two platforms, so a run is identified by the SHA-256 of its report and not
by the implementation. Two inputs with equal bytes are two runs: reports have
no time stamps, so separate executions can write the same bytes.

## Matching checks

Checks are matched by `check_id` and `digest`, both by exact string equality,
and never by position. The definition digest covers the standard, the
configuration, the input, and the assertions of the case.

For an entry, each run is in one state:

| State | Condition |
| --- | --- |
| `present` | The run has the check with this digest |
| `other-definition` | The run has the check with another digest |
| `missing` | The run does not have the check |

The first row that applies gives the matching of the entry:

| Matching | Condition |
| --- | --- |
| `definition-conflict` | Runs in which the entry is present record a different `request`, `requires`, or `expect`, or a different `standard` where both record one |
| `common` | The entry is present in every run |
| `definition-changed` | A run has the check with another digest |
| `partial` | Otherwise: the check is missing from a run |

Only common entries are compared. Every other entry is excluded from the
comparison and listed with its matching and the state of each run.

- **Changed definitions.** A check with two digests gives two entries, and
  neither is common. Its results are not compared, also when both pass.
- **Conflicts.** Equal digests identify equal definitions, so a conflict means
  that a report is wrong. The comparison cannot tell which one, and excludes
  the entry for all runs.
- **Lifecycle.** `state` is not part of the definition. A deprecated case is
  still correct, so an `active` and a `deprecated` check are compared, and
  both states are shown.

### Missing checks

The reason for a missing check is the first of these that the report of the
run shows:

| Reason | Condition |
| --- | --- |
| `collection-unusable` | `corpus.usable` is `false` |
| `case-excluded` | `selection.excluded` has the case. Its reason is shown: `deprecated`, `invalid`, `corpus-defect`, or `unsupported` |
| `case-not-named` | `selection.cases` is not empty and does not have the case |
| `case-changed` | The run has other checks of the case, with another digest |
| `assertion-left-out` | The run has other checks of the case, with the same digest, as in a [focused replay](replay.md#scope) |
| `not-recorded` | Otherwise. The Corpus of the run probably does not have the case |

A case that one run excludes as `invalid` was invalidated in the Corpus of
that run. An older result of it in another run is not conformance evidence.
It stays recorded, but it is outside of the shared judged checks.

## Coverage

Every number is a count of checks with a stated denominator. A comparison must
not show a percentage without both counts, and shows none for the denominator
0.

For each run, the comparison shows the `counts` of the report unchanged, and
divides its checks:

| Count of a run | Checks |
| --- | --- |
| `selected` | All checks of the run. Equals `common` + `definition-changed` + `definition-conflict` + `partial` |
| `judged` | With the verdict `pass` or `fail`. Equals the next three rows together |
| `shared judged` | Judged by every run. The same number for each run |
| `judged, not by all` | Common entries that this run judged and another did not |
| `judged, not common` | Judged in entries that are not common |

These equations must hold for every run, and `selected` and `judged` must equal
the counts of its report.

- The shared judged checks are the only denominator for agreement and for
  comparing verdicts.
- Unsupported, not applicable, missing, and failed checks are listed outside
  of it, with the state of each run.
- A capability or a standard that a handshake declares adds nothing to these
  counts. Only judged checks do.
- With three or more runs, a check that only some of them judged is not shared.
  To compare fewer runs on more checks, make another comparison.

The shared judged checks can be a small and biased part of each run. A result
about them must be stated together with their number and the `selected` count of
each run.

## Differences

### Support

The verdict of each run in a common entry gives its support:

| Verdict | Support |
| --- | --- |
| `pass`, `fail` | `supported` |
| `unsupported` | `unsupported`, whether Probe decided it from the handshake or the adapter reported it |
| `not-applicable` | `not-applicable` |
| `error` | `undetermined` |

The support of the entry is `different` when two runs have different values
other than `undetermined`. Otherwise it is `undetermined` when a run is, and
`same` in all other cases. An execution error therefore never looks like a loss
of support.

### Verdict, observation, reason match, and disposition

These four are separate results. They are compared only for shared judged
checks:

| Compared | Value | Condition |
| --- | --- | --- |
| Verdict | `all-pass`, `all-fail` | Every run has that verdict |
| | `mixed` | Otherwise |
| Observation | `identical` | The canonical JSON of `response.observation` is equal in all runs |
| | `reason-only` | All runs observed a rejection, and their reasons differ, or only some report one |
| | `different` | Otherwise |
| Reason match | `same`, `different` | Whether `reason_match` is equal, when no run has `null` |
| | `null` | A run has `null` |
| Disposition | `same`, `different` | Whether `disposition` is equal, when every run has the verdict `fail` |
| | `null` | A run passed |

- **Consistency.** Equal observations of one definition always have the same
  verdict and reason match. A `mixed` verdict therefore always comes with
  different observations, but different observations do not imply it.
- **Passing differently.** Two observations can both pass and differ: an
  assertion with `one_of` permits several results, and any reason passes for an
  expected rejection.
- **Failing alike.** `all-fail` with `identical` observations is agreement
  without conformance. It can have a common cause, or show a wrong expectation,
  but the comparison decides neither.
- **Reasons.** `reason_match` is not `null` only for passing rejections. When
  unexpected rejections differ in their reasons, only the observation differs.
- **Groups.** For more than two runs, the comparison lists which runs made the
  same observation. The groups are ordered by their first run. None of them is
  marked as correct, expected, or a majority.

### Not compared

- Diagnostics: `detail`, `native_code`, standard error, and exit statuses.
- `request_id` and the index in `declaration`, which only have a meaning in
  their own report.
- `differences`, which follow from the definition and the observation.

`cause`, `limit`, `undeclared_limit`, and `support_conflict` are shown for an
unsupported check, but two unsupported checks are the `same` whatever the cause.

## Peer and baseline comparison

### Peer comparison

A peer comparison is symmetric. The order of the inputs must not affect the
artifact at all: the runs are sorted by implementation `name`, `version`, and
`revision`, then by platform, SHA-256 of the report, and path as given. Strings
are compared by code point, an absent `revision` sorts first, and a run without
a handshake last. Entries are sorted by check ID and then by digest.

A peer comparison must not use the words regression, improvement, gained, or
lost, and must not present one run as the reference.

### Baseline comparison

The user names one baseline and one candidate. Probe must not infer the
direction from versions, paths, or the order of peers: a version is an opaque
label, and reports have no time.

Everything in a peer comparison of the same two reports holds here too. In
addition, each entry has one change:

| Baseline | Candidate | Change |
| --- | --- | --- |
| `pass` | `fail` | `regression` |
| `fail` | `pass` | `improvement` |
| `pass` or `fail` | The same verdict | `unchanged` |
| Judged | `unsupported` or `not-applicable` | `support-lost` |
| `unsupported` or `not-applicable` | Judged | `support-gained` |
| `unsupported` | `not-applicable`, or the reverse | `support-changed` |
| `unsupported` or `not-applicable` | The same | `not-judged` |
| `error` in either run, or the entry is not common | | `incomparable`, with its cause |

- **Support is not a verdict.** A failed check that becomes unsupported is
  `support-lost` and not an improvement. A new check that fails is
  `support-gained`, with its verdict shown, and not a regression.
- **Unchanged verdicts.** `unchanged` is about the verdict only. A different
  observation is still shown, also between two failures.
- **Errors.** A crash or timeout of the candidate is not a regression of the
  check, because there is no observation. It is `incomparable` and must be
  shown as prominently as the regressions.

Two more changes are separate from the verdict and are never a regression or an
improvement:

| Compared | Change | Condition |
| --- | --- | --- |
| Reason match | `more-specific`, `less-specific` | The candidate is higher or lower in the order `exact`, `ancestor`, `unavailable` |
| | `changed` | One of the two is `mismatch`, which is a wrong reason and has no place in that order |
| Disposition | `now-known` | From `unresolved` to `known` |
| | `no-longer-known` | From `known` to `unresolved` |

Exchanging baseline and candidate must exchange `regression` with
`improvement`, `support-lost` with `support-gained`, `more-specific` with
`less-specific`, and `now-known` with `no-longer-known`, and change no other
value apart from the roles.

## Known defects and CI policy

The verdict of a finding never depends on a declaration, but its disposition
and the CI result do. For each run, the comparison shows the CI result with its
reasons, and the hash of the known-defect document or that none was applied.
[Version 1](replay.md#required-items) and `null` in version 3 both mean that
none was applied.

The CI results differ when `ci.result` or `ci.reasons` differ. Such a difference
has no direction and is never a regression or an improvement:

- **Different scope.** A CI result is about all checks of its own run, also those
  that are not shared.
- **Policy only.** When all entries are common, no run has an execution error,
  a support conflict, or a Corpus defect, every session completed, and only
  dispositions or CI results differ, the implementations gave the same evidence
  and only the policy differs. The reasons of the result alone do not show this,
  because a support conflict or a Corpus defect also changes the CI result.
- **Exact identities.** A declaration matches one exact
  [implementation identity](known-defects.md#implementation-identity). A new
  version of the implementation puts it out of scope, so the same failure can
  change from `known` to `unresolved`.
- **Opposite directions.** Fixing a known defect is an `improvement`, while its
  required declaration becomes stale and the CI result becomes `failure`.

## Result

The comparison collects every reason that applies, in this order:

| Reason | Condition | Kind |
| --- | --- | --- |
| `no-shared-judged-checks` | There is no shared judged check | No evidence |
| `session-incomplete` | A run has no session, or its session status is not `completed` | Limit |
| `definition-conflict` | An entry has that matching | Limit |
| `definition-changed` | An entry has that matching | Limit |
| `check-missing` | An entry is `partial` | Limit |
| `execution-error` | A check of any run has the verdict `error` | Limit |
| `support-differs` | The support of a common entry is `different` | Difference |
| `verdict-differs` | A verdict is `mixed` | Difference |
| `observation-differs` | An observation is `reason-only` or `different` | Difference |
| `reason-match-differs` | A reason match is `different` | Difference |
| `disposition-differs` | A disposition is `different` | Difference |
| `ci-differs` | The CI results differ | Difference |

The first row that applies gives the result:

| Result | When | Meaning |
| --- | --- | --- |
| `no-evidence` | `no-shared-judged-checks` | The runs cannot be compared. This is never agreement, also when nothing else differs |
| `different` | A difference | The reasons say what differs, and what limits the comparison |
| `incomplete` | A limit | The shared judged checks do not differ, but the runs were not compared completely |
| `equal` | No reason | Every check of every run is common, and nothing that is compared differs |

`equal` does not mean that the runs conform, or that every check was judged:
checks that are unsupported in every run do not differ. The result is the same
for a peer and a baseline comparison of the same reports, in either direction.

## Limits of the evidence

### Report versions

A comparison uses only what each report records, and never fills a gap of one
report from another:

| Evidence | Version 1 | Version 2 | Version 3 |
| --- | --- | --- | --- |
| Checks, verdicts, observations, and reason matches | Yes | Yes | Yes |
| Known-defect document and declaration outcomes | None was applied | Yes | Yes, or `null` |
| `known` and `unresolved` counts | Not recorded | Yes | Yes |
| Standard and rule set of a check | Not recorded | Not recorded | Yes |
| Counts of each edition and request | Not recorded | Not recorded | Yes |

- Reports of different versions can be compared, because every version records
  what matching and the four results need.
- A count that a version does not record is shown as not recorded, never as 0.
- Shared coverage for each [edition and request](report.md#editions-and-requests)
  may be shown only when every report has version 3.

### Platforms

`reproduction.platform` is `sys.platform` of the Probe process, such as `win32`
or `linux`. A report does not record the architecture, the version of the
operating system, the compiler, or the build of the implementation. An adapter
can also run in a container or an emulator. A comparison can therefore show that
runs on two platforms differ, but must not name the platform as the cause.

Runs can also differ in their execution controls and in the versions of Python
and Probe. These are shown for each run, because a shorter timeout can explain
an execution error.

### Corpus revisions

- Reports do not record the Corpus revision. Different hashes in `corpus.files`
  are shown, but do not prevent a comparison, because the digest identifies
  each definition.
- A Corpus migration can give a case a new digest without changing its meaning.
  Only the lifecycle log shows this, and a report does not contain it. Such a
  check is `definition-changed`. This excludes more than necessary, but never
  compares different definitions.
- A report shows the lifecycle state at the time of its run. A case that was
  invalidated later still looks valid.

### Other limits

- Identities are declared by the adapter. The comparison covers the adapter
  and the implementation together and cannot tell which of them causes a
  difference.
- A valid report is consistent, but
  [not necessarily true](report-reader.md#what-the-reader-does-not-verify).
- One run does not show whether a result is stable. Use a
  [replay](replay.md) to repeat it.

## Comparison artifact

The machine-readable result is a JSON document of its own. Its schema is
published with the package as
[`comparison-1.schema.json`](../src/opentlv_probe/comparison/schemas/comparison-1.schema.json).
These are the requirements for its first version:

1. **Identity.** It has the schema identity
   `urn:opentlv:probe:schema:comparison:1` and closed objects. Any change to its
   members or values needs a new version. Probe validates it before writing it.
2. **Deterministic.** It is strict JSON with a fixed order of members, without
   time stamps, durations, or fractions. The same report bytes, paths as given,
   mode, and Probe version yield the same bytes on every platform.
3. **Mode.** It names the mode, `peer` or `baseline`. In a baseline
   comparison, each run has its role. In a peer comparison, no member has a
   direction.
4. **Runs.** For each run, it has the path as given, the SHA-256 of the report
   bytes and the report schema, the Probe version, the reproduction information
   without the command line, the collection, `conformance_evidence`, file
   hashes and defects, the selection, the adapter and implementation identities,
   the session status and controls, the `counts` unchanged, the hash of the
   known-defect document, the CI result, and the [coverage](#coverage).
5. **Entries.** It lists every entry, not only those that differ, with its
   matching, the state of each run, and each compared value. For a run that has
   the check, it has the RFC 6901 JSON Pointer of the check in the report, the
   lifecycle state, the execution status, the verdict, the reason match, and the
   disposition. When observations are not `identical`, it also has a copy of
   each.
6. **Result.** It has the result and every reason. Totals must equal what the
   entries give.
7. **Missing information.** `null`, 0, and information that a report version does
   not record stay distinguishable.
8. **Untrusted text.** Text from the reports is data. Views of the artifact
   [escape](report-reader.md#text-from-the-report) it, and recorded paths and
   commands are never used.

### Members

| Member | Contents |
| --- | --- |
| `schema`, `probe`, `mode` | The schema identity, the Probe that made the comparison, and `peer` or `baseline` |
| `result` | The [result](#result) and its `reasons` |
| `totals` | The number of entries with each matching, support, and compared value, and in a baseline comparison with each change |
| `runs` | The runs in their order, or the baseline and then the candidate |
| `entries` | Every entry |

An entry has these members in addition to its `check_id`, `digest`, and
`matching`:

| Member | Contents |
| --- | --- |
| `conflicts` | The members of the definition that conflict, such as `request`. Empty for every other matching |
| `support` | `null` for an entry that is not common |
| `shared` | The [four results](#verdict-observation-reason-match-and-disposition) of a shared judged check, with the `groups` of runs that made the same observation as indexes of `runs`. `null` for every other entry |
| `change` | Only in a baseline comparison: the change, the `cause` of an `incomparable` entry, and the changes of the reason match and the disposition |
| `runs` | One record for each run, with the `state` of the entry in it |

The cause of an `incomparable` entry is the reason of the result that applies to
it: `definition-conflict`, `definition-changed`, `check-missing`, or
`execution-error`. In the counts, `_` replaces the `-` of a value, as in the
report.

### Making and checking an artifact

The module is not part of the exported Python API and can change in any release.

- `compare_peers` and `compare_baseline` take reports from the offline reader
  with their paths and return the artifact. They raise `NotComparable` with the
  position and the reason of an [input](#inputs) that cannot be compared.
- `comparison_error` checks an artifact against the schema, and then what a
  schema cannot express: the order of runs and entries, and that every
  compared value, count, and reason follows from the records of the runs. It
  does not read the reports again, so it cannot show that these records are
  true.
- `comparison_text` returns the text to write, and refuses an artifact with an
  error.

## Command

`compare` needs one mode and at least one output:

```sh
opentlv-probe compare --peers first.json second.json third.json --json comparison.json --markdown comparison.md
opentlv-probe compare --baseline old.json --candidate new.json --markdown -
```

| Option | Effect |
| --- | --- |
| `--peers REPORT REPORT ...` | A [peer comparison](#peer-comparison) of two or more reports |
| `--baseline REPORT` and `--candidate REPORT` | A [baseline comparison](#baseline-comparison). Both are needed, and neither can be used with `--peers` |
| `--json FILE` | Write the [artifact](#comparison-artifact) |
| `--markdown FILE` | Write the [Markdown summary](#markdown-summary) |

`-` writes one of the outputs to standard output. An output must not be a report
that is compared or the other output. An existing file is replaced. The outputs
are UTF-8 with LF line endings on every platform. Both come from one comparison,
so with both options they always agree.

Standard error has the number of shared judged checks with the `selected` count
of each run, and the result with its reasons. Invalid reports have the
[diagnostics of the reader](report-reader.md#diagnostics).

### Exit codes

The exit code says whether the comparison was made, not what it found, as for
`validate` and `inspect`:

| Exit code | Meaning |
| --- | --- |
| 0 | The comparison was written, whatever its result |
| 1 | A report is invalid or unsupported, the reports [cannot be compared](#inputs), or an output cannot be written |
| 2 | Command-line misuse: no mode or both, a single peer, a baseline without a candidate, no output, a report that cannot be read, or an unusable output |

When a report is refused or the command is misused, nothing is written. When the
second output cannot be written, the first one remains.

### Markdown summary

The summary must state nothing that the artifact does not contain. It is made
from the artifact alone, with the names of its members and values, in this order:

1. **Result.** The mode, the result, all reasons, and the number of shared
   judged checks.
2. **Coverage.** The implementation, platform, and path of each run, its
   [coverage](#coverage), and the counts of its report.
3. **Totals.** The number of entries with each value.
4. **Changes.** Only in a baseline comparison: every entry with a change other
   than `unchanged` and `not-judged`, or with a change of its reason match or
   disposition. Regressions come first, directly followed by `incomparable`
   entries.
5. **Checks.** Every entry with its matching, the compared values, and the
   verdict of each run, or why it has none.
6. **Differences and gaps.** The evidence of each entry that is not a shared
   judged check, or in which anything differs, also the lifecycle state: its
   location in the artifact, and for each run the location in the report, the
   execution status, and the observation where observations differ.
7. **Each run.** Everything else that the artifact records about it.

The runs are called `baseline` and `candidate`, or `run 0`, `run 1`, and so on, by
their index in `runs` of the artifact. `null` and `not recorded` stay
[distinguishable](report-reader.md#missing-information). All text from the reports
is in code spans and [escaped](report-reader.md#markdown), so it never becomes
markup. The layout is not a format for programs, which must read the artifact.

[`baseline.md`][baseline example] and [`peers.md`][peers example] show summaries of
saved reports, and [`baseline.json`][baseline artifact] the artifact of the first.
In these test files, `VERSION` stands for the Probe version.

## Examples

The names are the [reference runs](execution-boundary.md#reference-runs).
"Success" is `success-v1`: 10 checks, of which 8 are judged and pass, one is
unsupported, and one is not applicable.

### Single checks

Each row is one shared judged check. The change applies when the first run is
the baseline and the second the candidate:

| Expected | First run | Second run | Verdict | Observation | Reason match | Change |
| --- | --- | --- | --- | --- | --- | --- |
| An acceptance or `truncated.value` | Rejects with `truncated.value` | Accepts as permitted | `all-pass` | `different` | `null` | `unchanged` |
| Rejection `truncated.value` | `truncated.value`, `exact` | `truncated`, `ancestor` | `all-pass` | `reason-only` | `different` | `unchanged`, `less-specific` |
| An element with the value `02` | Accepts `ff` | Accepts `ff` | `all-fail` | `identical` | `null` | `unchanged` |
| An acceptance | Rejects with `truncated` | Rejects with `other` | `all-fail` | `reason-only` | `null` | `unchanged` |
| An element with the value `02` | Accepts `02` | Accepts `ff` | `mixed` | `different` | `null` | `regression` |

The first row is not a disagreement about conformance, and the third is not
evidence of it.

### Two runs

| Baseline or first run | Candidate or second run | Shared judged | Result and reasons | Changes |
| --- | --- | --- | --- | --- |
| Success | The same run on another platform, or as version 3 | 8 | `equal` | 8 `unchanged`, 2 `not-judged` |
| Success | `mismatch-v1` | 8 | `different`: `verdict-differs`, `observation-differs`, `ci-differs` | 4 `regression`, 4 `unchanged`, 2 `not-judged` |
| `mismatch-v1` | `known-defects-v2` | 8 | `different`: `disposition-differs`, `ci-differs`. Policy only | 8 `unchanged`, 2 `not-judged`, and 4 dispositions `now-known` |
| Success | The same run, but one case has another digest | 7 | `incomplete`: `definition-changed` | 7 `unchanged`, 2 `not-judged`, 2 `incomparable` entries |
| Cases 1 to 3 pass | `crash-after-mismatch-v1` | 1 | `different`: `session-incomplete`, `execution-error`, `verdict-differs`, `observation-differs`, `ci-differs` | 1 `regression`, 3 `incomparable` |
| Cases 1 and 2 pass | `unsupported-responses` | 0 | `no-evidence`: `no-shared-judged-checks`, `support-differs`, `ci-differs` | 3 `support-lost` |
| Case 2 fails and is known, CI `success` | `stale-declaration-v2`: it passes, CI `failure` | 1 | `different`: `verdict-differs`, `observation-differs`, `ci-differs` | 1 `improvement` |
| `zero-judged-v1` | `zero-judged-v2` | 0 | `no-evidence`: `no-shared-judged-checks`, `ci-differs` | 2 `not-judged` |
| Success | `unusable-collection` | 0 | `no-evidence`: `no-shared-judged-checks`, `session-incomplete`, `check-missing`, `ci-differs` | 10 `incomparable` |

### Partial overlap

One run names the cases 1 to 3, with 4 checks, and the other the cases 3 to 5,
with 3 checks. All of them pass:

| Run | Selected | Common | Partial | Judged | Shared judged | Judged, not common |
| --- | --- | --- | --- | --- | --- | --- |
| Cases 1 to 3 | 4 | 1 | 3 | 4 | 1 | 3 |
| Cases 3 to 5 | 3 | 1 | 2 | 3 | 1 | 2 |

The result is `incomplete` with `check-missing`: the one shared check agrees, and
five entries are missing from one run as `case-not-named`. With the cases 1 and 2
against 3 to 5, no check is shared, and the result is `no-evidence`, although
every check of both runs passed. Naming the reports in the other order gives the
same peer artifact.

## Compatibility

- **Existing contracts.** The report, the adapter protocol, the known-defect
  declarations, the replay record, and all commands stay as they are.
- **Replay.** A [replay](replay.md#comparing-checks) asks whether one run is
  reproduced with verified inputs. A comparison needs no inputs other than the
  reports, and can never state that a result was reproduced.
- **New report versions.** Until this document specifies a version, its reports
  cannot be compared, even when the reader accepts them. This applies to version
  4: the [additions for version 4](adapter-isolation.md#replay-and-comparison) need
  a new version of the artifact.

[#49]: https://github.com/OpenTLV/opentlv-probe/issues/49
[#76]: https://github.com/OpenTLV/opentlv-probe/issues/76
[#77]: https://github.com/OpenTLV/opentlv-probe/issues/77
[#78]: https://github.com/OpenTLV/opentlv-probe/issues/78
[#79]: https://github.com/OpenTLV/opentlv-probe/issues/79
[baseline example]: ../tests/data/comparisons/baseline.md
[peers example]: ../tests/data/comparisons/peers.md
[baseline artifact]: ../tests/data/comparisons/baseline.json
[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119

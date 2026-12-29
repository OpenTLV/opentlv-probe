<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# OpenTLV Probe

OpenTLV Probe is the generic test runner for the [OpenTLV Corpus]. It runs
reviewed Corpus test cases against TLV implementations through adapters,
compares each observation with the Corpus expectation, and writes a
reproducible JSON report. One runner serves every Corpus domain. Probe
contains no format-specific logic and no adapter for a concrete library.

## Status

The installable Probe package
provides the `opentlv-probe` command-line interface and an experimental
Python API. They load one collection of a Corpus snapshot offline, validate
it, verify its definition digests, project its lifecycle, and select its
checks. They run the checks in one adapter session of version 1 of the
[adapter protocol] ([#19]) with bounded streams, timeouts, and process tree
cleanup ([#18]), evaluate each observation, and write a JSON report that
validates against the published [report schema](docs/report.md), with the
exit code as the CI result ([#21]), as described in [usage](#usage). The
[development readiness](docs/governance.md#development-readiness) record
lists the bootstrap evidence. The [release guide](docs/releasing.md)
explains how to verify the signed tag, wheel and source distribution and
install the verified wheel. Packages are available from the
[GitHub Releases page](https://github.com/OpenTLV/opentlv-probe/releases).

The design below was approved in [#16]. Phase 2 of [#16] delivers the first
minimal runner, and its child issues track each part. Loading, selection,
and digest verification are implemented ([#22]), and so are the support
checks from the adapter handshake, bounded adapter execution ([#18]), and
evaluation, reports, and exit codes ([#21]). The versioned
[known-defect declaration contract] is specified, Probe reads and
validates its documents ([#30]), matches declarations and applies the CI
policy that tolerates reviewed known defects ([#31]), and `run` reads them
with `--known-defects` and records them in report version 2 ([#32]). The
Corpus
[consumer contract] and [universal test case contract] define the data that
Probe consumes.

## Responsibilities

| Component | Owns | Does not own |
| --- | --- | --- |
| Probe | Offline loading and validation of a pinned Corpus snapshot; lifecycle selection; support and applicability checks; independent digest verification; the versioned adapter protocol; bounded adapter execution; generic evaluation; the versioned report schema; the versioned known-defect declaration contract | Case data, expectations, lifecycle state, domain-specific logic, concrete library adapters |
| [OpenTLV Corpus] | Reviewed test cases, normative domain contracts, the case contract and schemas, identities, lifecycle, and the definition digest | Execution, protocols, comparison code, reports, adapters |
| [OpenTLV TestLab] | Concrete library adapters, dependency pins, test execution configurations, hosted integration, evidence, and reviewed known-defect declarations | Expectations, the case contract, Probe's generic logic |

## Design

### Runtime and interfaces

- **Python 3.11 or later.** Probe is a Python package defined in
  `pyproject.toml`, with typed interfaces and `jsonschema` as a regular
  runtime dependency.
- **Command-line interface.** The CLI is the supported way to run Probe. A
  standard test execution needs no user-written Python.
- **Python API.** The Python API, the names that the `opentlv_probe`
  package exports, is experimental and unstable. Its interfaces may change
  in any release. The CLI and the API share one generic engine. API
  stability will be reconsidered after the first real extension.

### Test execution

1. **Load.** Validate the registry, the lifecycle log, each case envelope,
   the payload schema that the registry selects, and the collection
   constraints, offline, from one pinned Corpus snapshot. Reject invalid
   data from execution and report it as a Corpus defect.
2. **Select.** Select active conformance cases by default. Include
   deprecated cases only on explicit request. Never evaluate invalidated
   cases normatively, even when selected by ID. Examples and schema fixtures
   are not conformance evidence.
3. **Verify digests.** Verify each case against its definition digest with
   an independent implementation. Probe does not import or run Corpus
   contributor scripts.
4. **Execute.** Run each adapter as a separate process that speaks a
   versioned JSON Lines protocol. The adapter declares its identity,
   versions, supported configurations and requests, capabilities, and known
   implementation limits in a handshake. It receives only the subject and
   the request, never the expectation or the check ID. Probe uses no shell,
   enforces timeouts, bounds the captured output, and cleans up the process
   tree. Running the adapter is separate from judging conformance; the
   [execution boundary](docs/execution-boundary.md) defines which side owns
   each check, decision, and failure.
5. **Evaluate and report.** Compare observations with expectations
   generically, by structural equality and permitted alternatives, and
   report rejection reason matching separately. Write a JSON report that
   validates against a published, versioned schema and records check IDs,
   definition digests, observations, differences, versions, reproduction
   information, and the selected, attempted, and judged counts of each
   implementation. The [report](docs/report.md) specification defines it.
   The [offline report reader](docs/report-reader.md) validates and shows
   a saved report. `preflight` verifies the inputs for a
   [replay](docs/replay.md) of a recorded run, and `replay` runs it again
   and compares the results. `compare` [compares](docs/report-comparison.md) several
   saved reports.

The [adapter protocol] specification, its JSON Schemas, and example
transcripts are published together, so that an adapter can be written in
any language without reading Probe source code. TestLab will provide the
adapter for the OpenTLV library.

### Results and exit codes

Reports keep execution status, conformance verdict, reason match, finding
disposition, and CI result separate. A crash or timeout is an execution
error, never a rejection or proof of a library defect. The exit code
expresses the CI result:

| Exit code | Meaning |
| --- | --- |
| 0 | Successful, judged execution |
| 1 | Failed execution or insufficient evidence, including zero judged checks |
| 2 | Command-line misuse |
| 3 | Unresolved conformance mismatch |

An execution failure takes precedence over a mismatch. Without
known-defect declarations, every conformance mismatch is unresolved. The
[known-defect declaration contract] specifies how a reviewed declaration of
one exact implementation, check, definition digest, and observation
tolerates a known finding in the CI result without changing its verdict.
A stale required declaration, or a required declaration without evidence,
is a failure, exit code 1.

### Not planned for the first runner

Phase 2 excludes concrete adapters, additional transports, domain-specific
evaluators, triage of known defects, isolated crash reproduction, advanced
resource limits, richer reporting, replay, parallelism, plug-ins,
benchmarking, fuzzing, and releases.

## Usage

Install Probe with Python 3.11 or later from a checkout of this repository:

```sh
python -m pip install .
```

The installation provides the `opentlv-probe` command. `run` loads one
collection of a Corpus snapshot, verifies it, runs the selected checks with
an adapter, and writes the report. Everything after `--` is the adapter
command, which Probe starts without a shell:

```sh
opentlv-probe run --corpus path/to/opentlv-corpus --report report.json -- path/to/adapter
```

To reproduce the 18-check stub execution from a clean installation, see the
[TestLab handoff](docs/phase-2.md) for the commands, artifact pins and expected report.

The [report](docs/report.md#writing-a-report) specification lists the
options of `run`, the report members, and how the exit code is decided.

To apply reviewed [known-defect declarations][known-defect declaration contract],
name their document with `--known-defects`. Probe refuses an invalid
document before it starts the adapter, with exit code 2 and no report.
With the option, the report has version 2 and records each declaration,
its outcome, and the disposition of each finding; without it, the report
has version 1:

```sh
opentlv-probe run --corpus path/to/opentlv-corpus --known-defects known-defects.json --report report.json -- path/to/adapter
```

With `--report-version 3`, with or without `--known-defects`, the report has
version 3. It also records the edition of each check and the counts of each
[edition and request](docs/report.md#editions-and-requests), and lists those
without a judged check. An exit code of 0 does not mean that every edition and
request was judged, so for every report version, standard error lists
those that were not:

```sh
opentlv-probe run --corpus path/to/opentlv-corpus --report-version 3 --report report.json -- path/to/adapter
```

By default, all checks run in one adapter process, and the run ends when it
fails. For checks that do not depend on each other, `--restart-budget` continues
with the checks that were not sent in a new process, at most as often as you
permit, and `--isolation check` runs each check in a process of its own.
`--cpu-time-limit` and `--memory-limit` limit each process on Windows and Linux:

```sh
opentlv-probe run --corpus path/to/opentlv-corpus --restart-budget 3 --cpu-time-limit 10 --report report.json -- path/to/adapter
```

A failed check is never repeated, and the exit code is 1 after any failed process,
also when all later checks pass. If the platform cannot enforce a limit, no
adapter starts, unless you add `--best-effort-limits`. Each of these options
selects report version 4, which `replay` and `compare` do not support yet. The
[adapter isolation](docs/adapter-isolation.md#usage) specification explains how to
choose, and what isolation does not protect from.

`select` loads and verifies the collection the same way and lists the
checks that the selection yields. It executes nothing:

```sh
opentlv-probe select --corpus path/to/opentlv-corpus
```

| Option | Effect |
| --- | --- |
| `--corpus DIR` | The directory of the Corpus snapshot, such as a checkout of a Corpus release tag. Required |
| `--collection NAME` | `conformance`, the default, or `example`. Example cases are never conformance evidence |
| `--case ID` | Consider only the named case. Repeat it to name several. The lifecycle rules still apply |
| `--include-deprecated` | Also select deprecated cases |

The options of `select` are also options of `run`. Standard output has one
line per selected check, with the check ID, the verified definition digest,
and the lifecycle state, separated by tabs. Standard error lists Corpus
defects, excluded cases, and a summary. This output is informational; it
is not the report format.

The exit codes of `select`:

| Exit code | Meaning |
| --- | --- |
| 0 | The collection has no Corpus defects, and the selection is not empty |
| 1 | The collection has a Corpus defect, or the selection is empty |
| 2 | Command-line misuse, including a case ID that the collection does not contain and a snapshot path that is not a directory |

`validate` checks a saved report offline, without a Corpus snapshot or an
adapter, and `inspect` shows the run or one of its checks. Neither changes
the report:

```sh
opentlv-probe validate report.json
opentlv-probe inspect report.json
opentlv-probe inspect report.json --check fixed.flat.000001/decode
opentlv-probe inspect report.json --format markdown
```

`--format markdown` writes the same view as Markdown, for example for a CI job
summary, with all text of the report escaped.

The exit code of both commands is 0 for every valid report, also when the
recorded run failed, 1 for an invalid or unsupported report, and 2 for command-line
misuse. The [offline report reader](docs/report-reader.md) specification
defines the checks, the diagnostics, and the views.

`preflight` verifies whether a saved report can be replayed with the inputs
that you supply. It compares the snapshot, the known-defect document, and the
definition of each check with the recorded evidence, and never starts an
adapter:

```sh
opentlv-probe preflight report.json --corpus path/to/opentlv-corpus
opentlv-probe preflight report.json --corpus path/to/opentlv-corpus --check fixed.flat.000001/decode
opentlv-probe preflight report.json --corpus path/to/opentlv-corpus --known-defects known-defects.json
```

It shows each item as `verified`, `changed`, `missing` from the inputs,
`unavailable` in the report, or `unchecked`. Name the known-defect document
exactly when the source run had one. Recorded commands and paths are only
shown, never used. The exit code is 0 when every required input is verified,
1 otherwise, also for an invalid report, and 2 for command-line misuse. The
[replay](docs/replay.md#evidence) specification defines each item.

`replay` verifies the same inputs, runs the checks of the report again, or
only the one that `--check` names, and compares the results. You must give the
adapter command after `--`, because Probe never uses the recorded one:

```sh
opentlv-probe replay report.json --corpus path/to/opentlv-corpus --report fresh.json --record record.json -- path/to/adapter
opentlv-probe replay report.json --corpus path/to/opentlv-corpus --check fixed.flat.000001/decode --report fresh.json --record record.json -- path/to/adapter
```

It writes an ordinary report of the new run and a separate
[replay record](docs/replay.md#replay-record), and never changes the source
report. When an input is missing or changed, no adapter starts. The exit code
describes the reproduction and not conformance: a reproduced mismatch exits
with 0 and still has the verdict `fail`. Use `run` to decide conformance. The
[replay guide](docs/replay-guide.md) has examples for every report version that
run with the stub adapter.

| Exit code | Meaning |
| --- | --- |
| 0 | `reproduced`: every check in scope gave the recorded evidence again |
| 1 | `unverified`: for example, an input or identity changed, or the execution failed. Also an invalid report and output that cannot be written |
| 2 | Command-line misuse |
| 3 | `changed`: with verified inputs and identities, the outcome differs |

`compare` compares saved reports offline: two or more peers without a direction,
or a candidate with a named baseline. It writes the comparison as JSON, as
Markdown, or both, and never changes a report:

```sh
opentlv-probe compare --peers first.json second.json third.json --json comparison.json
opentlv-probe compare --baseline old.json --candidate new.json --json comparison.json --markdown comparison.md
```

Checks are compared only when their definitions are the same, and only checks
that every run judged can agree. Regressions and improvements exist only with a
named baseline. The result `equal` does not mean that the runs conform. The exit
code never says what the comparison found: it is 0 when the comparison was
written, 1 when the reports cannot be compared or an output cannot be written,
and 2 for command-line misuse. The [report comparison](docs/report-comparison.md#command)
specification defines the results, the JSON artifact, and the Markdown summary.
The [comparison guide](docs/comparison-guide.md) has examples for several
implementations, versions, and platforms, and describes the use in TestLab.

### Snapshot verification

Probe never uses the network. Choosing and pinning the snapshot belongs to
the test execution configuration. Probe verifies the snapshot as follows:

- **Snapshot boundary.** Probe resolves the `--corpus` directory once and
  then reads only regular files below it, through plain relative paths. A
  symbolic link or a Windows junction anywhere below the snapshot root is a
  Corpus defect, wherever it points, and so is an entry that is not a
  regular file where Probe expects one. The `--corpus` path itself may be
  a link.
- **Strict JSON.** Every document is UTF-8 without a byte order mark,
  without duplicate member names, with integers only within
  -(2^53 - 1) through 2^53 - 1 and without `-0`, and with strings of Unicode
  scalar values.
- **Schemas.** The registry, the lifecycle log, and each case are valid
  against the schema that their `schema` identity names, and each case also
  against the payload schema that the registry records for its edition.
  Each identity resolves to `schemas/<name>-<version>.schema.json` in the
  snapshot, whose `$id` must match. A schema must use JSON Schema Draft
  2020-12 and must not refer outside itself. Formats, such as dates, are
  checked.
- **Registry.** Identities are unique, reasons form the dotted hierarchy,
  each edition lists the ancestors of its reasons and only registered
  capabilities, and its payload schema and contract directory match its
  domain and edition.
- **Collection.** A case file is named after its ID and lies in the
  directory of its domain. Its namespace is registered for the collection,
  permits its standard, and has allocated its serial. Its rule set,
  requests, clauses, and capabilities are registered for its edition, and
  its expected reasons are leaves of that edition. Assertion keys are
  unique, never reuse a removed key, and no two assertions repeat a request
  and its `requires`. Related cases exist in the same collection.
- **Lifecycle and digests.** Probe projects the lifecycle log in `seq`
  order: each event must be permitted from the current state, bound to the
  current definition digest, and name an active replacement where it names
  one. Probe computes each case's definition digest with its own
  implementation of the contract's canonical JSON and SHA-256 computation,
  and the projected digest must equal it. A correction after the phase
  boundary is rejected.

A case that fails a check is a Corpus defect and is never selected. A case
whose case schema identity Probe does not support is unsupported, not a
defect. An invalid registry or lifecycle log makes the whole collection
unusable. Active cases are selected by default. Deprecated cases need
`--include-deprecated`, also when named with `--case`. Invalid cases are
never selected.

Probe does not enforce the Corpus contributor rules that do not affect the
meaning of a case: member order, ascending order of tags, related cases,
and removed keys, case-insensitive uniqueness of contributor identities,
review independence, licenses, and the history rules that compare
revisions. The Corpus checks them before its data is merged. Probe never
imports or runs Corpus contributor tools.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/opentlv_probe/` | The Probe package: command-line interface, snapshot boundary, loader, digest, lifecycle projection, selection, support decisions, adapter protocol records, bounded adapter execution in one or more sessions, evaluation, known-defect declarations and their matching, the CI policy, reports, the offline report reader with its views, the verification of recorded evidence, the replay of a recorded run, the comparison of saved reports, and the reader of [Callgrind profiles](docs/energy-evidence.md#reading-profiles) with the [estimate of energy](docs/energy-evidence.md#estimating-energy), which no command uses yet |
| `src/opentlv_probe/protocol/` | The JSON Schemas and example transcripts of the [adapter protocol] |
| `src/opentlv_probe/report/` | The JSON Schemas of the [report](docs/report.md) versions |
| `src/opentlv_probe/comparison/` | The JSON Schema of the [report comparison](docs/report-comparison.md#comparison-artifact) |
| `src/opentlv_probe/declarations/` | The JSON Schema and examples of the [known-defect declaration contract] |
| `src/opentlv_probe/companion/` | The JSON Schemas and examples of the [measured workload](docs/workload.md) and of the [Callgrind profile and energy calibration](docs/energy-evidence.md) |
| `tests/` | Tests and Probe-owned stub responses for the external Corpus snapshot |
| `scripts/` | The release asset tool, which builds, verifies, and attaches the release assets; see [releasing](docs/releasing.md) |
| `pyproject.toml` | Package metadata, the runtime dependency, and the command entry point |
| `docs/` | The adapter protocol, [adapter isolation, continuation, and resource limits](docs/adapter-isolation.md), report, offline report reader, replay, report comparison, known-defect declaration, [workload](docs/workload.md), and [energy evidence](docs/energy-evidence.md) specifications, the replay and comparison guides, the execution boundary, contributor and release documentation, and the governance record |
| `LICENSES/` | License texts referenced by the SPDX metadata |
| `.github/` | Workflows, including Full CI and the Release workflow, and Dependabot configuration |

## Development

The [development guide](docs/development.md) describes how to set up a clean
checkout, install the pinned contributor tools, run the local quality
checks and the tests, and update the pins. [Continuous integration](docs/ci.md)
describes the hosted checks. The contributor tools are not dependencies of
Probe.

## Contributing

For a bug, proposal, or maintenance task, start with the
[issue chooser](https://github.com/OpenTLV/opentlv-probe/issues/new/choose).
Follow the shared [contribution guidelines] for branch names, commit messages,
pull requests, labels, and changelog entries. The [code of conduct] applies
to project discussions and reviews.

For usage questions, consult the [support guide].
Report a suspected vulnerability privately through the [security policy].

Changes reach `main` through pull requests with signed commits, as defined
by the organization [governance baseline]. The
[repository governance record](docs/governance.md) lists the settings that
maintainers have verified. Notable changes are listed in the
[changelog](CHANGELOG.md).

## License

OpenTLV Probe is distributed under the [MIT License](LICENSE). Each file
carries SPDX copyright and license metadata, as described in
[licensing metadata](docs/licensing.md).

[#16]: https://github.com/OpenTLV/opentlv-probe/issues/16
[#18]: https://github.com/OpenTLV/opentlv-probe/issues/18
[#19]: https://github.com/OpenTLV/opentlv-probe/issues/19
[#21]: https://github.com/OpenTLV/opentlv-probe/issues/21
[#22]: https://github.com/OpenTLV/opentlv-probe/issues/22
[#30]: https://github.com/OpenTLV/opentlv-probe/issues/30
[#31]: https://github.com/OpenTLV/opentlv-probe/issues/31
[#32]: https://github.com/OpenTLV/opentlv-probe/issues/32
[adapter protocol]: docs/adapter-protocol.md
[known-defect declaration contract]: docs/known-defects.md
[OpenTLV Corpus]: https://github.com/OpenTLV/opentlv-corpus
[OpenTLV TestLab]: https://github.com/OpenTLV/opentlv-testlab
[consumer contract]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/architecture.md#consumer-contract
[universal test case contract]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/test-case-contract.md
[contribution guidelines]: https://github.com/OpenTLV/.github/blob/main/CONTRIBUTING.md
[code of conduct]: https://github.com/OpenTLV/.github/blob/main/CODE_OF_CONDUCT.md
[support guide]: https://github.com/OpenTLV/.github/blob/main/SUPPORT.md
[security policy]: https://github.com/OpenTLV/opentlv-probe/security/policy
[governance baseline]: https://github.com/OpenTLV/.github/blob/main/docs/governance.md

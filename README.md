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

Probe runs against a pinned release-scoped Corpus snapshot. Protocol 2 adapters
declare each request and its configuration schema independently. Single-session
reports use version 5. Runs with isolation or resource controls use version 6.
The [upgrade guide](docs/release-scoped-upgrade.md) describes the tested inputs,
adapter changes, selection, declarations, replay and comparison.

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

```sh
opentlv-probe select --corpus corpus --request urn:opentlv:corpus:standard:fixed flat lookup strict all
opentlv-probe run --corpus corpus --report run.json -- path/to/adapter
opentlv-probe check run.json
opentlv-probe inspect run.json --format markdown
opentlv-probe preflight run.json --corpus corpus
opentlv-probe replay run.json --corpus corpus --report fresh.json --record replay.json -- path/to/adapter
opentlv-probe compare --baseline run.json --candidate fresh.json --markdown comparison.md
```

Use `--case` or repeat `--request` to narrow a selection. The Python API exposes
the same policy through `SelectionPolicy.of(requests=...)`. The
[adapter protocol](docs/adapter-protocol.md) specifies the wire records. The
[report contract](docs/report.md) defines the group counts, findings and exit codes.
For bounded execution and continuation see [adapter isolation](docs/adapter-isolation.md).

### Estimated energy

The optional command `energy` compares the event counts of saved Callgrind
profiles offline and, with a validated calibration, their estimated energy:

```sh
opentlv-probe energy first.json second.json --calibration target.json --json energy.json --markdown energy.md
```

An estimate is a prediction with an uncertainty, not a measurement. No real
target is supported yet, so real profiles give counts only. The
[energy guide](docs/energy-guide.md) has an example with synthetic evidence. No
conformance report, verdict, or CI result depends on this command.

### Time and memory

The optional command `performance` compares saved time and memory measurements of
a candidate with a baseline offline:

```sh
opentlv-probe performance --baseline old-time.json old-heap.json --candidate new-time.json new-heap.json --markdown performance.md
```

Each quantity has its own result, and too few or overlapping samples are
`inconclusive`. Probe measures nothing itself. The
[performance guide](docs/performance-guide.md) has examples with synthetic
evidence and the steps to collect measurements, and the
[performance evidence](docs/performance-evidence.md#comparing-measurements)
specifies the results. No conformance report, verdict, or CI result depends on
this command.

### Snapshot verification

Probe inspects both collections for incompatible identities and verifies the registry,
schemas, selected collection's lifecycle and definition digests before running checks.
The report records hashes of the captured bytes and the commit when these match Git.
The [upgrade guide](docs/release-scoped-upgrade.md) gives the pin and digest algorithm.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/opentlv_probe/` | The Probe package: command-line interface, snapshot boundary, loader, digest, lifecycle projection, selection, support decisions, adapter protocol records, bounded adapter execution in one or more sessions, evaluation, known-defect declarations and their matching, the CI policy, reports, the offline report reader with its views, the verification of recorded evidence, the replay of a recorded run, the comparison of saved reports, the reader of [Callgrind profiles](docs/energy-evidence.md#reading-profiles) with the [estimate and comparison of energy](docs/energy-evidence.md#comparing-energy), and the reader of [time and memory measurements](docs/performance-evidence.md#reading-measurements) with their [comparison](docs/performance-evidence.md#comparing-measurements) |
| `src/opentlv_probe/protocol/` | The JSON Schemas and example transcripts of the [adapter protocol] |
| `src/opentlv_probe/report/` | The JSON Schemas of the [report](docs/report.md) versions |
| `src/opentlv_probe/comparison/` | The JSON Schemas of the [report comparison](docs/report-comparison.md#comparison-artifact), the [energy comparison](docs/energy-evidence.md#energy-comparison-artifact), and the [performance comparison](docs/performance-evidence.md#performance-comparison-artifact) |
| `src/opentlv_probe/declarations/` | The JSON Schema and examples of the [known-defect declaration contract] |
| `src/opentlv_probe/companion/` | The JSON Schemas and examples of the [measured workload](docs/workload.md), of the [Callgrind profile and energy calibration](docs/energy-evidence.md), and of the [performance measurement](docs/performance-evidence.md) |
| `tests/` | Tests and Probe-owned stub responses for the external Corpus snapshot |
| `scripts/` | The release asset tool, which builds, verifies, and attaches the release assets; see [releasing](docs/releasing.md) |
| `pyproject.toml` | Package metadata, the runtime dependency, and the command entry point |
| `docs/` | The adapter protocol, [adapter isolation, continuation, and resource limits](docs/adapter-isolation.md), report, offline report reader, replay, report comparison, known-defect declaration, [workload](docs/workload.md), [energy evidence](docs/energy-evidence.md), and [performance evidence](docs/performance-evidence.md) specifications, the replay, comparison, [energy](docs/energy-guide.md), and [performance](docs/performance-guide.md) guides, the execution boundary, contributor and release documentation, and the governance record |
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

[adapter protocol]: docs/adapter-protocol.md
[known-defect declaration contract]: docs/known-defects.md
[OpenTLV Corpus]: https://github.com/OpenTLV/opentlv-corpus
[OpenTLV TestLab]: https://github.com/OpenTLV/opentlv-testlab
[contribution guidelines]: https://github.com/OpenTLV/.github/blob/main/CONTRIBUTING.md
[code of conduct]: https://github.com/OpenTLV/.github/blob/main/CODE_OF_CONDUCT.md
[support guide]: https://github.com/OpenTLV/.github/blob/main/SUPPORT.md
[security policy]: https://github.com/OpenTLV/opentlv-probe/security/policy
[governance baseline]: https://github.com/OpenTLV/.github/blob/main/docs/governance.md

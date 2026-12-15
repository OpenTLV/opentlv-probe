<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# OpenTLV Probe

OpenTLV Probe will be the generic test runner for the [OpenTLV Corpus]. It
will run reviewed Corpus test cases against TLV implementations through
adapters, compare each observation with the Corpus expectation, and write a
reproducible JSON report. One runner will serve every Corpus domain. Probe
will contain no format-specific logic and no adapter for a concrete library.

## Status

Probe is not implemented yet. The repository contains documentation,
licensing metadata, the governance record, and the local and hosted quality
checks. It contains no package, command-line interface, Python API,
protocol specification, or report schema. The
[development readiness](docs/governance.md#development-readiness) record
lists the bootstrap evidence and the deferred release work.

The design below was approved in [#16]. Everything in it is planned, not
implemented. Phase 2 of [#16] delivers the first minimal runner, and its child
issues track each part. The Corpus [consumer contract] and
[universal test case contract] define the data that Probe will consume.

## Responsibilities

| Component | Owns | Does not own |
| --- | --- | --- |
| Probe | Offline loading and validation of a pinned Corpus snapshot; lifecycle selection; support and applicability checks; independent digest verification; the versioned adapter protocol; bounded adapter execution; generic evaluation; the versioned report schema | Case data, expectations, lifecycle state, domain-specific logic, concrete library adapters |
| [OpenTLV Corpus] | Reviewed test cases, normative domain contracts, the case contract and schemas, identities, lifecycle, and the definition digest | Execution, protocols, comparison code, reports, adapters |
| [OpenTLV TestLab] | Concrete library adapters, dependency pins, test execution configurations, hosted integration, and evidence | Expectations, the case contract, Probe's generic logic |

## Planned design

### Runtime and interfaces

- **Python 3.11 or later.** Probe will be a Python package defined in
  `pyproject.toml`, with typed interfaces and `jsonschema` as a regular
  runtime dependency.
- **Command-line interface.** The CLI will be the supported way to run
  Probe. A standard test execution will need no user-written Python.
- **Python API.** The Python API will be experimental and unstable. Its
  interfaces may change in any release. The CLI and the API will share one
  generic engine. API stability will be reconsidered after the first real
  extension.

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
   an independent implementation. Probe will not import or run Corpus
   contributor scripts.
4. **Execute.** Run each adapter as a separate process that speaks a
   versioned JSON Lines protocol. The adapter declares its identity,
   versions, supported configurations and requests, capabilities, and known
   implementation limits in a handshake. It receives only the subject and
   the request, never the expectation or the check ID. Probe uses no shell,
   enforces timeouts, bounds the captured output, and cleans up the process
   tree.
5. **Evaluate and report.** Compare observations with expectations
   generically, by structural equality and permitted alternatives, and
   report rejection reason matching separately. Write a JSON report that
   validates against a published, versioned schema and records check IDs,
   definition digests, observations, versions, and reproduction
   information.

Probe will publish the protocol specification, its JSON Schemas, and
example transcripts together, so that an adapter can be written in any
language without reading Probe source code. TestLab will provide the adapter
for the OpenTLV library.

### Results and exit codes

Reports will keep execution status, conformance verdict, reason match,
finding disposition, and CI result separate. A crash or timeout is an
execution error, never a rejection or proof of a library defect. The exit
code will express the CI result:

| Exit code | Meaning |
| --- | --- |
| 0 | Successful, judged execution |
| 1 | Failed execution or insufficient evidence, including zero judged checks |
| 2 | Command-line misuse |
| 3 | Unresolved conformance mismatch |

An execution failure takes precedence over a mismatch.

### Not planned for the first runner

Phase 2 excludes concrete adapters, additional transports, domain-specific
evaluators, triage of known defects, isolated crash reproduction, advanced
resource limits, richer reporting, replay, parallelism, plug-ins,
benchmarking, fuzzing, and releases.

## Repository layout

| Path | Contents |
| --- | --- |
| `docs/` | Contributor documentation and the governance record |
| `LICENSES/` | License texts referenced by the SPDX metadata |
| `.github/` | Workflows and Dependabot configuration |

No source, test, or package directories exist yet. They are added together
with the first implementation.

## Development

The [development guide](docs/development.md) describes how to set up a clean
checkout, install the pinned contributor tools, run the local quality
checks, and update the tool pins. [Continuous integration](docs/ci.md)
describes the hosted checks. The contributor tools are written in Python,
but they are not dependencies of Probe.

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
[OpenTLV Corpus]: https://github.com/OpenTLV/opentlv-corpus
[OpenTLV TestLab]: https://github.com/OpenTLV/opentlv-testlab
[consumer contract]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/architecture.md#consumer-contract
[universal test case contract]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/test-case-contract.md
[contribution guidelines]: https://github.com/OpenTLV/.github/blob/main/CONTRIBUTING.md
[code of conduct]: https://github.com/OpenTLV/.github/blob/main/CODE_OF_CONDUCT.md
[support guide]: https://github.com/OpenTLV/.github/blob/main/SUPPORT.md
[security policy]: https://github.com/OpenTLV/opentlv-probe/security/policy
[governance baseline]: https://github.com/OpenTLV/.github/blob/main/docs/governance.md

<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# OpenTLV Probe

**Test a type-length-value (TLV) implementation against documented conformance
cases, and get a JSON report that explains every result.**

[Checks](docs/ci.md)
· [Releases](https://github.com/OpenTLV/opentlv-probe/releases)
· [Documentation](#documentation)

[![Quality checks on main](https://github.com/OpenTLV/opentlv-probe/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/OpenTLV/opentlv-probe/actions/workflows/quality.yml?query=branch%3Amain)

Probe is a command-line tool. A run has three parts:

- The [OpenTLV Corpus] supplies the cases: an input, a request such as "decode
  this", and the expected result.
- An **adapter** is a small program that you write, in any language. It passes each
  input to your implementation and returns what the implementation observed.
- **Probe** sends the inputs to the adapter, compares each observation with the
  expected result, and writes the report. The adapter never sees the expectation.

You always name one exact Corpus revision, so that a run can be repeated.
[OpenTLV TestLab] has adapters for concrete libraries.

## Usage

Start with a selection, which needs no adapter. Then run one check with the test
adapter of this repository, and read its report.

### Install

You need Git and Python 3.11 or later. Clone Probe, and next to it the Corpus
release that Probe is tested with:

```sh
git clone https://github.com/OpenTLV/opentlv-probe.git
git clone --branch v0.3.0 https://github.com/OpenTLV/opentlv-corpus.git
cd opentlv-probe
python -m venv .venv
```

If your system has no `python` command, use `python3`, or `py` on Windows, for the last
step.

Activate the environment with `. .venv/bin/activate` on Linux and macOS, or
`.venv\Scripts\Activate.ps1` in PowerShell. Then install Probe:

```sh
python -m pip install .
```

Run all further commands in this directory. Only the installation needs a network
connection.

### Select checks

`select` verifies the Corpus files and lists the checks that a run would use:

```sh
opentlv-probe select --corpus ../opentlv-corpus --case fixed.flat.000003
```

Exit code 0. The output has the check ID, the digest of its definition, and its state:

```text
fixed.flat.000003/decode  sha256:620ddbb1b649797d923e85e4693e1bc79ffb61940e18aef845ad5641a6b56604  active
summary: selected 1 check of 1 case from the conformance collection, excluded 0 cases, found 0 Corpus defects
```

Without `--case`, the command lists all 2,457 checks. You can also
[select by format, rule set, tag, or request](docs/selection.md), and save a selection
as an [execution plan](docs/execution-plan.md).

### Run a check

The [case](https://github.com/OpenTLV/opentlv-corpus/blob/v0.3.0/fixed/cases/fixed.flat.000003.json)
has three elements in its input. Everything after `--` is the command that starts the
adapter. This one is a [stub](tests/stub_adapter.py) with scripted answers and no TLV
library. Its answer for this case is wrong on purpose:

```sh
opentlv-probe run --corpus ../opentlv-corpus --case fixed.flat.000003 --report run.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 3, because the observation differs from the expected result:

```text
session: completed
summary: 1 selected, 1 attempted, 1 judged, 0 passed, 1 failed, 0 unsupported, 0 not applicable, 0 errors
result: mismatch (exit code 3); reasons: unresolved-mismatch
```

### Read the report

`validate` checks that the saved report is valid and consistent. It does not repeat
the result of the run:

```sh
opentlv-probe validate run.json
```

Exit code 0:

```text
valid: report version 5, recorded CI result mismatch (exit code 3)
```

`inspect` shows the report, or one of its checks:

```sh
opentlv-probe inspect run.json --check fixed.flat.000003/decode
```

Exit code 0. This is an extract:

```text
  execution status: completed
  verdict: fail
  differences:
    expected result 0:
      changes:
        pointer: "/elements/2"
          expected: {"tag": "0506", "value": "ddeeff"}
          observed: not recorded
  disposition: unresolved
```

The adapter answered (`completed`), but its answer has no third element
(`/elements/2`, counted from zero). The verdict is therefore `fail`, and no
[known-defect declaration](docs/known-defects.md) covers it (`unresolved`). For a report
to share, add `--format markdown`.

### Mismatch or failed execution

A mismatch is a result about the implementation. A crash is not: Probe got no
observation to judge. Here the stub crashes on the same check:

```sh
opentlv-probe run --corpus ../opentlv-corpus --case fixed.flat.000003 --report crash.json -- python -I tests/stub_adapter.py crash
```

Exit code 1. The last lines of the output are:

```text
summary: 1 selected, 1 attempted, 0 judged, 0 passed, 0 failed, 0 unsupported, 0 not applicable, 1 errors
not judged: urn:opentlv:corpus:standard:fixed flat decode strict sequence: 1 selected, 1 errors
result: failure (exit code 1); reasons: session-failed, execution-error, no-judged-checks
```

### Results and exit codes

`run` returns one of these exit codes:

| Exit code | Meaning |
| --- | --- |
| 0 | Successful, judged execution |
| 1 | Failed execution or insufficient evidence, including zero judged checks |
| 2 | Command-line misuse |
| 3 | Unresolved conformance mismatch |

If a run has both a failure and a mismatch, the exit code is 1. Exit code 0 does not
mean that every selected check was judged: read the counts of unsupported checks too.
The [report specification](docs/report.md#ci-result-and-exit-code) lists every reason.
`validate`, `inspect`, `replay`, and `compare` have
[exit codes of their own](#read-and-compare-reports).

### Test your implementation

- **With an existing adapter:** follow TestLab's
  [build](https://github.com/OpenTLV/opentlv-testlab/blob/main/docs/dependencies.md#build-from-a-clean-checkout)
  and [Fixed TLV run](https://github.com/OpenTLV/opentlv-testlab/blob/main/docs/fixed-execution.md)
  for the OpenTLV library. TestLab pins its own Probe and Corpus revisions, so use those
  for that run.
- **With your own adapter:** start with the
  [adapter checklist](docs/adapter-protocol.md#adapter-checklist) and the
  [example session](docs/adapter-protocol.md#example-transcripts). Then put the command
  of your adapter after `--`.

## Status

- **Revision.** This page describes `main`, which is ahead of the latest release. Probe
  v0.1.0 reads Corpus v0.2.0 and has fewer commands. The
  [upgrade guide](docs/release-scoped-upgrade.md) lists the revisions that work together.
- **Coverage.** Corpus v0.3.0 has 1,173 cases of Fixed TLV and 796 of BER-TLV. Probe has
  no format-specific code, and judges a check only if the adapter declares support for it.
- **Interfaces.** The command line is the supported interface. The Python API, the names
  that `opentlv_probe` exports, is experimental and can change in any release.
- **Contracts.** Adapters use protocol version 2. Reports have version 5, or version 6
  for a run with isolation or resource limits, and version 7 for an execution plan.

Limitations:

- An adapter runs with your permissions. Isolation separates sessions, but it is
  [not a sandbox](docs/adapter-isolation.md#principles).
- Limits of CPU time and memory work on Windows and Linux,
  [not on macOS](docs/adapter-isolation.md#platforms). Hosted checks run on Linux only.
- `performance` compares saved measurements and does not measure. `energy` has no
  supported real target yet, so real profiles give counts only.

## Documentation

### Select checks

- [Selection](docs/selection.md): the filters for checks and how they combine.
- [Execution plan](docs/execution-plan.md): save the exact checks and their independent
  groups, verify them again with a snapshot, and run them one after the other or several
  at the same time.

### Write an adapter

- [Adapter protocol](docs/adapter-protocol.md): the JSON Lines records, with
  [schemas and examples](src/opentlv_probe/protocol/).
- [Isolation, continuation, and resource limits](docs/adapter-isolation.md): a session
  for each check, a restart after a crash, and limits of CPU time and memory.
- [Known-defect declarations](docs/known-defects.md): accept one reviewed finding in the
  CI result without changing its verdict.

### Read and compare reports

- [Report](docs/report.md): every member, verdict, and count.
- [`validate` and `inspect`](docs/report-reader.md#commands-and-exit-codes): read a saved
  report without a Corpus or an adapter.
- [`preflight` and `replay`](docs/replay-guide.md): verify the inputs of a saved run, and
  run it again. See the [specification](docs/replay.md#commands-and-exit-codes).
- [`compare`](docs/comparison-guide.md): compare implementations, versions, or platforms.
  See the [specification](docs/report-comparison.md#command).

### Performance and energy

These commands read saved evidence offline. They never affect a conformance report,
verdict, or CI result.

- [`performance`](docs/performance-guide.md): compare time and memory with a baseline.
  See the [evidence](docs/performance-evidence.md).
- [`energy`](docs/energy-guide.md): compare the event counts of Callgrind profiles, and
  estimate energy with a validated calibration. See the [evidence](docs/energy-evidence.md).
- [Workload](docs/workload.md): the identity that both kinds of evidence share.

### Work on Probe

- [Development guide](docs/development.md): set up a checkout, run the checks and tests,
  and find your way in the [repository](docs/development.md#repository-layout).
- [Execution boundary](docs/execution-boundary.md): how running an adapter is separate
  from judging its answers.
- [Continuous integration](docs/ci.md), [releasing](docs/releasing.md), and the
  [governance record](docs/governance.md).

## Contributing

For a bug, proposal, or maintenance task, start with the
[issue chooser](https://github.com/OpenTLV/opentlv-probe/issues/new/choose).
Follow the shared [contribution guidelines] for branch names, commit messages,
pull requests, labels, and changelog entries. The [code of conduct] applies
to project discussions and reviews. Notable changes are listed in the
[changelog](CHANGELOG.md).

For usage questions, consult the [support guide].
Report a suspected vulnerability privately through the [security policy].

## License

OpenTLV Probe is distributed under the [MIT License](LICENSE). Each file
carries SPDX copyright and license metadata, as described in
[licensing metadata](docs/licensing.md).

[OpenTLV Corpus]: https://github.com/OpenTLV/opentlv-corpus
[OpenTLV TestLab]: https://github.com/OpenTLV/opentlv-testlab
[contribution guidelines]: https://github.com/OpenTLV/.github/blob/main/CONTRIBUTING.md
[code of conduct]: https://github.com/OpenTLV/.github/blob/main/CODE_OF_CONDUCT.md
[support guide]: https://github.com/OpenTLV/.github/blob/main/SUPPORT.md
[security policy]: https://github.com/OpenTLV/opentlv-probe/security/policy

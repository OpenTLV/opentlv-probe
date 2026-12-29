<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Reproduce the Probe CLI handoff

This handoff documents the pinned numbered toolchain. For current runs
use the [release-scoped upgrade guide](release-scoped-upgrade.md).

The default selection covers 18 active Fixed edition 1 checks,
`fixed.flat.000001/decode` through `fixed.flat.000018/decode`. The
adapter in this execution is Probe's scripted stub. Its observations
exercise the runner and identify `stub-implementation` in the report.

## Integration pins for TestLab

| Artifact | Immutable source | Contract |
| --- | --- | --- |
| Corpus runtime data | [Corpus commit 07e8541618ca216a83d4c7d995eadf5e58291cbb][corpus] | Registry, lifecycle, schemas and case definitions at one revision |
| Probe CLI and adapter protocol | [Probe commit ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb][probe] | Package `0.1.0.dev0`, JSON Lines protocol version `1`, [wire specification][wire], [four message schemas and transcripts][protocol] |
| Report | [Report schema at the same Probe commit][report] | JSON Schema Draft 2020-12, schema ID `urn:opentlv:probe:schema:report:1` |

TestLab can install the runner from the full Probe commit above. The
installed package includes the message schemas under `opentlv_probe/protocol/schemas/`,
the sample sessions under `opentlv_probe/protocol/transcripts/1/`, and
the report schema under `opentlv_probe/report/schemas/`. Pin the adapter
build and its library version alongside both repository SHAs when recording
a TestLab execution. The report records the selected protocol, adapter
identity, implementation identity, effective controls and reproduction
command. Its Corpus file hashes and check digests identify the data used.

## Select the Corpus checkout

Run the commands below from the Probe checkout. With the reviewed Corpus
data in the adjacent `../opentlv-corpus` checkout, the test suite uses it
directly. The CLI takes the path through `--corpus`.

To prepare that checkout on a machine that only has Probe:

```sh
git clone --no-checkout https://github.com/OpenTLV/opentlv-corpus.git ../opentlv-corpus
git -C ../opentlv-corpus switch --detach 07e8541618ca216a83d4c7d995eadf5e58291cbb
```

If your existing Corpus working tree contains different case data, create
a separate worktree from its local Git objects:

```sh
git -C ../opentlv-corpus worktree add --detach ../corpus-phase1 07e8541618ca216a83d4c7d995eadf5e58291cbb
```

In that setup pass `--corpus ../corpus-phase1` to the CLI and set
`OPENTLV_CORPUS` for the tests (`export OPENTLV_CORPUS=../corpus-phase1`
in a POSIX shell or `$env:OPENTLV_CORPUS = '../corpus-phase1'` in PowerShell).

## Clean installation and stub run

From the Probe checkout containing this guide and its test fixtures, create
a Python 3.11+ virtual environment. On POSIX, run the following commands.
On Windows PowerShell, activate with `.\.venv-test\Scripts\Activate.ps1`
in place of the second line.

```sh
python -m venv .venv-test
. .venv-test/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements-test.txt
python -m pip install --no-deps --no-build-isolation .
python -m pip check
opentlv-probe run --corpus ../opentlv-corpus --report phase1-report.json -- python -I tests/stub_adapter.py scripted responses=tests/data/phase-1-responses.json
```

Expect exit 0. In `implementations[0].counts`, `selected`, `attempted`,
`judged` and `pass` are all 18. Eleven observations accept and seven reject
with an exact reason match. With the generic stub's default empty acceptance,
the same execution produces deliberate observation mismatches and exit 3.
Both commands write reports validated by the CLI.

```sh
opentlv-probe run --corpus ../opentlv-corpus --report mismatch-report.json -- python -I tests/stub_adapter.py ok
```

Keep the JSON report and the repository SHAs with the execution record.
For TestLab, use its pinned Corpus checkout with `--corpus` and supply the
adapter executable and its arguments after `--`. Check the report's
`schema` identity and validate the JSON against the [pinned report schema][report].
The [report specification][spec] describes how to interpret zero judged
checks (exit 1), CLI misuse (exit 2), and execution failures alongside
mismatches (exit 1).

## Known-defect policy with synthetic mismatches

The stub implementation has no real defects. Probe's
`tests/data/known-defect-responses.json` scripts the phase 1 observations
with three synthetic mismatches, and `tests/data/known-defects.json`
declares exactly those as reviewed, required [known defects](known-defects.md)
of `stub-implementation` version `0`:

| Check | Synthetic observation | Finding |
| --- | --- | --- |
| `fixed.flat.000003/decode` | An acceptance without the last of three elements | `SYN-001` |
| `fixed.flat.000005/decode` | A rejection, `truncated.value`, of an element with an empty value | `SYN-002` |
| `fixed.flat.000016/decode` | An acceptance of the first element of input with a truncated value | `SYN-003` |

Run the same execution without and with the declarations:

```sh
opentlv-probe run --corpus ../opentlv-corpus --report undeclared-report.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
opentlv-probe run --corpus ../opentlv-corpus --known-defects tests/data/known-defects.json --report known-defects-report.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

The first command exits 3 with report version 1 and three `unresolved`
findings. The second exits 0 with report version 2: its three
declarations are `matched`, and the three findings are `known`. Their
verdicts stay `fail`, with the same observations and differences. In
`implementations[0].counts`, `judged` is 18, `pass` 15, `fail` 3, `known`
3, and `unresolved` 0. The integration pins above predate known-defect
declarations. Pin a Probe commit that contains this section to use
`--known-defects`.

The installed-CLI test `tests/test_known_defect_cli.py` changes temporary
copies of both files and verifies each outcome of the
[CI policy](known-defects.md#findings-and-the-ci-result):

| Scenario | Declaration outcome | Exit code | Reasons |
| --- | --- | --- | --- |
| Synthetic mismatches without `--known-defects` | None | 3 | `unresolved-mismatch` |
| Exact reviewed declarations, also with their members in another order | `matched` | 0 | None |
| The declarations proposed instead of reviewed | `matched`, findings `unresolved` | 3 | `unresolved-mismatch` |
| The phase 1 observations, so every declared defect is fixed | `stale`, `passed` | 1; 0 if not required | `stale-declaration` if required |
| Another observation of a declared check: a rejection in place of an acceptance, a rejection without its reason, or another acceptance | `stale`, `observation-changed` | 1; 3 if not required | `stale-declaration` if required, `unresolved-mismatch` |
| A declaration with another definition digest | `stale`, `digest-changed` | 1 | `stale-declaration`, `unresolved-mismatch` |
| A declared check unsupported under a declared limit | `missing-evidence` | 1; 0 if not required | `missing-evidence` if required |
| A `bad-request` response to a declared check | `missing-evidence` | 1 | `execution-error`, and `missing-evidence` if required |
| An adapter crash or a response timeout | `missing-evidence` | 1 | `session-failed`, `execution-error`, `no-judged-checks`, and `missing-evidence` if required |

Each scenario runs once without and once with the declarations. The test
checks that the adapter receives the same bytes and no finding reference,
that every check keeps its evidence, and that each report is valid against
its installed schema, including the declaration references of version 2.

## Verification

```sh
python -m unittest discover --start-directory tests --verbose
```

The installed-CLI test checks every wire request, check ID and scripted
observation and validates the emitted file against the installed report
schema. The suite also exercises the published digest vectors, lifecycle
selection, support and limit handling, comparison, protocol failures,
bounded streams, descendant cleanup and exit precedence.
The [test data inventory](../tests/data/README.md) records the source files
and pin-update procedure. The [quality workflow](ci.md#quality) retains
the full stub report and the known-defect report in its log.

[corpus]: https://github.com/OpenTLV/opentlv-corpus/tree/07e8541618ca216a83d4c7d995eadf5e58291cbb
[probe]: https://github.com/OpenTLV/opentlv-probe/tree/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb
[wire]: https://github.com/OpenTLV/opentlv-probe/blob/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb/docs/adapter-protocol.md
[protocol]: https://github.com/OpenTLV/opentlv-probe/tree/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb/src/opentlv_probe/protocol
[report]: https://github.com/OpenTLV/opentlv-probe/blob/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb/src/opentlv_probe/report/schemas/report-1.schema.json
[spec]: https://github.com/OpenTLV/opentlv-probe/blob/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb/docs/report.md

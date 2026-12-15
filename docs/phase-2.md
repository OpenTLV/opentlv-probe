<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Reproduce the Probe CLI handoff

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
the full stub report in its log.

[corpus]: https://github.com/OpenTLV/opentlv-corpus/tree/07e8541618ca216a83d4c7d995eadf5e58291cbb
[probe]: https://github.com/OpenTLV/opentlv-probe/tree/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb
[wire]: https://github.com/OpenTLV/opentlv-probe/blob/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb/docs/adapter-protocol.md
[protocol]: https://github.com/OpenTLV/opentlv-probe/tree/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb/src/opentlv_probe/protocol
[report]: https://github.com/OpenTLV/opentlv-probe/blob/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb/src/opentlv_probe/report/schemas/report-1.schema.json
[spec]: https://github.com/OpenTLV/opentlv-probe/blob/ee3fd56f1171e0c22b52b162f5ad7b9c5622e2fb/docs/report.md

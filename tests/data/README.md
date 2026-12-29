<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Test data

## Corpus dependency

The suite reads the reviewed OpenTLV Corpus data directly from a local
checkout. It uses `../opentlv-corpus` next to the Probe checkout by default.
Set `OPENTLV_CORPUS` to use another directory. CI checks out the
[reviewed commit] in `build/corpus` before running the suite.

| Corpus path | Contents |
| --- | --- |
| `registry.json`, `schemas/` | Registry and four schemas |
| `fixed/cases/`, `lifecycle.json` | 18 active conformance cases and their empty lifecycle log |
| `examples/cases/`, `examples/lifecycle.json` | Three examples with the published [digest vectors] and the revision and deprecation bindings |

The suite checks the tracked inputs against Git commit
`07e8541618ca216a83d4c7d995eadf5e58291cbb` and checks those paths for
untracked files. A checkout with only documentation changes can serve the
same data. If the inputs differ, create a detached worktree at the pin
as described in the [handoff](../../docs/phase-2.md#select-the-corpus-checkout).

When changing the pin, update the CI checkout and the revision in
`tests/helpers.py` together. Review the [Fixed coverage table], expected
check IDs, scripted observations, published digest vectors and lifecycle
bindings at the new revision. Record the new pins in the handoff and
retain the report and suite results.

## Probe-owned test inputs

`phase-1-responses.json` scripts observations for the subjects in the
[Fixed coverage table]. Each entry pairs the four wire subject fields
with a response. The scripted stub looks up the received subject and
returns `bad-request` for an unknown one. It receives the response file
as its only data argument and requires no access to the Corpus.

`known-defect-responses.json` is a copy of `phase-1-responses.json` with
synthetic mismatches for `fixed.flat.000003`, `fixed.flat.000005` and
`fixed.flat.000016`. `known-defects.json` declares exactly those
observations as reviewed, required known defects of the stub's
`stub-implementation`, with the definition digests at the pinned Corpus
revision. The observations are invented for the tests and describe no
real library. See the [handoff](../../docs/phase-2.md#known-defect-policy-with-synthetic-mismatches).
When changing the pin, update the digests in `known-defects.json` if the
definitions of these cases change.

`reference-runs.json` is the generated baseline of the
[reference runs](../../docs/execution-boundary.md#reference-runs), which use
a synthetic snapshot and invented observations. Do not edit it by hand.
When changing the pin, follow the
[update procedure](../../docs/execution-boundary.md#update-the-baseline).

`comparisons/` holds the JSON and Markdown output of `compare` for the saved
reports of versions 1 and 2 as baseline and candidate, and for those of versions
1 to 3 as peers. `VERSION` stands for the version of the Probe that compares.

`comparisons/workflows/` holds the reports of the
[comparison guide](../../docs/comparison-guide.md). They are stub runs on the
synthetic snapshot of the reference runs, with invented implementations,
platforms, and paths. The three `refused-` files are changed copies that cannot
be compared. Do not edit them by hand:
`python tests/comparison_workflows.py --write` makes them again. When a run
changes on purpose, review the diff, and update the guide and the expected
findings in `test_comparison_guide.py`.

`reports/` holds one saved report of each version and the output of
`inspect` for the run and for one check. Versions 1 and 2 are two
[reference runs](../../docs/execution-boundary.md#reference-runs) with
invented paths and versions; version 1 also has invented diagnostics that
imitate a result and contain a control character. Version 3 is a run of the
stub on the two synthetic editions of `test_report_groups.py`, also with
invented paths. Version 4 is a run of the stub on Linux with a CPU time limit,
whose second check crashes the first session and whose third one runs after a
restart. They need no Corpus checkout.
`report-special.json` is another run of version 1 without judged checks, with invented text that contains Markdown, HTML, and control
characters. The `.run.md` and `.check.md` files are the output with
`--format markdown`. When a view changes on purpose, write the expected files
again with `opentlv-probe inspect`, and review the diff.

Tests of invalid documents, lifecycle transitions, empty selections and
additional domains use temporary snapshots with the pinned schemas,
registry, lifecycle logs and examples. Synthetic conformance cases are
added as needed. The expected digests in the digest tests come from the
published vectors.

[Fixed coverage table]: https://github.com/OpenTLV/opentlv-corpus/blob/07e8541618ca216a83d4c7d995eadf5e58291cbb/docs/fixed-coverage.md#initial-cases
[digest vectors]: https://github.com/OpenTLV/opentlv-corpus/blob/07e8541618ca216a83d4c7d995eadf5e58291cbb/docs/test-case-contract.md#digest-vectors
[reviewed commit]: https://github.com/OpenTLV/opentlv-corpus/tree/07e8541618ca216a83d4c7d995eadf5e58291cbb

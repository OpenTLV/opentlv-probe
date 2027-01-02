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
| `registry.json`, `schemas/` | Registry and five schemas |
| `fixed/cases/`, `ber/cases/`, `lifecycle.json` | 1,173 Fixed TLV and 796 BER-TLV cases, all active, and their lifecycle history |
| `examples/cases/`, `examples/lifecycle.json` | Examples covering the request vocabulary, published [digest vectors] and lifecycle bindings |

The suite checks the tracked inputs against Git commit
`563737252b6b2753160b0e2ddfb1acd3bb0eef62`, release v0.3.0, and checks those paths for
untracked files. A checkout with only documentation changes can serve the
same data. If the inputs differ, create a detached worktree at the pin
as described in the [handoff](../../docs/release-scoped-upgrade.md).

When changing the pin, update the CI checkout, the revision and the
release in `tests/helpers.py`, and the README together. Review the [Fixed coverage table], expected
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
`stub-implementation`, with the definition digests and the snapshot digest
at the pinned Corpus revision. The observations are invented for the tests and describe no
real library. See the [handoff](../../docs/phase-2.md#known-defect-policy-with-synthetic-mismatches).
When changing the pin, update the snapshot digest in `known-defects.json`, and the
definition digests if these cases change.

`reference-runs.json` is the generated baseline of the
[reference runs](../../docs/execution-boundary.md#reference-runs), which use
a synthetic snapshot and invented observations. Do not edit it by hand.
When changing the pin, follow the
[update procedure](../../docs/execution-boundary.md#update-the-baseline).

`comparisons/` holds the JSON and Markdown output of `compare` for the saved
version 5 reports as baseline and candidate and as peers. `VERSION` stands for the version of the Probe that compares.

`comparisons/workflows/` holds the reports of the
[comparison guide](../../docs/comparison-guide.md). They are stub runs on the
synthetic snapshot of the reference runs, with invented implementations,
platforms, and paths. The three `refused-` files are changed copies that cannot
be compared. Do not edit them by hand:
`python tests/comparison_workflows.py --write` makes them again. When a run
changes on purpose, review the diff, and update the guide and the expected
findings in `test_comparison_guide.py`.

`energy/` holds the synthetic evidence of the
[energy guide](../../docs/energy-guide.md): Callgrind output, a profile for each,
and a calibration. The messages are those of the pinned Fixed cases, and all
measured values are invented. Do not edit the files by hand:
`python tests/energy_workflows.py --write` makes them again. When changing the
pin, update the messages and digests in that script. `energy-comparison.json` and
`energy-comparison.md` are the outputs of the main example of the guide, where
`VERSION` stands for the version of Probe. When they change on purpose, write
them again with `opentlv-probe energy`, and review the diff.

`performance-comparison.json` and `performance-comparison.md` are the outputs of
`performance` for the invented measurements that `golden` in
`test_performance_compare.py` makes, where `VERSION` stands for the version of
Probe. When they change on purpose, write them again from these measurements, and
review the diff.

`performance/` holds the synthetic evidence of the
[performance guide](../../docs/performance-guide.md): invented raw output, and a
measurement for each. The accepted messages have the workload of `energy/`. Do not
edit the files by hand: `python tests/performance_workflows.py --write` makes them
again. When changing the pin, update the rejected messages, their digests, and the
snapshot digest in that script. `performance-readers.json` and
`performance-readers.md` are the outputs of the main example of the guide, where
`VERSION` stands for the version of Probe. When they change on purpose, write them
again with `opentlv-probe performance`, and review the diff.

`reports/` contains saved reports with their expected plain-text and Markdown
views. Fixtures 1 and 2 cover ordinary and known-defect runs. Fixture 3
has two formats with different request coverage. Fixture 4 exercises report
version 6 with CPU time controls, a crashed check and a restarted session. Fixture 5
exercises version 7: a plan with a known finding, a crashed check, a group with
another handshake, and a group that was not started.
`report-special.json` exercises the rendering of Markdown, HTML and control
characters. The `.run.md` and `.check.md` files are the output with
`--format markdown`. When a view changes on purpose, write the expected files
again with `opentlv-probe inspect`, and review the diff.

Tests of invalid documents, lifecycle transitions, empty selections and
additional domains use temporary snapshots with the pinned schemas,
registry, lifecycle logs and examples. Synthetic conformance cases are
added as needed. The expected digests in the digest tests come from the
published vectors.

[Fixed coverage table]: https://github.com/OpenTLV/opentlv-corpus/blob/v0.3.0/docs/fixed-coverage.md#initial-cases
[digest vectors]: https://github.com/OpenTLV/opentlv-corpus/blob/v0.3.0/docs/test-case-contract.md#digest-vectors
[reviewed commit]: https://github.com/OpenTLV/opentlv-corpus/tree/v0.3.0

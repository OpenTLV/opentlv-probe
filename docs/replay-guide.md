<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Replay a saved report

This guide shows how to verify the inputs of a saved [report](report.md), run
all of its checks or one of them again, and read the result. The
[replay specification](replay.md) defines every rule.

The examples use Probe's scripted stub adapter and invented observations, so
they need no TLV library. The test `tests/test_replay_guide.py` runs every
command below and compares its exit code with the stated one.

## Before you start

Prepare the pinned [Corpus checkout](phase-2.md#select-the-corpus-checkout)
and the [installation](phase-2.md#clean-installation-and-stub-run) of the
handoff, and run the commands from the Probe checkout. If you use another
Corpus directory, change `--corpus`.

For your own report, you need:

- the saved report;
- a Corpus snapshot with the same content as the one of the source run;
- the same known-defect document, if the source run had one;
- the command of an adapter with the same adapter and implementation identity.

Probe does not find, download, or build any of them.

## Create source reports

These runs write one report of each version. The stub gives three wrong
observations, so the runs without declarations exit with 3.

Version 1:

```sh
opentlv-probe run --corpus ../opentlv-corpus --report source-1.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 3.

Version 2, with the three findings declared as known defects:

```sh
opentlv-probe run --corpus ../opentlv-corpus --known-defects tests/data/known-defects.json --report source-2.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 0.

Version 3:

```sh
opentlv-probe run --corpus ../opentlv-corpus --report-version 3 --report source-3.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 3.

## Verify the inputs

`preflight` compares the snapshot, the known-defect document, and the check
definitions with the report. It never starts an adapter:

```sh
opentlv-probe preflight source-1.json --corpus ../opentlv-corpus
```

Exit code 0. The output ends with `refused: false` and `reasons: []`. The
adapter and implementation identities are still `unchecked`, because only a
handshake can verify them.

## Replay the whole report

```sh
opentlv-probe replay source-1.json --corpus ../opentlv-corpus --report full-1.json --record full-1-record.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 0. Standard error ends with two separate results:

```text
CI result: mismatch (exit code 3); reasons: unresolved-mismatch
replay result: reproduced (exit code 0); reasons: none
```

The three mismatches were reproduced and still fail. The exit code of `replay`
only describes the reproduction. To decide conformance, use `run` or read `ci`
of the new report.

A replay writes two files and never changes the source report:

| File | Contents |
| --- | --- |
| `--report` | An ordinary report of the new run, with the version of the source report |
| `--record` | The [replay record](replay.md#replay-record): the hashes of both reports, the state of each input, the comparison of each check, and the result |

A report of version 2 needs its known-defect document again:

```sh
opentlv-probe replay source-2.json --corpus ../opentlv-corpus --known-defects tests/data/known-defects.json --report full-2.json --record full-2-record.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 0. The CI result is `success`, and the three known findings keep the
verdict `fail`.

## Replay one check

Name the check with `--check`:

```sh
opentlv-probe replay source-3.json --corpus ../opentlv-corpus --check fixed.flat.000003/decode --report focused-3.json --record focused-3-record.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 0. The adapter gets only this request, and the new report has its own
CI result for this check alone. Do not use such a report as evidence for the
whole case or collection.

With a known-defect document, the declarations of the other checks are
`out-of-scope`, so they are neither stale nor missing evidence:

```sh
opentlv-probe replay source-2.json --corpus ../opentlv-corpus --known-defects tests/data/known-defects.json --check fixed.flat.000003/decode --report focused-2.json --record focused-2-record.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 0.

## When the result is not reproduced

### The outcome changed

Here the adapter gives the correct observations, as after a fix that did not
change the declared version:

```sh
opentlv-probe replay source-3.json --corpus ../opentlv-corpus --report changed-3.json --record changed-3-record.json -- python -I tests/stub_adapter.py scripted responses=tests/data/phase-1-responses.json
```

Exit code 3. Standard error lists each changed check and what differs, for
example `check: fixed.flat.000003/decode: changed (response, verdict)`. The CI
result is `success`: a change can be an improvement.

### An input is missing or changed

Version 2 records that the source run had a known-defect document. Without it,
Probe refuses the replay before an adapter starts:

```sh
opentlv-probe replay source-2.json --corpus ../opentlv-corpus --report refused-2.json --record refused-2-record.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 1, with the reason `input-missing`. Probe writes the record but no
new report, and `fresh` of the record is `null`.

A document that the source run did not have is a changed input:

```sh
opentlv-probe replay source-1.json --corpus ../opentlv-corpus --known-defects tests/data/known-defects.json --report refused-1.json --record refused-1-record.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 1, with the reason `input-changed`.

Supply the original input and try again. There is no option to override a
refusal: to test with other inputs, use `run`. When the reason is
`evidence-unavailable`, the source report itself lacks the evidence, and no
input can close that gap.

### The adapter command is missing

Probe never falls back to the command in the report:

```sh
opentlv-probe replay source-1.json --corpus ../opentlv-corpus --report none.json --record none-record.json
```

Exit code 2. Nothing is written.

## Results that depend on the session

A focused replay leaves out the requests that preceded the check in the source
run. An adapter must not depend on them, but Probe cannot verify that. The next
stub breaks the rule: it answers the first request of a session and reports
every later one as unsupported.

```sh
opentlv-probe run --corpus ../opentlv-corpus --case fixed.flat.000001 --case fixed.flat.000002 --report session.json -- python -I tests/stub_adapter.py unsupported after=1 responses=tests/data/phase-1-responses.json
```

Exit code 0. The second check is unsupported. On its own, it is the first
request, and its result changes:

```sh
opentlv-probe replay session.json --corpus ../opentlv-corpus --check fixed.flat.000002/decode --report session-focused.json --record session-focused-record.json -- python -I tests/stub_adapter.py unsupported after=1 responses=tests/data/phase-1-responses.json
```

Exit code 3. A full replay sends the same requests in the same order:

```sh
opentlv-probe replay session.json --corpus ../opentlv-corpus --report session-full.json --record session-full-record.json -- python -I tests/stub_adapter.py unsupported after=1 responses=tests/data/phase-1-responses.json
```

Exit code 0. A changed focused replay together with a reproduced full replay
suggests that the check depends on earlier requests. It is not proof: an
intermittent result can look the same. Neither replay restores files, caches,
environment variables, or other state outside of the adapter process. See
[session state](replay.md#session-state).

## Report versions

`preflight` and `replay` accept the report versions 1, 2, and 3, including
reports that Probe v0.1.0 wrote:

| Source report | `--known-defects` | New report |
| --- | --- | --- |
| Version 1 | Must be omitted | Version 1 |
| Version 2 | Required: the same document | Version 2 |
| Version 3 with `known_defects` `null` | Must be omitted | Version 3 |
| Version 3 with a document | Required: the same document | Version 3 |

The specification lists what
[each version does not record](replay.md#gaps-of-the-report-versions).

## Reports from other people

A report can come from anyone, and its commands, paths, and diagnostics can
contain any text. Probe shows them as escaped data and never runs or opens
them. Do not copy a recorded command into a shell without checking it. Choose
the program after `--` yourself: Probe starts it without a shell, but does not
isolate it, so it runs with your permissions.

## Python API

`preflight` and `replay` are commands only. The experimental Python API exports
no function for them, and the submodules that implement them are internal. A
program can call the commands and read the replay record.

Reports that the API builds can be replayed. This example writes a report of
version 3:

```python
from pathlib import Path

from opentlv_probe import AdapterCommand, SelectionPolicy, build_report, execute, load_snapshot, select

corpus = "../opentlv-corpus"
arguments = ("-I", "tests/stub_adapter.py", "scripted", "responses=tests/data/known-defect-responses.json")

snapshot = load_snapshot(corpus)
policy = SelectionPolicy.of(["fixed.flat.000003"])
selection = select(snapshot, policy)
session = execute(AdapterCommand("python", arguments), snapshot, selection.checks)
report = build_report(snapshot, policy, selection, [session], corpus_path=corpus, report_version=3)
Path("source-api.json").write_bytes(report.to_json().encode("utf-8"))
```

Replay it like any other report:

```sh
opentlv-probe replay source-api.json --corpus ../opentlv-corpus --report api.json --record api-record.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 0. The report has no command line of Probe, so the informational item
`source-command` is `unavailable`, which does not affect the result. A report
must have exactly one session with a check. Otherwise the replay is refused with
`source-not-replayable`.

<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Execution plan

An execution plan is a JSON file with the exact checks of a
[selection](selection.md) on one Corpus snapshot, and with the groups that may run
independently of each other. You can review it before anything runs. Probe verifies it
later by selecting again and comparing the result.

Making and verifying a plan needs no adapter and no network connection. `run-plan`
verifies a saved plan again and [runs it](#run-a-plan), one group after the other or
several at the same time, and writes one [report](#report) for all groups. `run` does not
use plans: it takes the selection options and runs all checks in order.

[The whole workflow](#the-whole-workflow) has an example that runs without a TLV library.

## Make and verify a plan

Show the plan for two cases that are independent of each other:

```sh
opentlv-probe plan --corpus path/to/opentlv-corpus --case fixed.flat.000003 --case fixed.flat.000004 --independent cases
```

Standard output has one line for each check, with tabs between the number of its group,
its ID, its definition digest, and its lifecycle state. The last line goes to standard
error and has the digest of the plan:

```text
0  fixed.flat.000003/decode  sha256:620ddbb1b649797d923e85e4693e1bc79ffb61940e18aef845ad5641a6b56604  active
1  fixed.flat.000004/decode  sha256:55a669072d47aabd244086b015f8c056106f040061a41ddbe9b3852fe5b65090  active
plan: sha256:6fd793e51865daa96b6a7d1eef71227d5ba90f2efac2e88d2dfb4930c3b7530d: 2 checks in 2 groups, excluded 0 cases
```

Add `--json plan.json` to save the plan. Then verify it with a snapshot:

```sh
opentlv-probe verify-plan plan.json --corpus path/to/opentlv-corpus
```

A verified plan gives the same output. Otherwise, standard error lists what differs,
and standard output is empty.

| Exit code | `plan` | `verify-plan` |
| --- | --- | --- |
| 0 | The plan was made | The plan is verified |
| 1 | The snapshot has a Corpus defect, the selection is empty, or the output cannot be written | The plan is invalid or does not match the snapshot, or the output cannot be written |
| 2 | Misuse, including an unknown filter value and groups that do not have every selected check exactly once | Misuse, including a plan that cannot be read |

## Groups

By default, all checks are in one group. With more groups, you state that they are
independent: no check depends on a check of another group, for example through state
that the adapter keeps. Probe cannot check this. It never derives groups from inputs,
requests, or metadata.

| Option | Groups |
| --- | --- |
| None | One group with all checks |
| `--independent cases` | One for each case |
| `--independent checks` | One for each check |
| `--group ID [ID ...]`, repeated | One for each option, with the named checks and all selected checks of the named cases |

- Every selected check must be in exactly one group. Probe refuses a check that no
  group has, and never adds a group for the rest.
- Keep checks that depend on each other in one group. Within a group, the order is that
  of a sequential run: ascending check IDs. The order of the options has no effect.
- The groups are in the order of their first check.

## Document

The [schema][plan schema] has the identity
`urn:opentlv:probe:schema:execution-plan:1`. All objects are closed, and all members
are required.

| Member | Contents |
| --- | --- |
| `schema` | The schema identity |
| `corpus.collection` | `conformance` or `example` |
| `corpus.sha256` | The content digest of the snapshot, the same as `corpus.snapshot.sha256` of a [report](report.md) |
| `selection` | The [filters](selection.md#filters) as given. An empty array does not restrict the selection |
| `checks` | `check_id`, `digest` of the definition, and lifecycle `state` of each selected check |
| `excluded` | `case_id` and `reason` of each excluded case: `deprecated` or `invalid` |
| `groups` | The check IDs of each group |
| `digest` | The identity of the plan |

- **Order.** The filters, `checks`, `excluded`, and each group are in strictly ascending
  order, so nothing is repeated.
- **Digest.** `digest` is `sha256:` and the SHA-256 hash of the UTF-8 [RFC 8785] canonical
  form of all other members. It finds accidental changes. It is no signature: anyone can
  calculate it for a changed plan.
- **Bytes.** Equal snapshots, filters, and groups give the same bytes, with an indentation
  of two spaces and LF line endings. A reader accepts other whitespace, which does not
  change `digest`.
- **Not in the plan.** It has no path, time, Git commit, or Probe version, because they
  would make equal plans differ. It also has no expectation, adapter command, or
  workload. A [measured workload](workload.md) is a separate artifact.

The snapshot digest covers the raw bytes of all files that Probe reads, including both
collections, tags, and lifecycle logs. A snapshot with a Corpus defect gives no plan,
because the digest cannot cover a file that Probe could not read.

## Verification

Probe first checks the document alone, and reports the first broken rule:

| Code | Meaning |
| --- | --- |
| `json.*` | The text is no [strict JSON](report-reader.md) |
| `plan.size` | The document has more than 16 MiB |
| `plan.unsupported` | The schema identity is missing or not supported |
| `plan.invalid` | The document is invalid against its schema |
| `plan.duplicate` | A filter value, check, or excluded case is repeated |
| `plan.order` | An array is not in ascending order |
| `plan.grouping` | A check is in no group or in more than one, or a group has a check that is not in the plan |
| `plan.digest` | `digest` does not match the other members |

Then Probe loads the recorded collection of the supplied snapshot, selects again with
the recorded filters, and compares. After `plan.collection` or `plan.snapshot-defect` it
stops. Otherwise it reports every difference, and `verify-plan` shows the first 20:

| Code | Meaning |
| --- | --- |
| `plan.collection` | The loaded collection is another one. Only the Python API can cause this |
| `plan.snapshot-defect` | The snapshot has a Corpus defect |
| `plan.snapshot` | The content of the snapshot differs |
| `plan.filter` | The snapshot does not know a recorded case or filter value |
| `plan.check-missing` | A planned check is no longer selected, for example because its case was deprecated or lost a tag |
| `plan.check-added` | A selected check is not in the plan |
| `plan.definition` | The definition digest of a check differs |
| `plan.lifecycle` | The lifecycle state of a check differs |
| `plan.exclusion` | A case is excluded in only one of the two, or for another reason |

Any change of the snapshot refuses the plan with `plan.snapshot`, also when the selection
stays the same. Make a new plan then, and review it again.

## Run a plan

```sh
opentlv-probe run-plan plan.json --corpus path/to/opentlv-corpus --report report.json --workers 2 -- path/to/adapter --option
```

| Option | Effect |
| --- | --- |
| `--corpus DIR` | The directory of the Corpus snapshot. Required. The plan records the collection |
| `--report FILE` | The file to write the [report](#report) to, or `-` for standard output. Required |
| `--workers N` | Run at most N groups at the same time. The default is 1 |
| `--known-defects FILE` | The [known-defect document](known-defects.md) to apply |
| `--handshake-timeout`, `--response-timeout`, `--exit-timeout` | As for [`run`](report.md#writing-a-report) |
| `--isolation`, `--restart-budget`, `--cpu-time-limit`, `--memory-limit`, `--best-effort-limits` | As for [`run`](adapter-isolation.md#options), for each group |

There are no selection options, because the plan has the selection. Everything after `--`
is the adapter command, which Probe starts directly, without a shell.

| Exit code | Meaning |
| --- | --- |
| 0 | Successful, judged execution |
| 1 | Failed execution or insufficient evidence, including a cancelled one and zero judged checks. Also a plan that is invalid or does not match the snapshot: then no adapter starts, and there is no report |
| 2 | Misuse, including a plan that cannot be read. There is no report |
| 3 | Unresolved conformance mismatch |

Probe verifies the plan with the supplied snapshot as above, and then runs the groups:

- **Sessions.** Each group has its own adapter sessions, and no session has checks of two
  groups. Within a group, the checks run in order, one at a time.
- **Workers.** At most `workers` groups run at the same time, each with at most one
  adapter. The default is 1: one group after the other, in the order of the plan. Probe
  never chooses a higher number itself.
- **Handshake.** The first group starts alone. When its handshake is valid and its
  declaration can be applied, this is the reference for the whole plan, and the other
  groups start. Every later session must declare an
  [equal handshake](adapter-isolation.md#equal-handshakes), or Probe sends it nothing.
- **Controls.** Timeouts, stream bounds, [resource limits](adapter-isolation.md#resource-limits),
  isolation, and the restart budget apply to each group as they apply to a test execution
  without a plan. There is no limit for all groups together, so N workers can use N times
  the memory limit.
- **No retries.** Probe sends each check at most once, also after a failure.

More workers share the machine, so a check can need more time and reach a timeout that
it does not reach alone. Do not measure time or energy this way.

### When a group fails

Groups are independent, so a failure that concerns only its own group leaves the others
alone. The result then does not depend on the number of workers. Any other failure
starts no other group. Groups that already run with a verified handshake may finish.

| The group | Other groups |
| --- | --- |
| A check crashes, times out, reaches a limit, or breaks the protocol, or the adapter does not exit properly | Start as planned |
| The adapter does not start, or has no valid or another handshake | No other group starts |
| A required limit is unavailable, Probe itself fails, or the cleanup is not confirmed | No other group starts |
| The caller cancels | No other group starts, and the running adapters are ended |

To cancel `run-plan`, press Ctrl+C once. Probe keeps the responses that it has received,
sends no other request, ends the process tree of each adapter, and writes the report. A
second Ctrl+C also ends the adapters, but gives no report. On Windows, the adapters get
Ctrl+C too, so an outstanding check can also be `crashed`.

### Accounting

The result has every planned check exactly once, in the order of the plan, whatever the
order in which the groups ended:

| Check | Status |
| --- | --- |
| Answered | The one of its response |
| Not supported or not applicable, by the handshake | `unsupported`, `not-applicable` |
| Outstanding when its session failed | `protocol-error`, `crashed`, `timeout`, `resource-limit`, or `harness-error` |
| Outstanding when the caller cancelled | `harness-error`, with the detail `the execution was cancelled` |
| Possibly sent when a worker failed because of a defect in Probe | `harness-error` |
| Not sent | `not-run`, with the reason in its detail |

The stop reason of the plan is `finished` when every group was started, `group-failed`, or
`cancelled`. `finished` does not mean success: a session can still have failed.

## Report

`run-plan` writes [report version 7](report.md#execution-of-a-plan). It evaluates all
groups together, by the same rules as for a run without a plan:

- **One result.** The counts, the results of each format and request, the outcomes of the
  known-defect declarations, and the CI result cover all planned checks. A group without a
  judged check is no failure. A plan without one is.
- **Precedence.** A failed session, an execution error, a cancellation, or a group that was
  not started gives exit code 1, also when there are mismatches.
- **Independent of the workers.** For an adapter that answers the same requests in the same
  way, the reports with one and with several workers differ only in `workers`, the recorded
  command lines and paths, and what the adapter writes to standard error. This needs groups
  that really are independent, and no failure that concerns the other groups, no
  cancellation, and no timeout or limit that only the load causes.
- **Provenance.** The report contains the plan, the hash of its file, the group of each
  check, and the sessions and limits of each group.

`validate` and `inspect` read the report. A tool that knows only versions 5 and 6 must
refuse it. `run` keeps writing these versions.

### Run a recorded plan again

`preflight`, `replay`, and `compare` do not support version 7. The report has what you need
to run the same plan again: take the plan out of it, as the [Python API](#python-api)
shows, and use it with `run-plan`. This gives the bytes that `plan` wrote, and
`plan.sha256` of the report confirms it.

- Probe then verifies the snapshot, the definitions, the lifecycle, and the selection. It
  does not compare the new results with the old ones, and does not check that the adapter
  has the recorded identity. Compare `adapter`, `implementation`, and `checks` of both
  reports yourself.
- The report records the timeouts, limits, isolation, and number of workers, but the plan
  does not. Give the same options again.
- The recorded command and paths are data. Check them before you use them.
- For a run that `replay` and `compare` support, use `run` with the same selection.

## The whole workflow

These commands use a [stub](../tests/stub_adapter.py) with scripted answers, of which three
are wrong on purpose. They need no TLV library. Run them from the Probe checkout, with
Corpus v0.3.0 beside it. `tests/test_plan_report.py` runs all of them.

Save a plan for three cases that are independent of each other. Nothing is executed:

```sh
opentlv-probe plan --corpus ../opentlv-corpus --case fixed.flat.000003 --case fixed.flat.000005 --case fixed.flat.000016 --independent cases --json plan.json
```

Exit code 0:

```text
plan: sha256:4d9cad1f2ca051aa19c2b64eb1eae4f1119c0bab17c8571995bc54570c2eb2f8: 3 checks in 3 groups, excluded 0 cases
```

Review the file, and verify it with the snapshot that you will use:

```sh
opentlv-probe verify-plan plan.json --corpus ../opentlv-corpus
```

Exit code 0:

```text
0  fixed.flat.000003/decode  sha256:620ddbb1b649797d923e85e4693e1bc79ffb61940e18aef845ad5641a6b56604  active
1  fixed.flat.000005/decode  sha256:0a60b107e43b542f874565a22def9bdb499f31e0d562272ed3fde204f8c39d75  active
2  fixed.flat.000016/decode  sha256:58db053d873d95d40e3750aba7ebac4614b3da6932e2ed2e42caf0c2333e373d  active
plan: sha256:4d9cad1f2ca051aa19c2b64eb1eae4f1119c0bab17c8571995bc54570c2eb2f8: 3 checks in 3 groups, excluded 0 cases
```

Run one group after the other:

```sh
opentlv-probe run-plan plan.json --corpus ../opentlv-corpus --report serial.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 3, because of the wrong answers:

```text
plan: sha256:4d9cad1f2ca051aa19c2b64eb1eae4f1119c0bab17c8571995bc54570c2eb2f8: started 3 of 3 groups in 3 sessions, at most 1 worker, isolation none
stop: finished
summary: 3 selected, 3 attempted, 3 judged, 0 passed, 3 failed, 0 unsupported, 0 not applicable, 0 errors, 0 not run
result: mismatch (exit code 3); reasons: unresolved-mismatch
```

Run the same plan with up to three adapters at the same time:

```sh
opentlv-probe run-plan plan.json --corpus ../opentlv-corpus --report parallel.json --workers 3 -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 3. Only the number of workers differs:

```text
plan: sha256:4d9cad1f2ca051aa19c2b64eb1eae4f1119c0bab17c8571995bc54570c2eb2f8: started 3 of 3 groups in 3 sessions, at most 3 workers, isolation none
stop: finished
summary: 3 selected, 3 attempted, 3 judged, 0 passed, 3 failed, 0 unsupported, 0 not applicable, 0 errors, 0 not run
result: mismatch (exit code 3); reasons: unresolved-mismatch
```

Apply reviewed declarations of the three findings:

```sh
opentlv-probe run-plan plan.json --corpus ../opentlv-corpus --report known.json --workers 3 --known-defects tests/data/known-defects.json -- python -I tests/stub_adapter.py scripted responses=tests/data/known-defect-responses.json
```

Exit code 0. The last lines of the output are:

```text
summary: 3 selected, 3 attempted, 3 judged, 0 passed, 3 failed, 0 unsupported, 0 not applicable, 0 errors, 0 not run, 3 known, 0 unresolved
declarations: 3 matched, 0 stale, 0 missing evidence, 0 out of scope
result: success (exit code 0); reasons: none
```

Check a saved report, without a Corpus or an adapter:

```sh
opentlv-probe validate parallel.json
```

Exit code 0:

```text
valid: report version 7, recorded CI result mismatch (exit code 3)
```

## Handoff to TestLab

[OpenTLV TestLab] builds libraries and adapters, and collects measurements. Probe does
neither. A plan lets both use the same verified selection:

| Step | Owner |
| --- | --- |
| Pin the Corpus snapshot, and make and review the plan | The user, with `plan` and `verify-plan` |
| Decide that groups are independent for an adapter, and the number of workers | TestLab, which knows the adapter |
| Run the plan and decide the CI result | Probe, with `run-plan` |
| Keep the plan and the report as the evidence of a run | TestLab |
| Take the order, repetitions, and boundaries of a measurement | TestLab, in a [workload](workload.md) |

- Save `plan.json` with the revision of the Corpus, and run `verify-plan` before a long
  build. A changed snapshot needs a new plan.
- To prepare a workload, take the check IDs and digests from the verified plan. A plan has
  no inputs or repetitions, so it is no workload, and its digest does not replace the
  workload digest.
- Do not measure during a run with several workers. The sessions share the machine.

Nothing here was tested with a real TestLab run yet.

## Python API

```python
from pathlib import Path

from opentlv_probe import SelectionPolicy, build_plan, load_snapshot, plan_text, read_plan, verify_plan

snapshot = load_snapshot("path/to/opentlv-corpus")
policy = SelectionPolicy.of(["fixed.flat.000003", "fixed.flat.000004"])
plan = build_plan(snapshot, policy, groups=[["fixed.flat.000003"], ["fixed.flat.000004"]])
Path("plan.json").write_bytes(plan_text(plan).encode())

verification = verify_plan(read_plan(Path("plan.json").read_bytes()), snapshot)
```

`build_plan` raises `ValueError` where `plan` fails. `verification.diagnostics` is empty
exactly when the plan is verified, and only then does `verification.groups` have the
checks.

Run the saved plan with at most two adapters at the same time:

```python
from opentlv_probe import AdapterCommand, execute_plan

result = execute_plan(AdapterCommand("path/to/adapter"), snapshot, Path("plan.json").read_bytes(), workers=2)
for execution in result.executions:
    print(execution.check.check_id, execution.status)
```

- `execute_plan` verifies the plan itself, and raises `PlanRefused` with the diagnostics
  before any adapter starts.
- `result.stop` and `result.detail` have the stop reason of the plan. `result.complete` is
  true only when every group was started, every applicable check was sent, and every session
  completed and was cleaned up. Each of `result.groups` has the evidence of its sessions in
  `result`, or `None` if it was not started.
- To cancel, set the `threading.Event` given as `cancel` from another thread. An exception
  in the calling thread, such as `KeyboardInterrupt`, ends the adapters before it leaves
  `execute_plan`, and gives no result.

Evaluate the result with the same loaded snapshot, and write the report:

```python
from opentlv_probe import build_plan_report

report = build_plan_report(snapshot, result, plan_path="plan.json")
Path("report.json").write_bytes(report.to_json().encode())
print(report.exit_code, [reason.value for reason in report.reasons])
```

Take the plan out of a saved report to run it again:

```python
import json

saved = json.loads(Path("report.json").read_bytes())
Path("plan-again.json").write_bytes(plan_text(saved["plan"]["document"]).encode())
```

[plan schema]: ../src/opentlv_probe/execution_plan/schemas/execution-plan-1.schema.json
[OpenTLV TestLab]: https://github.com/OpenTLV/opentlv-testlab
[RFC 8785]: https://www.rfc-editor.org/rfc/rfc8785

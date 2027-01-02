<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Execution plan

An execution plan is a JSON file with the exact checks of a
[selection](selection.md) on one Corpus snapshot, and with the groups that may run
independently of each other. You can review it before anything runs. Probe verifies it
later by selecting again and comparing the result.

Making and verifying a plan needs no adapter and no network connection. No command runs
a plan yet: `run` still takes the selection options and runs all checks in order. The
experimental Python API can [run a plan](#run-a-plan). A command and a report for it are
the next step ([#109]).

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

`execute_plan` of the [Python API](#python-api) takes the bytes of a plan, verifies them
with the supplied snapshot as above, and raises `PlanRefused` with the diagnostics before
any adapter starts. It then runs the groups:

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

To cancel, set the `threading.Event` given as `cancel` from another thread. Probe keeps the
responses that it has received, sends no other request, and ends the process tree of each
adapter. An exception in the calling thread, such as `KeyboardInterrupt`, ends the adapters
in the same way before it leaves `execute_plan`, and gives no result.

### Accounting

`PlanExecution.executions` has every planned check exactly once, in the order of the plan,
whatever the order in which the groups ended:

| Check | Status |
| --- | --- |
| Answered | The one of its response |
| Not supported or not applicable, by the handshake | `unsupported`, `not-applicable` |
| Outstanding when its session failed | `protocol-error`, `crashed`, `timeout`, `resource-limit`, or `harness-error` |
| Outstanding when the caller cancelled | `harness-error`, with the detail `the execution was cancelled` |
| Possibly sent when a worker failed because of a defect in Probe | `harness-error` |
| Not sent | `not-run`, with the reason in its detail |

`PlanExecution.stop` is `finished` when every group was started, `group-failed`, or
`cancelled`, and `detail` has the reason. `finished` does not mean success: a session can
still have failed. `complete` is true only when every group was started, every applicable
check was sent, and every session completed and was cleaned up. Each of `groups` has the
evidence of its sessions in `result`, or `None` if it was not started.

`execute_plan` judges no observation, and Probe writes no report for a plan yet.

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

`execute_plan` verifies the plan itself. Use the same loaded snapshot to evaluate the
result.

[#109]: https://github.com/OpenTLV/opentlv-probe/issues/109
[plan schema]: ../src/opentlv_probe/execution_plan/schemas/execution-plan-1.schema.json
[RFC 8785]: https://www.rfc-editor.org/rfc/rfc8785

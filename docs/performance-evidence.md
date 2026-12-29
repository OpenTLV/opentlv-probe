<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Performance evidence

This document specifies the evidence for the time and memory that an
implementation needs for a [workload](workload.md), and when two measurements
can be compared ([#110], part of [#51]).

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Status](#status)
- [Principles](#principles)
- [Performance measurement](#performance-measurement)
- [Timing](#timing)
- [Allocation](#allocation)
- [Process memory](#process-memory)
- [Counters](#counters)
- [Units and derived values](#units-and-derived-values)
- [Valid measurements](#valid-measurements)
- [Reading measurements](#reading-measurements)
- [Compatibility](#compatibility)
- [Comparing measurements](#comparing-measurements)
- [Limits of the evidence](#limits-of-the-evidence)
- [Responsibilities](#responsibilities)
- [Serialization and versions](#serialization-and-versions)
- [Examples](#examples)

## Status

The schema and the examples are published with the package. The module
`opentlv_probe.performance` [reads measurements](#reading-measurements) ([#111]),
and the command `opentlv-probe performance`
[compares them](#comparing-measurements) with a baseline ([#112]). The
[performance guide](performance-guide.md) shows the whole workflow on synthetic
evidence and how to collect native measurements ([#113]).

| File | Content |
| --- | --- |
| [`performance-measurement-1.schema.json`][schema] | `urn:opentlv:probe:schema:performance-measurement:1` |
| [`performance-comparison-1.schema.json`][comparison schema] | `urn:opentlv:probe:schema:performance-comparison:1` |
| [`examples/performance-measurement-1/`][examples] | [Examples](#examples) of valid and refused measurements, and of their compatibility |

## Principles

- **Optional and separate.** A measurement is a companion of a run. Conformance
  reports, verdicts, exit codes, and CI results do not depend on it.
- **One workload identity.** A measurement has the same workload document as the
  [energy evidence](energy-evidence.md). It needs no energy model.
- **One method for each document.** Time comes from a run without
  instrumentation. Allocations and process memory have documents of their own.
- **Raw samples.** A document has every sample as it was measured, and no
  average, rate, or value per operation.
- **No invented zero.** A value that is missing has a reason in its place.

## Performance measurement

A measurement has the samples of one build for one workload. All samples were
taken with one method in one environment.

| Member | Content |
| --- | --- |
| `schema` | `urn:opentlv:probe:schema:performance-measurement:1` |
| `evidence` | `native`, or `synthetic` for invented values in tests and examples |
| `workload` | The whole [workload document](workload.md#document) |
| `source` | The [source](#source) |
| `implementation` | `name`, `version`, and optional `revision`, as in the adapter handshake |
| `build` | The SHA-256 of the file with the measured code, the `compiler`, and the `options` that affect the code |
| `platform` | `architecture` and `system`, in lowercase as `uname -m` and `uname -s` print them |
| `environment` | The [environment](#environment) |
| `kind` | `timing`, `allocation`, or `process-memory` |
| `method` | The method of that kind |
| `samples` | 1 to 10,000 samples of that kind, in the order of measurement |

`synthetic` evidence must be marked as synthetic wherever it is shown.

### Source

| Member | Content |
| --- | --- |
| `run` | The collector's reference to its run |
| `collector` | The program that wrote the document |
| `raw_sha256` | The SHA-256 of the raw output with the samples |
| `report` | The `schema` and `sha256` of the conformance report of the same implementation, or `null` |
| `selection` | The Corpus selection, or `null` when no input is from the Corpus |

`selection` has the `snapshot_sha256` of the Corpus, which is
`corpus.snapshot.sha256` of a [report](report.md), and `excluded`: every selected
check that is not in the input mix, with its definition digest and a reason.
Exclusions are not part of the workload identity, but a view must show them.

### Environment

| Member | Content |
| --- | --- |
| `cpu` | The exact processor model |
| `system_version` | The version of the operating system or its kernel |
| `configuration` | The settings that affect the samples, such as the frequency policy, turbo, and the cores in use |
| `runtime` | What the measured code uses at run time and the build does not have, each with its name and version: the language runtime, the C library, or the allocator. Possibly empty |

### Samples

A sample is one execution of the [measured region](workload.md#measured-region),
directly after the warm-up of the workload. It starts immediately before the
region and ends immediately after it. A region that is too short to measure needs
a workload with more repetitions, not a sample of several executions.

Each sample has an `id` that is unique in the document. The SHA-256 of the
document and the `id` together identify a sample.

`method.process` is `fresh` when each sample has a process of its own, and
`shared` when samples share one. In a shared process, a sample can depend on
those before it.

A collector must not leave out a sample because of its value. When it stops or
fails, it must not present the samples that it has as a complete run.

## Timing

| Member of `method` | Content |
| --- | --- |
| `tool` | The name and version of the tool that took the samples |
| `clock.name` | The clock of the operating system, such as `CLOCK_MONOTONIC`, and not the name that a language gives it |
| `clock.resolution_ns` | The smallest difference that the clock shows, in ns, rounded up |
| `process` | `fresh` or `shared` |

A sample has `elapsed_ns`: the elapsed time of the whole region on a monotonic
clock. It is neither CPU time nor a time per operation. It is at least 1, because
a clock that shows no difference has measured nothing.

The run must not have a profiler, a sanitizer, counted allocations, or an
emulator. A time from such a run is never evidence, so the other kinds have no
member for it.

## Allocation

| Member of `method` | Content |
| --- | --- |
| `tool` | The name and version of the tool that took the samples |
| `technique` | `interposition` for replaced allocation functions, `runtime-counter` for counters of the language runtime, or `emulation` for a tool that runs the program on a simulated processor |
| `threads` | `measuring` for the thread that executes the region, or `all` for every thread of the process |
| `byte_basis` | `requested` for the sizes that the code asked for, or `reserved` for the sizes that the allocator set aside |
| `process` | `fresh` or `shared` |

A sample has three [counters](#counters) of the heap during the region:

| Counter | Meaning |
| --- | --- |
| `allocations` | The number of allocations |
| `allocated_bytes` | The cumulative bytes of these allocations. A release does not reduce it |
| `peak_live_bytes` | The most bytes of these allocations that were not yet released at one time |

- A successful reallocation is one allocation of the whole new size and a
  release of the old block. The two blocks are never live together.
- An allocation of 0 bytes counts as an allocation.
- Blocks from before the region, such as the input or a reader that was created
  outside it, are in no counter, also when the region releases them.
- With a garbage collector, a block is live until it is collected.
- Allocations of the collector and the tool must not be counted.

A tool that counts in another way does not support the counter that is affected.

## Process memory

| Member of `method` | Content |
| --- | --- |
| `tool` | The name and version of the tool that took the samples |
| `quantity` | `peak-resident-set`, `peak-working-set` (Windows), or `peak-cgroup-memory` (Linux) |
| `interface` | Where the value was read, such as `getrusage ru_maxrss` |
| `processes` | `single` for the process with the region, or `tree` with its descendants |
| `window` | `process-lifetime`, or `measured-region` when the peak was reset directly before the region |
| `process` | `fresh` or `shared` |

A sample has one [counter](#counters), `peak_process_bytes`: the peak over the
window, converted to bytes. It covers everything that the process has in memory,
such as code, the runtime, stacks, and the input, also with the window
`measured-region`. It is thus never a measure of what the library allocated.

With `process-lifetime`, each sample needs a fresh process. The peak of a shared
process would also cover the samples before it.

## Counters

| `status` | Meaning |
| --- | --- |
| `counted` | `value` has the number, possibly 0 |
| `unsupported` | The method never gives this metric. All samples of the document say so |
| `not-recorded` | The method gives the metric, but this sample does not have it |

Neither `unsupported` nor `not-recorded` is ever read as 0, and no counter is
derived from another. `peak_process_bytes` is at least 1 when it is counted. A
kind that was not measured has no document.

## Units and derived values

All recorded values are integers up to 2^53 − 1, in ns, in bytes, or as a count.
A view derives other values as exact fractions and rounds only for display:

| Value | Unit | Calculation |
| --- | --- | --- |
| Time per operation | ns/op | `elapsed_ns` / `operations` |
| Throughput | MB/s, with 1 MB = 1,000,000 bytes | `bytes` × 1,000 / `elapsed_ns` |
| Allocations per operation | allocations/op | `allocations` / `operations` |
| Allocated bytes per operation | bytes/op | `allocated_bytes` / `operations` |
| Peak live bytes, peak process memory | bytes | None. A peak is never divided by the operations |

`operations` and `bytes` are those of the workload. For example, 1,000 operations
on 64,000 bytes in 2 ms are 2,000 ns/op and 32 MB/s. A workload with 0 bytes has
no throughput, which is unavailable and not 0.

## Valid measurements

A reader checks these rules in this order, with
[diagnostics](workload.md#valid-workloads) as for a workload:

| Code | Rule |
| --- | --- |
| `json.*` | The document is strict JSON |
| `measurement.unsupported` | `schema` is an identity that the reader knows |
| `measurement.invalid` | The document is valid against the schema |
| `workload.count`, `workload.digest` | The workload is valid |
| `measurement.selection` | `selection` is `null` exactly when no input has a check. An excluded check is not in the mix and is listed once |
| `measurement.method` | The window `process-lifetime` has fresh processes |
| `measurement.sample` | No two samples have the same `id` |
| `measurement.counter` | A counter is `unsupported` in all samples or in none |
| `measurement.count` | Without allocations, the bytes and the peak are 0. `peak_live_bytes` never exceeds `allocated_bytes`. A rule applies when the counters that it names are counted |

A valid document can lack evidence for a metric. That is no error, and the other
metrics remain usable.

## Reading measurements

The module `opentlv_probe.performance` works offline on saved files. It needs no
adapter or measuring tool. It is not part of the exported Python API and may
change in any release.

<!-- example -->

```python
from pathlib import Path

from opentlv_probe.performance import UNITS, normalize, read_measurement

measurement = read_measurement(Path("measurement.json").read_bytes())
if measurement.diagnostic is not None:
    raise SystemExit(str(measurement.diagnostic))

for sample in normalize(measurement).samples:
    for quantity, item in sample.values.items():
        text = item.missing or f"{item.value} {UNITS[quantity]}"
        print(measurement.sha256[:8], sample.id, quantity, text)
```

`read_measurement` checks the [rules](#valid-measurements) and never repairs a
document. The first broken rule gives the diagnostic, in which `(document)`
stands for the pointer to the whole document. Of several values that the schema
refuses, the deepest is named, and then the first by its path.

Probe reads at most 16 MiB and refuses a larger document with
`measurement.size`. This is a limit of the reader, not of the contract.

`normalize` returns every sample in its order with the
[derived values](#units-and-derived-values) of its kind as exact fractions. Each
value has the recorded number and the pointer to it, and the result has the
unchanged document with the SHA-256 of its bytes. The scope of a peak is in
`method`. A value that is not available has a reason in its place:

| Reason | Meaning |
| --- | --- |
| `unsupported`, `not-recorded` | The status of the [counter](#counters) |
| `no-bytes` | The workload has 0 bytes, so there is no throughput |

Nothing is averaged or compared. Probe does not look for the raw output or the
conformance report that `source` names.

## Compatibility

Compatibility is decided for each metric: `elapsed_ns` with the throughput that
follows from it, `allocations`, `allocated_bytes`, `peak_live_bytes`, and
`peak_process_bytes`. A metric of two valid measurements can be compared only
when none of these reasons applies. All that apply are reported, in this order:

| Reason | Metrics | Applies when |
| --- | --- | --- |
| `metric` | All | A document is of a kind without the metric. No other reason is then decided |
| `evidence` | All | One is native and the other synthetic |
| `workload` | All | The workload digests differ |
| `platform` | All | The architectures or systems differ |
| `environment` | `elapsed_ns`, `peak_process_bytes` | `cpu`, `system_version`, or `configuration` differs |
| `tool` | Allocation metrics | The `tool` differs |
| `method` | `elapsed_ns` | `clock.name` differs |
| `method` | Allocation metrics | `technique` or `threads` differs |
| `method` | `peak_process_bytes` | `quantity`, `processes`, or `window` differs |
| `byte-basis` | `allocated_bytes`, `peak_live_bytes` | `byte_basis` differs |
| `sample-process` | All | `process` differs |
| `timer-resolution` | `elapsed_ns` | A sample of either is shorter than 100 times its `resolution_ns` |
| `counter-unavailable` | All but `elapsed_ns` | The metric is not `counted` in every sample of both |

- The implementation, the build, and the `runtime` may differ. They are what is
  compared, so a view must always show them.
- Accepted and rejected messages are never in one workload, so their
  measurements have different digests and are never compared or combined.
- A differing `run`, `collector`, `interface`, or list of exclusions is no
  reason, but a view must show it.
- A refused metric does not affect the others.
- Cumulative bytes, peak live bytes, and process memory are different quantities.
  None replaces another that is missing.

The absence of a reason means that values may be compared, not that a difference
is more than noise. The [policy for noise](#noise) judges the number of samples
and their spread. The threshold of 100 is a choice of version 1, not a result of
measurements.

The function `incompatibilities` of `opentlv_probe.performance` returns these
reasons for a metric, with one entry for each member that differs.

## Comparing measurements

```text
opentlv-probe performance --baseline MEASUREMENT [...] --candidate MEASUREMENT [...] [--json FILE] [--markdown FILE]
```

The command compares the measurements of a candidate with those of a baseline
offline. The user always names both. Each side has at most one measurement of
each kind, all of one implementation and one workload, so that a change of time
can be read next to a change of memory. At least one output is needed, and `-` is
standard output. A summary goes to standard error.

| Exit code | Meaning |
| --- | --- |
| 0 | The outputs were written, whatever the results, also for a regression |
| 1 | A measurement is invalid or unsupported, the measurements of a side do not belong together, or an output cannot be written |
| 2 | Misuse, such as a missing side, no output, a file that cannot be read, or an output that is an input |

The exit code is thus not a gate, and no conformance report, verdict, or CI result
depends on it.

### Summary of samples

Each [quantity](#units-and-derived-values) of each side has the number of its
samples, how many have a value, and why the others have none. Of the values it
has the median, the smallest, the largest, and the central range. The median of an
even number of values is the mean of the middle two.

The **central range** goes from the value with rank *k* to the one with the same
rank from the other end, where *n* is the number of values and
*k* = min(⌊*n*/3⌋ − 1, ⌈*n*/4⌉):

| Values | 1 to 5 | 6 to 8 | 9 to 11 | 12 to 14 | 20 | 100 |
| --- | --- | --- | --- | --- | --- | --- |
| Rank *k* | No range | 1 | 2 | 3 | 5 | 25 |

With few samples it is the range of all of them. With many it is about the middle
half, so a single outlier does not decide the result.

### Noise

Two sides differ only when their central ranges have no common value. Ranges that
share only a bound overlap.

- Both sides need at least 6 samples. Fewer never give a winner, however far
  apart they are.
- The rank is such that the central range has the median of the measured process
  with a probability of at least 95%, **if** the samples are independent and come
  from the same distribution. Below 6 samples, not even the range of all samples
  does so. This is the reason for the minimum.
- Probe cannot check that condition, and samples of a shared process or of a
  computer that becomes warmer do not meet it. A result is therefore a statement
  about these samples. It is **not a claim of statistical significance**, and no
  probability is given for it.
- The decision uses only the order of the exact values. Time and throughput
  follow from the same samples, so they always have the same result.
- A clear difference can still have another cause than the implementation, such as
  the layout of the code or the state of the computer. Alternate the runs of both
  sides, and repeat a comparison before relying on it.

### Results of a quantity

The first row that applies gives the result:

| `result` | Applies when | `reasons` |
| --- | --- | --- |
| `unavailable` | A side has no measurement of the kind | `no-measurement` for each such side |
| `incompatible` | The metric [cannot be compared](#compatibility) for another reason than `counter-unavailable` | Every reason, with pointers into both measurements |
| `unavailable` | A sample of either side has no value | `counter-unavailable` or `no-bytes` |
| `inconclusive` | A side has fewer than 6 samples | `too-few-samples` for each such side |
| `equal` | Every sample of both sides has the same value | None |
| `inconclusive` | The central ranges overlap | `overlap` |
| `improvement`, `regression` | The candidate is on the better or the worse side of the baseline | None |

More is better for the throughput, and less for every other quantity. A result
belongs to one quantity. There is no total, score, or order of implementations,
and a workload with another mix is never rescaled.

The last four results have a `difference`, the candidate less the baseline:

| Member | Content |
| --- | --- |
| `absolute` | The difference of the medians in the unit of the quantity |
| `low`, `high` | The smallest and largest difference between the central ranges, or `null` when a side has none |
| `relative_percent` | `absolute` in percent of the median of the baseline, or `null` when that median is 0 |

A baseline of 0 is a value, so its difference and result are given, but a share of
it does not exist.

### Performance comparison artifact

| Member | Content |
| --- | --- |
| `schema` | `urn:opentlv:probe:schema:performance-comparison:1` |
| `probe` | The `version` of Probe |
| `baseline`, `candidate` | The implementation, the workload with the number of inputs in place of the inputs, and the `measurements`: for each its path, its SHA-256, the number of samples, and every other member |
| `metrics` | All six quantities in the order of `UNITS`, also without values |

An entry of `metrics` has the `quantity`, its `unit`, the member of a sample that is
its `source`, which direction is `better`, a summary of each side or `null` without
a measurement, the `result`, the `reasons`, and the `difference` or `null`. A
summary names its measurement by its index in the side. The raw samples stay in
that file, which its SHA-256 identifies.

- Decisions use exact numbers. The text of a number is rounded as in the
  [energy comparison](energy-evidence.md#energy-comparison-artifact), with the
  smallest value and the low bounds rounded down, and the largest value and the
  high bounds up.
- A missing value is `null` and never 0.
- The same inputs, paths, and version of Probe give the same bytes. There is no
  time stamp.

The Markdown summary is made from the artifact alone. It shows the results and
their reasons before the samples and the sources, and states synthetic evidence at
its top and for every quantity. All text of the inputs is in code spans, as in a
[report summary](report-reader.md#markdown). Programs must read the artifact.

## Limits of the evidence

- **Between platforms.** Measurements of different systems or architectures are
  not comparable in version 1. Clocks, allocators, pointer sizes, and page sizes
  differ, and a resident set is not a working set.
- **Between languages.** Time can be compared when the clock is the same.
  Allocation metrics usually cannot, because each runtime needs its own tool.
  Process memory can, but it has the whole runtime.
- **Time and memory together.** The build with counted allocations can differ
  from the build that was timed. A view may show both for one workload, each with
  its own build.
- **Region.** When `setup` is not in the region, the memory of the reader is in
  no allocation counter. When `release` is not, blocks stay live to the end.
- **Claims of the collector.** A reader cannot check the build, the environment,
  the measured region, or that a timed run had no instrumentation.
- **One thread.** Version 1 of the workload describes single-threaded work. The
  threads of a runtime, such as a garbage collector, still affect time and
  process memory.
- **Validity in general.** A result holds for its workload and environment. It is
  no ranking of libraries or languages.

## Responsibilities

| Who | What |
| --- | --- |
| Probe | This contract, the offline reader, and the comparison |
| [TestLab] | Drivers for each library, the native runs, the tools, the raw output, and the documents |

Probe starts no benchmark and has no code for a library. The
[performance guide](performance-guide.md#collect-measurements-in-testlab) has the
prerequisites and steps for TestLab.

## Serialization and versions

A measurement is strict JSON with the rules of a
[workload](workload.md#document). Every object is closed except the
`configuration` of an input, and every member is required except `revision`.

A published document never changes. A correction is a new document with another
SHA-256. A reader never repairs or completes a document.

Any change of members, values, meanings, or thresholds needs a new version with
its own schema identity.

## Examples

All values are invented. `valid/` has:

| File | What it shows |
| --- | --- |
| `timing.json` | Five samples of the workload that the published [Callgrind profile](energy-evidence.md#examples) `all-events.json` has too |
| `timing-small.json` | 2,000 ns/op and 32 MB/s |
| `timing-reject.json` | Rejected Corpus messages, with a report and an excluded check |
| `allocation.json` | Allocations, cumulative bytes, and a much smaller live peak |
| `allocation-zero.json` | No allocations, counted as 0 |
| `allocation-partial.json` | A runtime that counts only bytes, and a sample without them |
| `process-memory.json` | The peak of the whole process |

`invalid.json` lists refused documents in the form of the
[workload examples](workload.md#examples). Each entry of `compatibility.json` has
two valid measurements, a `patch` for the `second`, and the reasons for each of
the listed `metrics`, where an empty list means that the metric can be compared.

[#51]: https://github.com/OpenTLV/opentlv-probe/issues/51
[#110]: https://github.com/OpenTLV/opentlv-probe/issues/110
[#111]: https://github.com/OpenTLV/opentlv-probe/issues/111
[#112]: https://github.com/OpenTLV/opentlv-probe/issues/112
[#113]: https://github.com/OpenTLV/opentlv-probe/issues/113
[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119
[TestLab]: https://github.com/OpenTLV/opentlv-testlab
[comparison schema]: ../src/opentlv_probe/comparison/schemas/performance-comparison-1.schema.json
[schema]: ../src/opentlv_probe/companion/schemas/performance-measurement-1.schema.json
[examples]: ../src/opentlv_probe/companion/examples/performance-measurement-1/

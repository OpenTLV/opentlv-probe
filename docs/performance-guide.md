<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Compare time and memory

This guide shows how to compare saved time and memory measurements of two
readers with `opentlv-probe performance`, how to read the result, and how
[TestLab](#collect-measurements-in-testlab) collects such measurements. The
[performance evidence](performance-evidence.md) specification defines every rule.

**No real library was measured.** The example decodes real messages of the Fixed
Corpus cases, but everything measured is invented: the implementations Alpha,
Beta, and Gamma, their samples, and the environment. Every measurement is marked
`synthetic`, and the numbers say nothing about a real library or computer.

The test `tests/test_performance_guide.py` runs every example and compares its
exit code and output with this guide.

## Before you start

[Install Probe](development.md#run-the-tests) and run the commands from the
Probe checkout. They need no TestLab, profiler, sensor, adapter, Corpus, or
network. The saved files are in `tests/data/performance/`:

| File | What it shows |
| --- | --- |
| `alpha-1.0.timing.json` | The baseline, with a median of 5,000 ns/op |
| `alpha-1.0.allocation.json` | One allocation of 64 bytes for each operation |
| `alpha-1.0.process-memory.json` | The peak resident set of the process |
| `alpha-1.1.timing.json` | A median that is 1.94 % lower, with noisy samples |
| `beta-2.0.timing.json` | A median of 3,601 ns/op, with one disturbed sample |
| `beta-2.0.allocation.json` | Three allocations of 160 bytes in total for each operation |
| `beta-2.0.process-memory.json` | A peak that is close to that of Alpha |
| `beta-2.0-short.timing.json` | The same mix with half of the repetitions, which is another workload |
| `gamma-3.2.timing.json` | Only five samples |
| `gamma-3.2.allocation.json` | A sample without the counter `peak_live_bytes` |
| `alpha-1.0-reject.timing.json` | Rejected messages, with a median of 900 ns/op |
| `beta-2.0-reject.timing.json` | The same rejected messages, with a median of 1,200 ns/op |

Each measurement has its raw output next to it, such as `alpha-1.0.timing.txt`.

## Check the evidence

A measurement names its raw output by its SHA-256. Check both before you use the
samples:

```python
import hashlib
from pathlib import Path

from opentlv_probe.performance import read_measurement

for path in sorted(Path("tests/data/performance").glob("*.json")):
    measurement = read_measurement(path.read_bytes())
    if measurement.document is None:
        raise SystemExit(f"{path.name}: {measurement.diagnostic}")
    raw = hashlib.sha256(path.with_suffix(".txt").read_bytes()).hexdigest()
    state = "agrees" if raw == measurement.document["source"]["raw_sha256"] else "differs"
    print(f"{path.stem}: {len(measurement.document['samples'])} samples, raw output {state}")
```

It prints:

```text
alpha-1.0-reject.timing: 10 samples, raw output agrees
alpha-1.0.allocation: 6 samples, raw output agrees
alpha-1.0.process-memory: 6 samples, raw output agrees
alpha-1.0.timing: 10 samples, raw output agrees
alpha-1.1.timing: 10 samples, raw output agrees
beta-2.0-reject.timing: 10 samples, raw output agrees
beta-2.0-short.timing: 10 samples, raw output agrees
beta-2.0.allocation: 6 samples, raw output agrees
beta-2.0.process-memory: 6 samples, raw output agrees
beta-2.0.timing: 10 samples, raw output agrees
gamma-3.2.allocation: 6 samples, raw output agrees
gamma-3.2.timing: 5 samples, raw output agrees
```

The hash shows that the file is the one that the collector named. It does not
show that the collector wrote the right samples into the measurement.

## Two readers

Each side has one measurement of each kind:

```sh
opentlv-probe performance --baseline tests/data/performance/alpha-1.0.timing.json tests/data/performance/alpha-1.0.allocation.json tests/data/performance/alpha-1.0.process-memory.json --candidate tests/data/performance/beta-2.0.timing.json tests/data/performance/beta-2.0.allocation.json tests/data/performance/beta-2.0.process-memory.json --json readers.json --markdown readers.md
```

Exit code 0. Standard error has a summary:

```text
note: synthetic evidence has invented values
time-per-operation: improvement
throughput: improvement
allocations-per-operation: regression
allocated-bytes-per-operation: regression
peak-live-bytes: regression
peak-process-bytes: inconclusive: overlap
```

| Quantity | Alpha 1.0 | Beta 2.0 | Difference | Result |
| --- | --- | --- | --- | --- |
| Time | 5000 ns/op | 3601 ns/op | -27.98 % | `improvement` |
| Throughput | 2.04 MB/s | 2.83255 MB/s | 38.8503 % | `improvement` |
| Allocations | 1 allocations/op | 3 allocations/op | 200 % | `regression` |
| Allocated bytes | 64 bytes/op | 160 bytes/op | 150 % | `regression` |
| Peak live bytes | 64 bytes | 96 bytes | 50 % | `regression` |
| Peak process memory | 3151872 bytes | 3160064 bytes | 0.259909 % | `inconclusive` |

Beta is faster and allocates more. Probe shows both and gives no total, because
their weight depends on the use. The peaks of the processes overlap, so the
evidence shows no difference there. That does not contradict the counters of the
heap: 32 bytes are far less than one page.

The time of Alpha can be checked by hand. Its median is 2,500 ms for 500,000
operations, or 5,000 ns/op. The 5,100,000 bytes in 2,500 ms are 2.04 MB/s.

One sample of Beta took 2,640 ms. It stays in the evidence as the largest value,
and the central range leaves it out, so it does not hide the difference.

The files [`performance-readers.json`][example artifact] and
[`performance-readers.md`][example summary] in the tests are the outputs of this
command. `VERSION` stands there for the version of Probe.

## A difference that is not shown

The median of Alpha 1.1 is lower than that of Alpha 1.0:

```sh
opentlv-probe performance --baseline tests/data/performance/alpha-1.0.timing.json --candidate tests/data/performance/alpha-1.1.timing.json --json releases.json --markdown releases.md
```

Exit code 0.

```text
note: synthetic evidence has invented values
time-per-operation: inconclusive: overlap
throughput: inconclusive: overlap
allocations-per-operation: unavailable: no-measurement
allocated-bytes-per-operation: unavailable: no-measurement
peak-live-bytes: unavailable: no-measurement
peak-process-bytes: unavailable: no-measurement
```

The central ranges overlap, so the samples do not show that Alpha 1.1 is faster.
They do not show that both are equally fast either. Do not add samples until the
result changes. Collect a new and larger set under quieter conditions, and
decide its size before.

## Incomplete evidence

Gamma has only five timings, one sample without a counter, and no measurement of
the process:

```sh
opentlv-probe performance --baseline tests/data/performance/alpha-1.0.timing.json tests/data/performance/alpha-1.0.allocation.json tests/data/performance/alpha-1.0.process-memory.json --candidate tests/data/performance/gamma-3.2.timing.json tests/data/performance/gamma-3.2.allocation.json --json incomplete.json --markdown incomplete.md
```

Exit code 0.

```text
note: synthetic evidence has invented values
time-per-operation: inconclusive: too-few-samples
throughput: inconclusive: too-few-samples
allocations-per-operation: equal
allocated-bytes-per-operation: regression
peak-live-bytes: unavailable: counter-unavailable
peak-process-bytes: unavailable: no-measurement
```

All five timings of Gamma are far below those of Alpha, but five samples never
give a winner. The missing counter is not a peak of 0, and it does not affect the
other counters.

## Work that cannot be compared

The short run of Beta has half of the repetitions:

```sh
opentlv-probe performance --baseline tests/data/performance/alpha-1.0.timing.json --candidate tests/data/performance/beta-2.0-short.timing.json --json refused.json --markdown refused.md
```

Exit code 0.

```text
note: synthetic evidence has invented values
time-per-operation: incompatible: workload
throughput: incompatible: workload
allocations-per-operation: unavailable: no-measurement
allocated-bytes-per-operation: unavailable: no-measurement
peak-live-bytes: unavailable: no-measurement
peak-process-bytes: unavailable: no-measurement
```

The outputs have both workload digests and no difference. Probe never scales one
run to the other. Another clock, processor, tool, or scope of a peak is refused
in the same way, each with its [reason](performance-evidence.md#compatibility).

The measurements of one side must belong together. This side mixes two
workloads:

```sh
opentlv-probe performance --baseline tests/data/performance/alpha-1.0.timing.json --candidate tests/data/performance/beta-2.0-short.timing.json tests/data/performance/beta-2.0.allocation.json --json mixed.json
```

Exit code 1, and no output is written:

```text
opentlv-probe: error: cannot compare the measurements: the candidate has measurements of different workloads: tests/data/performance/beta-2.0-short.timing.json and tests/data/performance/beta-2.0.allocation.json
```

## Rejected messages

Rejecting a message is other work than decoding one, so it has a workload of its
own:

```sh
opentlv-probe performance --baseline tests/data/performance/alpha-1.0-reject.timing.json --candidate tests/data/performance/beta-2.0-reject.timing.json --json rejected.json --markdown rejected.md
```

Exit code 0.

```text
note: synthetic evidence has invented values
time-per-operation: regression
throughput: regression
allocations-per-operation: unavailable: no-measurement
allocated-bytes-per-operation: unavailable: no-measurement
peak-live-bytes: unavailable: no-measurement
peak-process-bytes: unavailable: no-measurement
```

Beta is faster for the accepted messages and slower for the rejected ones. A
mixed workload would hide this. Rejecting early can also look fast, so a time for
rejected messages says nothing about decoding.

## Read time next to energy evidence

The [energy guide](energy-guide.md) has Callgrind profiles of the same builds for
the same workload. The shared digest connects both kinds of evidence. No
calibration and no estimate is needed:

```python
from pathlib import Path

from opentlv_probe.callgrind import read_profile
from opentlv_probe.performance import read_measurement

for name in ("alpha-1.0", "beta-2.0", "beta-2.0-short"):
    timing = read_measurement(Path(f"tests/data/performance/{name}.timing.json").read_bytes()).document
    profile = read_profile(Path(f"tests/data/energy/{name}.json").read_bytes()).document
    assert timing and profile
    same = all(timing[member] == profile[member] for member in ("implementation", "build"))
    assert same and timing["workload"]["digest"] == profile["workload"]["digest"]
    count = profile["events"]["Ir"]["count"] // profile["workload"]["definition"]["operations"]
    print(f"{name}: {timing['workload']['digest'][:15]}: {count} Ir per operation")
```

It prints:

```text
alpha-1.0: sha256:5c0ffcc6: 20000 Ir per operation
beta-2.0: sha256:5c0ffcc6: 14000 Ir per operation
beta-2.0-short: sha256:f762e865: 14000 Ir per operation
```

The digest says that the work is the same, and nothing more. Instructions do not
explain a time, a time is not an energy, and neither replaces the other. A time
measured under Callgrind is never evidence. A workload without a profile, such
as the rejected messages here, can still be compared.

## Reproduce a comparison

The same files, paths, and version of Probe give the same bytes. To repeat a
comparison of someone else:

1. Get the measurements, and check them against each `sha256` in the artifact.
2. Get the raw output of each measurement, and [check it](#check-the-evidence).
3. Run `performance` with the same paths and order, and compare the artifacts.

This repeats the comparison, not the measurement. Repeating the measurement needs
the same builds and environment, and gives other samples.

## Collect measurements in TestLab

[OpenTLV TestLab] owns everything that needs a library or a measuring tool:

| Probe | TestLab |
| --- | --- |
| The contracts, and offline validation | Drivers for each library, and builds |
| Values per operation, spread, and results | Native runs, tools, and raw output |
| Reasons why evidence is not compared | The measurements, publication, and interpretation |

A pilot should compare two readers with the same configuration, such as the two
entry points of the [fixed candidate comparison]. The steps below are a plan. No
native pilot has been run, and Probe does not depend on one.

### Prerequisites

Do not start to measure before all of these hold:

- Both readers were run with `opentlv-probe run` on the same Corpus pin, and
  gave the expected result for every check of the input mix. The handshake of
  each adapter identifies its library and entry point.
- Both do the same work for each message: the same strictness, the same elements
  visited, and the same values read or copied. If one copies and the other does
  not, `operation.semantics` cannot be true for both, so do not compare them.
- The drivers show that every result is correct, outside the region. They use the
  results in a way that the compiler cannot remove.
- The number of samples, the order of the runs, and the reasons to discard a
  whole run are written down.

### Steps

1. **Fix the inputs.** Take the checks that both readers passed, in one order.
   Put accepted and rejected messages in separate workloads. List every selected
   check that is left out in `source.selection.excluded` with its reason, for
   both readers.
2. **Fix the workload.** Write one [workload document](workload.md), with the
   warm-up, the repetitions, and the [region](workload.md#measured-region), and
   give it to all drivers. The repetitions are fixed. A tool that chooses its own
   number of iterations gives each run another workload.
3. **Fix the build and the platform.** Use the same compiler, options, and
   computer for both readers. Record the SHA-256 of each file with the measured
   code, the processor, the system version, the frequency policy, turbo, the
   cores in use, and the runtime.
4. **Measure the time.** Use a build without a profiler, a sanitizer, or counted
   allocations. For each sample, start a fresh process, do the warm-up, and read
   a monotonic clock directly before and after the region. Choose the repetitions
   so that a region takes at least 100 times the clock resolution, and preferably
   many milliseconds. Take at least 6 samples of each reader, and preferably 20,
   and alternate the readers.
5. **Measure the memory in other runs.** Count allocations with the same tool,
   technique, threads, and byte basis for both readers. Measure the peak of the
   process in a further run, and convert it to bytes. On Linux, `ru_maxrss` is in
   KiB, and it can include the memory of the process that started the driver, so
   start it from a small program.
6. **Keep everything.** Keep the raw output of each run unchanged, with every
   sample. Record a counter that the tool does not give as `unsupported`, and one
   that a sample lacks as `not-recorded`, never as 0. Discard a disturbed run as a
   whole and say so. Never leave out single samples.
7. **Write the measurements.** Write one document for each reader, workload, and
   kind, with the evidence `native`, the SHA-256 of the raw output, and that of
   the conformance report. [Check them](#check-the-evidence).
8. **Compare and publish.** Run `opentlv-probe performance` once for each
   workload. Publish both outputs with the measurements, the raw output, and the
   reports. Repeat the whole collection before relying on a difference.

For energy evidence, give the same workload document to the
[Callgrind run](energy-guide.md#use-in-testlab). Its digest then connects the
results.

### What is not measured

These are never in the measured region: process start, builds, the Probe adapter
with its JSON and pipes, the warm-up, the check of the results, and the output.
The duration of `opentlv-probe run`, of a CI job, or of a run under Callgrind is
thus not a time of a reader.

These are not in the comparison:

- Work with several threads, and time spent waiting for input or output.
- Different systems or architectures.
- Allocations that were counted with different tools, which is the usual case for
  libraries in different languages.
- A ranking of libraries or languages.

The command is optional. The exit code says only whether the output was written,
so it is no gate. Conformance reports, verdicts, and the CI result do not depend
on it.

## Threats to validity

- **One workload.** A result holds for these messages in this order. Short
  messages, as in the Corpus cases, say little about long ones.
- **One environment.** Another processor, frequency policy, or allocator can
  change the order of two readers.
- **Layout of the code.** An unrelated change of a build can move the code and
  change its speed. Repeated runs of the same build do not show this.
- **Dependent samples.** Samples that follow a warming computer or share a process
  are not independent. The [policy for noise](performance-evidence.md#noise)
  cannot detect this.
- **Drivers.** A driver adds its own loop and calls. For very short operations,
  they can be a large part of the time.
- **Claims of the collector.** Probe cannot check that the samples, the
  environment, or the region are as recorded.

[OpenTLV TestLab]: https://github.com/OpenTLV/opentlv-testlab
[example artifact]: ../tests/data/performance-readers.json
[example summary]: ../tests/data/performance-readers.md
[fixed candidate comparison]: https://github.com/OpenTLV/opentlv-testlab/blob/main/docs/fixed-execution.md#fixed-candidate-comparison

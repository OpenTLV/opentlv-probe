<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Energy evidence

This document specifies the evidence for an estimate of the energy that an
implementation needs for a [workload](workload.md): the counts of a Callgrind
profile, and the calibration of a target ([#93], part of [#50]).

An estimate is a prediction. Callgrind counts events in a simulation and
measures no energy, so only native measurements of the same work on the target
can show how good a prediction is.

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Status](#status)
- [Principles](#principles)
- [Callgrind profile](#callgrind-profile)
- [Reading profiles](#reading-profiles)
- [Energy calibration](#energy-calibration)
- [Minimum standard](#minimum-standard)
- [Compatibility](#compatibility)
- [Estimating energy](#estimating-energy)
- [Comparing energy](#comparing-energy)
- [Limits of the evidence](#limits-of-the-evidence)
- [Responsibilities](#responsibilities)
- [Serialization and versions](#serialization-and-versions)
- [Examples](#examples)

## Status

The schemas and examples are published with the package. The module
`opentlv_probe.callgrind` [reads profiles](#reading-profiles) ([#94]), and
`opentlv_probe.energy` reads calibrations and [estimates
energy](#estimating-energy) ([#95]). The optional command `opentlv-probe energy`
[compares](#comparing-energy) saved profiles ([#96]), and the
[energy guide](energy-guide.md) shows its use.

**No target is supported yet.** A calibration of a real target needs native
measurements that meet the [minimum standard](#minimum-standard), and none
exist. The published calibrations are synthetic. Until then, the result for a
real profile is its counts.

| File | Content |
| --- | --- |
| [`callgrind-profile-1.schema.json`][profile schema] | `urn:opentlv:probe:schema:callgrind-profile:1` |
| [`energy-calibration-1.schema.json`][calibration schema] | `urn:opentlv:probe:schema:energy-calibration:1` |
| [`energy-comparison-1.schema.json`][comparison schema] | `urn:opentlv:probe:schema:energy-comparison:1` |
| [`examples/`][examples] | [Examples](#examples) of the profile and the calibration, and of their compatibility |

## Principles

- **Optional and separate.** All these artifacts are companions of a run. Conformance
  reports, verdicts, exit codes, and CI results do not depend on them.
- **Native energy only.** The energy in a calibration comes from an instrument
  that measured native runs. The energy or time of a profiled run, the duration
  of a CI job, and a rated power are never evidence.
- **No number without support.** When a rule for an estimate is not met, the
  result has the counts and the reasons, and no energy. It never shows zero.
- **Recomputable.** Everything that a calibration concludes follows from the
  samples in it, with exact arithmetic.

## Callgrind profile

A profile has the event counts of one build for one execution of the measured
region of one workload.

| Member | Content |
| --- | --- |
| `schema` | `urn:opentlv:probe:schema:callgrind-profile:1` |
| `workload` | The whole [workload document](workload.md#document) |
| `source` | The collector's reference to its `run`, the `collector`, the SHA-256 of the Callgrind output file, and the `schema` and `sha256` of the conformance `report` of the same implementation, or `null` |
| `implementation` | `name`, `version`, and optional `revision`, as in the adapter handshake |
| `build` | The SHA-256 of the file with the measured code, the `compiler`, and the `options` that affect the code |
| `platform` | `architecture` and `system`, in lowercase as `uname -m` and `uname -s` print them |
| `valgrind` | The [version and settings](#settings) |
| `events` | The [counts](#events) |

### Settings

| Member | Callgrind option |
| --- | --- |
| `version` | The version that wrote the output, such as `3.22.0` |
| `cache_simulation` | `null` without `--cache-sim=yes`. Otherwise the size, associativity, and line size of `--I1`, `--D1`, and `--LL`, and `hardware_prefetch` for `--simulate-hwpref` |
| `branch_simulation` | `--branch-sim` |

A collector should give the cache sizes explicitly, because Callgrind otherwise
takes them from the computer that it runs on. Version 1 does not cover the
options that add other events: `--simulate-wb`, `--cacheuse`,
`--collect-systime`, and `--collect-bus`. Output with an event that version 1
does not know must not be made into a profile.

### Events

`events` always has all 13 events:

| Events | Counted with | Meaning |
| --- | --- | --- |
| `Ir` | Always | Executed instructions |
| `Dr`, `Dw` | `cache_simulation` | Data reads and writes |
| `I1mr`, `D1mr`, `D1mw` | `cache_simulation` | Misses of the first-level caches: instruction reads, data reads, and data writes |
| `ILmr`, `DLmr`, `DLmw` | `cache_simulation` | The same for the last-level cache |
| `Bc`, `Bcm` | `branch_simulation` | Conditional branches and their mispredictions |
| `Bi`, `Bim` | `branch_simulation` | Indirect branches and their mispredictions |

Each has one of these states:

| `status` | Meaning |
| --- | --- |
| `counted` | `count` has the number, possibly 0 |
| `disabled` | The settings do not count the event |
| `not-recorded` | The settings count the event, but the output does not have it |

Neither `disabled` nor `not-recorded` is ever read as 0, and no count is
derived from others. `Ir` is always `counted` and at least 1.

The counts come from the Callgrind output in this way:

- The names are those of the `events:` line, and the counts those of the
  `totals:` line, in the same order. The [format][callgrind format] drops zeros
  at the end of a line, so a name without a number is `counted` with 0. A name
  that the `events:` line does not have is not.
- `summary:` must not be used. With cache simulation it can differ from
  `totals:`.
- Collection is limited to the measured region, for example with
  `--collect-atstart=no` and `CALLGRIND_TOGGLE_COLLECT`. The few instructions
  of the switch itself may be included.

The counts are totals of the region. A value per operation is the count divided
by `operations`, as an exact fraction.

### Valid profiles

A reader checks these rules in this order, with
[diagnostics](workload.md#valid-workloads) as for a workload:

| Code | Rule |
| --- | --- |
| `json.*` | The document is strict JSON |
| `profile.unsupported` | `schema` is an identity that the reader knows |
| `profile.invalid` | The document is valid against the schema |
| `workload.count`, `workload.digest` | The workload is valid |
| `profile.event` | An event is `disabled` exactly when the settings do not count it |
| `profile.count` | No count of misses exceeds its accesses: `I1mr` ≤ `Ir`, `D1mr` ≤ `Dr`, `D1mw` ≤ `Dw`, `Bcm` ≤ `Bc`, `Bim` ≤ `Bi`, and each last-level count ≤ its first-level count |

## Reading profiles

The module `opentlv_probe.callgrind` works offline on saved files. It needs no
Valgrind, adapter, or sensor. It is not part of the exported Python API and may
change in any release.

<!-- example -->

```python
from pathlib import Path

from opentlv_probe.callgrind import check_output, compare_counts, read_profile

first = read_profile(Path("first.json").read_bytes())
second = read_profile(Path("second.json").read_bytes())
for profile in (first, second):
    if profile.diagnostic is not None:
        raise SystemExit(str(profile.diagnostic))

with open("first.out", "rb") as output:
    print("output:", check_output(first, output) or "agrees")

comparison = compare_counts(first, [second])
for item in (comparison.reference, *comparison.comparable):
    for event, counter in item.counters.items():
        print(item.profile.sha256[:8], event, counter.status, counter.per_operation, item.unit)
for excluded in comparison.excluded:
    for reason in excluded.reasons:
        print(excluded.normalized.profile.sha256[:8], "excluded:", reason)
```

`read_profile` checks the [rules](#valid-profiles) and never repairs a document.
The first broken rule gives the diagnostic, in which `(document)` stands for the
pointer to the whole document. Of several values that the schema refuses, the
deepest is named, and then the first by its path.

Probe reads at most 16 MiB and refuses a larger document with `profile.size`.
This is a limit of the reader, not of the contract.

### Checking the output

A profile alone cannot show that its counts are those of the Callgrind output.
`check_output` compares it with the file that `source.raw_sha256` names, in this
order:

| Code | Rule |
| --- | --- |
| `output.sha256` | The file has the recorded SHA-256 |
| `output.format` | It is output of Callgrind in format version 1 with one part, one `events:` line without repeated names, and one `totals:` line with no more counts than names. No line is longer than 1 MiB |
| `output.version` | `creator:` has the Valgrind version |
| `output.settings` | The `desc:` lines describe the recorded caches, or none without cache simulation |
| `output.event` | A profile can have every event of the `events:` line |
| `output.count` | An event is `counted` with the same number exactly when the output has it |

The location is a line of the output or a pointer into the profile. The output
does not state everything: `hardware_prefetch`, the workload, the measured
region, the build, and the platform remain claims of the collector. The cost
lines are not added up, and Probe does not look for the conformance report that
`source` names.

### Counts per operation

`normalize` returns every event with its status, the recorded count, and the
exact fraction for one operation, together with the unchanged profile and the
SHA-256 of its bytes. An event that was not counted has neither number.

`compare_counts` divides profiles by the reasons for a [comparison of
counts](#comparison-of-counts), without a calibration. Every profile that cannot
be compared with the reference is returned with all its reasons. An event that
only one of two comparable profiles has is no reason. Its status shows the gap.
Nothing is ranked.

## Energy calibration

A calibration is a model of the energy that one target uses for one domain of
workloads, with all samples that support it.

| Member | Content |
| --- | --- |
| `schema` | `urn:opentlv:probe:schema:energy-calibration:1` |
| `id`, `revision` | The name of the calibration and the number of its revision. Any change needs a new revision |
| `evidence` | `native`, or `synthetic` for invented values in tests and examples |
| `target` | The `name`, exact `cpu`, `platform`, and `configuration` that affects power, such as the frequency policy |
| `measurement` | The [measurement](#measurement) |
| `valgrind` | The version and settings of every profile |
| `domain` | The supported kinds of workloads: `operation`, `outcome`, and `region`, as in a workload |
| `model` | The [model](#model) and its largest error |
| `baseline` | The same model with `Ir` as the only event |
| `samples` | The [samples](#samples) |

An estimate from `synthetic` evidence must be marked as synthetic wherever it is
shown. It says nothing about a real computer.

### Measurement

| Member | Content |
| --- | --- |
| `boundary` | Whose energy is measured: `cpu-cores`, `cpu-package`, `cpu-package-and-memory`, or the whole `device` |
| `method` | `hardware-counter`, `on-board-sensor`, or `external-meter` |
| `instrument` | The exact instrument, or the interface of the counter |
| `resolution_uj` | The smallest difference that it shows, in µJ, rounded up |
| `accuracy` | Its stated relative accuracy, or `null` when none is stated |
| `idle` | `included`, or `subtracted` when the idle energy is measured and removed |

Energies with different boundaries or idle policies are different quantities
and must not be compared. With `subtracted`, the idle energy must be measured on
the same target and configuration, close in time to the reading.

### Samples

A sample joins the counts and the native energy of one build for one workload:

| Member | Content |
| --- | --- |
| `role` | `training` for the coefficients, or `holdout` only for the errors |
| `profile` | The whole profile |
| `source` | The native `run`, its `collector`, and the SHA-256 of the raw measurements |
| `readings` | Every reading, in the order of measurement |

A reading covers `executions` complete executions of the measured region of the
workload, back to back. It has its `duration_ns`, its `energy_uj` with the idle
energy, and the `idle_uj` for the same duration, which is `null` when `idle` is
`included`.

The native runs must use the file that `build` names, outside Valgrind. The
collector must decide the role of a sample before it knows the errors, and must
not leave out a sample or a reading because of its value.

### Units

| Quantity | Unit | Form |
| --- | --- | --- |
| Measured energy | µJ | Integer |
| Duration | ns | Integer |
| Coefficient | nJ for each event | Exact decimal text, such as `"0.15"`, with up to 12 decimal places |
| Error, accuracy | None, relative | Exact decimal text, so `"0.05"` is 5 % |
| Estimate | nJ per operation, J per million operations | 1,000 nJ per operation is 1 J per million operations |

Decimal text has no sign, exponent, or superfluous zeros. All calculations use
exact fractions and round only where this document says so.

### Model

The energy of one operation in nJ is the sum over the required events of the
coefficient times the count per operation. The required events are the members
of `coefficients`, always with `Ir`. There is no constant, because the region
has no fixed part and the energy must be proportional to the work.

These values follow from the samples:

1. **Net energy** of a reading: `energy_uj`, less `idle_uj` when it is
   subtracted.
2. **Measured energy** *m* of a sample, in nJ per operation: 1,000 times the net
   energy of all readings, divided by `operations` times all `executions`.
3. **Coefficients** (`relative-least-squares`): the unique values that minimize
   the sum of ((*p* − *m*) / *m*)² over the training samples, where *p* is the
   prediction for the sample. Each is rounded to 12 decimal places, half to
   even, and is greater than 0. When there is no unique solution, or a value is
   not positive, the set of events is not usable.
4. **Largest error** (`max_error`): the largest |*r* − *p*| / *p* over every
   single reading of the holdout samples, where *r* is the energy per operation
   of the reading and *p* the prediction with the rounded coefficients. It is
   rounded up to 4 decimal places.

The baseline uses steps 3 and 4 with `Ir` alone.

### Uncertainty

An estimate *E* always has the interval from *E* × (1 − `max_error`) to
*E* × (1 + `max_error`). Every holdout reading is in the interval of its own
prediction, so it covers the error of the model and the spread of the readings.
It is no confidence interval: no probability is stated. It is relative to the
instrument, whose `accuracy` is shown with it and not included.

Two estimates of one calibration differ only when their intervals do not
overlap. Otherwise the comparison is inconclusive.

### Valid calibrations

A reader checks these rules in this order:

| Code | Rule |
| --- | --- |
| `json.*` | The document is strict JSON |
| `calibration.unsupported` | `schema` is an identity that the reader knows |
| `calibration.invalid` | The document is valid against the schema, which needs at least one sample of each role |
| `workload.*`, `profile.*` | The profile of each sample is valid |
| `calibration.sample` | Each sample has the platform of the target, the Valgrind version and settings of the calibration, a workload in the domain, and a count for every required event. No two samples have the same workload and build |
| `calibration.split` | No holdout workload has an input of a training workload |
| `calibration.reading` | `idle_uj` agrees with the idle policy, and the net energy is positive |
| `calibration.fit` | The coefficients of the model and the baseline follow from the training samples |
| `calibration.validation` | Both largest errors follow from the holdout samples |

## Minimum standard

A valid calibration is consistent, but it may still have too little evidence.
It must meet all of these conditions before it gives an estimate, and before it
is published as a calibration of a target:

| Reason | Condition |
| --- | --- |
| `training-workloads` | At least 4 different training workloads, and 2 for each required event |
| `holdout-workloads` | At least 3 different holdout workloads |
| `holdout-implementations` | The holdout samples have at least 2 different implementations, or versions of one |
| `domain-coverage` | Each entry of `domain` has a holdout sample |
| `readings` | Each sample has at least 5 readings |
| `resolution` | The net energy of each reading is at least 100 times `resolution_uj` |
| `error` | `max_error` of the model is at most 0.25 |
| `baseline` | A model with more events than `Ir` has a smaller `max_error` than the baseline |

A reader decides these conditions from the document. It never trusts a claim
that a calibration is validated, so the document has no member for one.

A publisher must also provide what a reader cannot check:

- `evidence` is `native`, and the raw measurements and Callgrind output of every
  sample are kept and available under their SHA-256;
- the procedure is documented: the state of the target, other load, temperature,
  the order of the runs, and how idle energy was measured;
- the holdout workloads were chosen for the domain and not for their errors;
- the known limits of the model are stated.

The thresholds are a choice of version 1, not a result of measurements.
Changing one needs a new version.

## Compatibility

### Estimate

A valid profile gets an estimate from a valid calibration only when none of
these reasons applies. All that apply are reported, in this order:

| Reason | Applies when |
| --- | --- |
| `calibration-insufficient` | The calibration does not meet the [minimum standard](#minimum-standard) |
| `platform` | The architecture or system differs from the target |
| `valgrind-version` | The Valgrind versions differ |
| `simulation-settings` | The cache or branch simulation differs |
| `event-unavailable` | A required event is not `counted` |
| `workload-domain` | The `operation`, `outcome`, or `region` of the workload is not in the domain |
| `workload-range` | `Ir` per operation, or the ratio of another required event to `Ir`, is outside the range of the holdout samples. Not decided when an event is unavailable |

The settings must be equal even when the model needs only `Ir`, because cache
simulation can change `Ir` slightly. The user names the target by choosing the
calibration. The estimate is for that target, not for the computer that ran
Callgrind.

### Comparison of counts

The counts of two valid profiles can be compared only when none of these
reasons applies:

| Reason | Applies when |
| --- | --- |
| `workload` | The workload digests differ |
| `platform` | The architectures or systems differ |
| `valgrind-version` | The Valgrind versions differ |
| `simulation-settings` | The cache or branch simulation differs |

The implementation and the build may differ. They are what is compared, so both
are always shown. The rule `workload` is shared with [#51]. The other reasons
are about Callgrind only.

A comparison of energy also needs an estimate for both profiles from the same
calibration, with the same `id`, `revision`, and SHA-256.

## Estimating energy

The module `opentlv_probe.energy` works offline on a saved profile and a saved
calibration, and needs no sensor. Like the reader of profiles, it is not part of
the exported Python API and may change in any release.

<!-- estimate example -->

```python
from pathlib import Path

from opentlv_probe.callgrind import read_profile
from opentlv_probe.energy import estimate, read_calibration

profile = read_profile(Path("profile.json").read_bytes())
calibration = read_calibration(Path("calibration.json").read_bytes())
for document in (profile, calibration):
    if document.diagnostic is not None:
        raise SystemExit(str(document.diagnostic))

result = estimate(profile, calibration)
if result.estimate is None:
    counter = result.normalized.counters["Ir"]
    print("Ir:", counter.per_operation, result.normalized.unit)
    for reason in result.reasons:
        print("no estimate:", reason)
else:
    energy = result.estimate.per_million
    evidence = "synthetic" if result.estimate.synthetic else "native"
    low, value, high = (f"{float(number):.4f}" for number in (energy.low, energy.value, energy.high))
    print(f"{evidence}: {value} ({low} to {high}) {energy.unit}")
```

`read_calibration` checks the [rules](#valid-calibrations) and recomputes the
coefficients and largest errors. A diagnostic for a wrong value names the value
that the samples give. The limit of 16 MiB applies here too, with the code
`calibration.size`.

`insufficiencies` returns every condition of the [minimum
standard](#minimum-standard) that a valid calibration does not meet.

`estimate` returns the [counts per operation](#counts-per-operation), the
unchanged calibration with the SHA-256 of its bytes, and one of these:

- the estimate with its interval, in nJ per operation, in J per million
  operations, and in J for the measured region. It also has the largest errors
  of the model and of the baseline, and whether the evidence is synthetic;
- all [reasons](#estimate) why there is no estimate. There is then no energy at
  all, not even zero.

All numbers are exact fractions. A view that rounds them must also show the
target, the boundary, the idle policy, and the accuracy of the instrument, which
the calibration has. An invalid document gives neither: `estimate` refuses it
with an exception.

## Comparing energy

```text
opentlv-probe energy PROFILE [PROFILE ...] [--calibration FILE] [--json FILE] [--markdown FILE]
```

The command reads one or more profiles and at most one calibration offline. The
first profile is the reference, and each other one is compared with it. Runs are
never ranked. At least one output is needed, and `-` is standard output. A
summary goes to standard error.

| Exit code | Meaning |
| --- | --- |
| 0 | The outputs were written, whatever the result, also without any estimate |
| 1 | A profile or the calibration is invalid or unsupported, or an output cannot be written |
| 2 | Misuse, such as no output, a file that cannot be read, or an output that is an input |

The exit code never says what the comparison found, and no conformance report,
verdict, or CI result depends on it.

### Results of a comparison

The first row that applies gives the result:

| `result` | Applies when | `reasons` |
| --- | --- | --- |
| `refused` | The [counts cannot be compared](#comparison-of-counts) | Every reason, with pointers into both profiles |
| `counts-only` | The reference or the run has no estimate | `no-estimate` for each, with a pointer into the artifact |
| `inconclusive` | The [intervals](#uncertainty) overlap, or share a bound | None |
| `lower`, `higher` | The whole interval of the run is below or above that of the reference | None |

Only the last three have a `difference`: the energy of the run less that of the
reference. Its interval goes from the lowest energy of the run less the highest of
the reference to the highest less the lowest. It includes zero exactly when the
result is `inconclusive`.

### Energy comparison artifact

| Member | Content |
| --- | --- |
| `schema` | `urn:opentlv:probe:schema:energy-comparison:1` |
| `probe` | The `version` of Probe |
| `calibration` | `null`, or the path, the SHA-256, and every member of the calibration except its samples, with the `insufficiencies` |
| `runs` | For each profile its path, SHA-256, source, implementation, build, platform, and settings, the workload with the number of inputs in place of the inputs, every counter, and the estimate or the reasons why it is `null` |
| `comparisons` | For each run after the first its index, the result, the reasons, and the difference |

- Without a calibration, the reason of each run is `no-calibration`. The others
  are those of an [estimate](#estimate).
- An estimate has its `evidence`, the energy in each [unit](#units), and the
  largest errors of the model and the baseline.
- A counter that was not counted has only its status. It has no number.
- Decisions use exact numbers. The text of a number has 6 significant digits, or
  all digits before the decimal point if there are more. A value is rounded half
  to even, and the bounds of an interval outward. A number other than zero is
  never written as zero.
- The artifact has the exact counts and coefficients, so every rounded number can
  be recalculated from it.
- The same inputs, paths, and version of Probe give the same bytes. There is no
  time stamp.

The Markdown summary is made from the artifact alone and shows every value of it.
Synthetic evidence is stated at its top and next to every estimate. All text of
the inputs is in code spans, as in a
[report summary](report-reader.md#markdown). Programs must read the artifact.

## Limits of the evidence

- Callgrind counts user-space instructions. Work of the kernel, waiting, and
  input or output are not in the counts.
- The simulated caches and branch predictor are simple models. The counts are
  not those of the target's processor.
- Code that selects instructions at run time can take another path under
  Valgrind than natively.
- The energy of an instruction depends on its kind. A model that fits the
  measured implementations can be wrong for one with a different mix, such as
  vector code, even within the range.
- `configuration` of an input is not part of the domain. The range is the only
  protection against untypical configurations.
- A reader cannot verify that recorded measurements are true.

## Responsibilities

| Party | Owns |
| --- | --- |
| Collector, such as TestLab | Drivers for each library, running Callgrind, access to energy instruments, native measurements, the choice of samples, and publishing raw evidence |
| Probe | The contracts, offline reading and validation, estimates, and comparisons. Probe runs no profiler and reads no sensor |
| Corpus | Messages, expectations, check IDs, and definition digests |

## Serialization and versions

- Every document, and each one inside it, is strict JSON, as for a
  [workload](workload.md#document). Every object is closed except
  `configuration`.
- A writer should produce the same bytes for the same evidence: UTF-8 with line
  feeds, an indentation of two spaces, the members in the order of the schema,
  coefficients in the order of the [events](#events), and a line feed at the
  end. A reader accepts any order and white space.
- No artifact has a time stamp of its own creation.
- A reference to an artifact is the SHA-256 of its bytes.
- Any change of members, values, rules, or thresholds needs a new version with
  its own schema identity.

## Examples

All values are invented, including the readings.

| File | Content |
| --- | --- |
| `callgrind-profile-1/valid/` | A profile with `Ir` only, one with all events, and one in which two events are not recorded |
| `energy-calibration-1/valid/` | `two-events.json`, which meets the minimum standard, and `minimal.json`, which is valid but does not |
| `*/invalid.json` | Refused documents, one rule each, as [patches](workload.md#examples) of the valid ones |
| `energy-calibration-1/insufficient.json` | Valid calibrations with the conditions that they do not meet |
| `compatibility-1.json` | Pairs of a profile and a calibration, and of two profiles, with the expected reasons or estimate |

With `two-events.json`, the profile `all-events.json` has 20,000 `Ir` and 5,000
`Dr` per operation. The model gives 20,000 × 0.15 nJ + 5,000 × 0.2 nJ =
4,000 nJ per operation: 2 J for its 500,000 operations, or 4 J per million. With
the largest error of 0.0403, the interval is 3.8388 J to 4.1612 J per million.

[#50]: https://github.com/OpenTLV/opentlv-probe/issues/50
[#51]: https://github.com/OpenTLV/opentlv-probe/issues/51
[#93]: https://github.com/OpenTLV/opentlv-probe/issues/93
[#94]: https://github.com/OpenTLV/opentlv-probe/issues/94
[#95]: https://github.com/OpenTLV/opentlv-probe/issues/95
[#96]: https://github.com/OpenTLV/opentlv-probe/issues/96
[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119
[callgrind format]: https://valgrind.org/docs/manual/cl-format.html
[profile schema]: ../src/opentlv_probe/companion/schemas/callgrind-profile-1.schema.json
[comparison schema]: ../src/opentlv_probe/comparison/schemas/energy-comparison-1.schema.json
[calibration schema]: ../src/opentlv_probe/companion/schemas/energy-calibration-1.schema.json
[examples]: ../src/opentlv_probe/companion/examples/

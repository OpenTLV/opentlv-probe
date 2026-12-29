<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Compare estimated energy

This guide shows how to compare the counts and the estimated energy of saved
Callgrind profiles with `opentlv-probe energy`, how to read the result, and what
[TestLab](#use-in-testlab) supplies. The [energy evidence](energy-evidence.md)
specification defines every rule.

**No real target is supported yet.** The example decodes real messages of the
Fixed Corpus cases, but everything measured is invented: the implementations
Alpha, Beta, and Gamma, their counts, the target, and the native readings. The
calibration is marked `synthetic`, and so is every estimate. The numbers say
nothing about a real library or computer.

The test `tests/test_energy_guide.py` runs every example and compares its exit
code and output with this guide.

## Why an estimate is not a measurement

Callgrind counts events in a simulation. It measures no energy. The energy or
time of a run under Callgrind, and the duration of a CI job, say nothing about
native energy, and Probe never uses them.

A calibration relates the counts to native readings of one target. An estimate
is the prediction of that model for other work of the same kind. Its interval
covers the largest error on workloads that the model was not fitted to. It has
no stated probability and leaves out the accuracy of the instrument.

## Before you start

[Install Probe](development.md#run-the-tests) and run the commands from the
Probe checkout. They need no Valgrind, sensor, adapter, Corpus, or network. The
saved files are in `tests/data/energy/`:

| File | Implementation | What it shows |
| --- | --- | --- |
| `alpha-1.0.json` | Alpha 1.0 | The reference, with 4 J per million operations |
| `alpha-1.1.json` | Alpha 1.1 | 2 % fewer instructions and data reads |
| `beta-2.0.json` | Beta 2.0 | 30 % fewer instructions and data reads |
| `gamma-3.2.json` | Gamma 3.2 | The output does not have the event `Dr`, which the model needs |
| `beta-2.0-short.json` | Beta 2.0 | The same mix with half of the repetitions, which is another workload |
| `calibration.json` | | The synthetic calibration with its samples |

Each profile has the Callgrind output that it was made from next to it, such as
`alpha-1.0.callgrind.out`.

## Check the evidence

A profile names its Callgrind output by its SHA-256. Check both before you use
the counts:

```python
from pathlib import Path

from opentlv_probe.callgrind import check_output, read_profile

for path in sorted(Path("tests/data/energy").glob("*.callgrind.out")):
    name = path.name.removesuffix(".callgrind.out")
    profile = read_profile(path.with_name(f"{name}.json").read_bytes())
    with path.open("rb") as output:
        print(f"{name}: {profile.diagnostic or check_output(profile, output) or 'agrees'}")
```

It prints:

```text
alpha-1.0: agrees
alpha-1.1: agrees
beta-2.0-short: agrees
beta-2.0: agrees
gamma-3.2: agrees
```

## Counts only

Without a calibration, there are only counts:

```sh
opentlv-probe energy tests/data/energy/alpha-1.0.json tests/data/energy/beta-2.0.json --json counts.json --markdown counts.md
```

Exit code 0. Standard error has a summary:

```text
run 0: no estimate: no-calibration
run 1: no estimate: no-calibration
run 1 compared with run 0: counts-only: no-estimate
```

The counts per operation of both runs are in the outputs. Fewer instructions
are not a saving of energy, and a missing estimate is not an energy of zero.

## Estimates and their comparison

The first profile is the reference, and every other one is compared with it:

```sh
opentlv-probe energy tests/data/energy/alpha-1.0.json tests/data/energy/alpha-1.1.json tests/data/energy/beta-2.0.json tests/data/energy/gamma-3.2.json tests/data/energy/beta-2.0-short.json --calibration tests/data/energy/calibration.json --json comparison.json --markdown comparison.md
```

Exit code 0.

```text
run 0: synthetic estimate: 4 (3.8388 to 4.1612) J per million operations
run 1: synthetic estimate: 3.92 (3.76202 to 4.07798) J per million operations
run 2: synthetic estimate: 2.8 (2.68716 to 2.91284) J per million operations
run 3: no estimate: event-unavailable
run 4: synthetic estimate: 2.8 (2.68716 to 2.91284) J per million operations
run 1 compared with run 0: inconclusive
run 2 compared with run 0: lower
run 3 compared with run 0: counts-only: no-estimate
run 4 compared with run 0: refused: workload
```

| Run | Result | Meaning |
| --- | --- | --- |
| Alpha 1.1 | `inconclusive` | The intervals overlap. The evidence does not show that it needs less energy, although its estimate is smaller |
| Beta 2.0 | `lower` | Its whole interval is below that of the reference. The model predicts a saving of 0.92596 J to 1.47404 J per million operations |
| Gamma 3.2 | `counts-only` | The model needs `Dr`, which was not recorded. The other counts can still be compared |
| Beta 2.0, short | `refused` | The workload has another digest. Nothing is compared, although both runs have an estimate |

The energy of Alpha 1.0 can be checked by hand. It has 20,000 `Ir` and 5,000
`Dr` per operation, so the model gives 20,000 × 0.15 nJ + 5,000 × 0.2 nJ =
4,000 nJ per operation, or 4 J per million. The largest error is 0.0403.

The files [`comparison.json`][example artifact] and [`comparison.md`][example
summary] in the tests are the outputs of this command. `VERSION` stands there for
the version of Probe.

## Reproduce a comparison

The same files, paths, and version of Probe give the same bytes. To repeat a
comparison of someone else:

1. Get the profiles and the calibration, and check them against each `sha256` in
   the artifact.
2. Get the Callgrind output of each profile, and [check it](#check-the-evidence).
3. Run `energy` with the same paths and order, and compare the artifacts.

Probe recomputes the coefficients and errors of the calibration from its samples
every time. It cannot check that the recorded readings are true.

## Use in TestLab

[OpenTLV TestLab] owns everything that needs a library, a profiler, or an
instrument:

| Probe | TestLab |
| --- | --- |
| The contracts, and offline validation | Drivers for each library, and builds |
| Counts per operation, the fit, and its errors | Running Callgrind, and writing profiles |
| Estimates, comparisons, and refusals | The target, the instrument, and native readings |
| | Raw evidence, publication, and interpretation |

The steps for real evidence of a Fixed decode are:

1. **Fix the workload.** Choose the messages, their order, the repetitions, and
   the region before anything is measured, and write the
   [workload](workload.md) with the check IDs and digests of the pinned Corpus.
2. **Profile.** Run the driver of each build under Callgrind, with collection
   limited to the region and with explicit cache sizes. Keep the output, and
   write the [profile](energy-evidence.md#callgrind-profile).
3. **Measure natively.** Run the same builds outside Valgrind on the target, at
   least five times for each sample, and record every reading with its
   executions, duration, and energy. Keep the raw measurements.
4. **Calibrate.** Join the counts and readings as training and holdout samples
   in a [calibration](energy-evidence.md#energy-calibration) with the evidence
   `native`. `calibration.json` shows the form: each entry of `samples` has the
   profile, the SHA-256 of the raw measurements, and all readings.
5. **Compare.** Run `opentlv-probe energy` on the profiles, and publish both
   outputs with the profiles, the calibration, and the raw evidence.

**Open dependency.** Steps 3 and 4 have not been done for any real target.
[OpenTLV/opentlv-testlab#97] owns the first native calibration. Until it exists
and meets the [minimum standard](energy-evidence.md#minimum-standard), use
`energy` without a calibration for real profiles. Renaming synthetic evidence to
`native` is never a substitute.

Time and memory of the same workload are measured in other runs, as the
[performance guide](performance-guide.md#collect-measurements-in-testlab)
describes. The workload digest connects them with the profiles.

The command is optional. The exit code says only whether the output was written,
so it is no gate. Conformance reports, verdicts, and the CI result do not
depend on it.

## Threats to validity

- **One target.** An estimate holds for the processor, the configuration, the
  energy boundary, and the idle policy of the calibration, and for no other.
- **One kind of work.** The model covers the operation, outcome, and region of
  its domain, within the range of its holdout samples.
- **Other instructions.** An implementation with another mix, such as vector
  code, can need more or less energy for the same counts, also within the range.
- **Unseen work.** The kernel, waiting, input, and output are not in the counts.
- **Simulated hardware.** The caches and branch predictor of Callgrind are not
  those of the target.
- **Shared errors.** Both estimates use one model. An interval covers only errors
  as large as those on the holdout readings, so `lower` is a prediction that
  native readings of both builds should confirm.
- **Instrument.** Its accuracy is shown and is not in the interval.

[OpenTLV TestLab]: https://github.com/OpenTLV/opentlv-testlab
[OpenTLV/opentlv-testlab#97]: https://github.com/OpenTLV/opentlv-testlab/issues/97
[example artifact]: ../tests/data/energy-comparison.json
[example summary]: ../tests/data/energy-comparison.md

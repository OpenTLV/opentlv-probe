# Probe performance comparison

Derived from the performance comparison artifact of saved measurements, which remain the evidence for every value. A result holds for this workload and environment. It is neither a statement of statistical significance nor a ranking, and neither a conformance verdict nor a CI result.

**Synthetic evidence:** at least one measurement has invented values, so its results say nothing about a real implementation.

## Result

- schema: `urn:opentlv:probe:schema:performance-comparison:1`
- probe version: `"VERSION"`

### Sides

| side | name | version | revision | workload | workload digest |
| --- | --- | --- | --- | --- | --- |
| `baseline` | `"example-library"` | `"1.0.0"` | `not recorded` | `"synthetic messages mix"` | `sha256:4320b44ac5cb8458755664badb6bcbb4f232f325fa8506eb729e26db1fa1b746` |
| `candidate` | `"example-library"` | `"2.0.0"` | `not recorded` | `"synthetic messages mix"` | `sha256:4320b44ac5cb8458755664badb6bcbb4f232f325fa8506eb729e26db1fa1b746` |

### Candidate compared with the baseline

| quantity | unit | better | result | difference | low | high | relative_percent | reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `time-per-operation` | `ns/op` | `lower` | `improvement` | `-400.8` | `-423.2` | `-380` | `-20` | `[]` |
| `throughput` | `MB/s` | `higher` | `improvement` | `383.234` | `361.911` | `403.056` | `25` | `[]` |
| `allocations-per-operation` | `allocations/op` | `lower` | `regression` | `1` | `1` | `1` | `50` | `[]` |
| `allocated-bytes-per-operation` | `bytes/op` | `lower` | `inconclusive` | `3.5` | `-6` | `12` | `2.67176` | `overlap` |
| `peak-live-bytes` | `bytes` | `lower` | `unavailable` | `not compared` | `not compared` | `not compared` | `not compared` | `counter-unavailable` |
| `peak-process-bytes` | `bytes` | `lower` | `incompatible` | `not compared` | `not compared` | `not compared` | `not compared` | `method` |

- unavailable: `a side has no complete values, which is not a value of zero`
- incompatible: `the work, the conditions, or the methods differ, so nothing is compared`
- inconclusive: `there are too few samples, or the central ranges overlap, so no difference is shown`
- improvement: `the central ranges are separate, and the candidate is on the better side`
- regression: `the central ranges are separate, and the candidate is on the worse side`

### Samples

| quantity | unit | side | median | minimum | maximum | central low | central high | rank | available | samples | missing | evidence | source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `time-per-operation` | `ns/op` | `baseline` | `2004` | `1996` | `2020` | `1996` | `2020` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 0, sha256 669adf5ea9f4462535032be1c8fcda7a273d12f880faae63647a5dce0c59ad81` |
| `time-per-operation` | `ns/op` | `candidate` | `1603.2` | `1596.8` | `1616` | `1596.8` | `1616` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 0, sha256 a80efced6965a62b0c81fa250cfdaea035b15b4442323b220fd681f9905920f9` |
| `throughput` | `MB/s` | `baseline` | `1532.94` | `1520.79` | `1539.08` | `1520.79` | `1539.08` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 0, sha256 669adf5ea9f4462535032be1c8fcda7a273d12f880faae63647a5dce0c59ad81` |
| `throughput` | `MB/s` | `candidate` | `1916.17` | `1900.99` | `1923.85` | `1900.99` | `1923.85` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 0, sha256 a80efced6965a62b0c81fa250cfdaea035b15b4442323b220fd681f9905920f9` |
| `allocations-per-operation` | `allocations/op` | `baseline` | `2` | `2` | `2` | `2` | `2` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 440801d46d21d0d5aab946bb25ee116da7829a52b66da9d5c380db9f5a68fde8` |
| `allocations-per-operation` | `allocations/op` | `candidate` | `3` | `3` | `3` | `3` | `3` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 6d2799e36f5e0c5c42c72f90fc55add7a98afc2f331915642873480a47e96fbc` |
| `allocated-bytes-per-operation` | `bytes/op` | `baseline` | `131` | `128` | `137` | `128` | `137` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 440801d46d21d0d5aab946bb25ee116da7829a52b66da9d5c380db9f5a68fde8` |
| `allocated-bytes-per-operation` | `bytes/op` | `candidate` | `134.5` | `131` | `140` | `131` | `140` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 6d2799e36f5e0c5c42c72f90fc55add7a98afc2f331915642873480a47e96fbc` |
| `peak-live-bytes` | `bytes` | `baseline` | `192` | `192` | `192` | `192` | `192` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 440801d46d21d0d5aab946bb25ee116da7829a52b66da9d5c380db9f5a68fde8` |
| `peak-live-bytes` | `bytes` | `candidate` | `no value` | `no value` | `no value` | `too few values` | `too few values` | `too few values` | `0` | `6` | `unsupported: 6` | `synthetic` | `measurement 1, sha256 6d2799e36f5e0c5c42c72f90fc55add7a98afc2f331915642873480a47e96fbc` |
| `peak-process-bytes` | `bytes` | `baseline` | `3145728` | `3145728` | `3145728` | `3145728` | `3145728` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 2, sha256 07d969440110a6f5d19e152afc735afb7a5d2b3fe30e0ee705ea8e40fbe566ad` |
| `peak-process-bytes` | `bytes` | `candidate` | `3000000` | `3000000` | `3000000` | `3000000` | `3000000` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 2, sha256 9c6540a5f390a81f7f4d98d08b09ef7a2342148164ff127d83c6871a633c9bf8` |

## Exclusions and limitations

- `allocated-bytes-per-operation`: `inconclusive`
  - overlap:
    - location: `null (it has none)`
    - message: `"the central ranges overlap"`
- `peak-live-bytes`: `unavailable`
  - `counter-unavailable`:
    - location: `"/samples/0/peak_live_bytes"`
    - message: `"6 of the 6 samples of the candidate have no value"`
- `peak-process-bytes`: `incompatible`
  - method:
    - location: `"/method/window"`
    - message: `"the baseline has \"process-lifetime\", and the candidate has \"measured-region\""`

## Baseline

- implementation:
  - name: `"example-library"`
  - version: `"1.0.0"`
- workload:
  - name: `"synthetic messages mix"`
  - digest: `"sha256:4320b44ac5cb8458755664badb6bcbb4f232f325fa8506eb729e26db1fa1b746"`
  - definition:
    - operation:
      - standard: `null`
      - request:
        - operation: `"decode"`
        - strictness: `"strict"`
        - view: `"sequence"`
      - semantics: `"Decode one message and visit every element in order. The tag and the value of each element are read and not copied."`
    - outcome: `"accept"`
    - inputs: `2`
    - warm_up: `1`
    - repetitions: `250000`
    - operations: `500000`
    - bytes: `1536000000`
    - region:
      - loop: `true`
      - setup: `true`
      - result_read: `false`
      - release: `true`
- measurements 0:
  - path: `"baseline-timing.json"`
  - sha256: `"669adf5ea9f4462535032be1c8fcda7a273d12f880faae63647a5dce0c59ad81"`
  - evidence: `"synthetic"`
  - kind: `"timing"`
  - source:
    - run: `"example-timing-1"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"0b4e70dd0762d6c4765b3f767e46d6a5d5781e828b3b2008958d9f06be5e9029"`
    - report: `null`
    - selection: `null`
  - build:
    - sha256: `"ea01aafb1ecbca4e275bfffbad3820b331c9a84c0b169e6e0bb5451071408645"`
    - compiler:
      - name: `"gcc"`
      - version: `"13.3.0"`
    - options: `["-O2"]`
  - platform:
    - architecture: `"x86_64"`
    - system: `"linux"`
  - environment:
    - cpu: `"Example CPU 1000"`
    - system_version: `"6.8.0"`
    - configuration: `"fixed frequency, turbo off, one core in use"`
    - runtime 0:
      - name: `"glibc"`
      - version: `"2.39"`
  - method:
    - tool:
      - name: `"example-timer"`
      - version: `"1.0.0"`
    - clock:
      - name: `"CLOCK_MONOTONIC"`
      - resolution_ns: `1`
    - process: `"fresh"`
  - samples: `6`
- measurements 1:
  - path: `"baseline-allocation.json"`
  - sha256: `"440801d46d21d0d5aab946bb25ee116da7829a52b66da9d5c380db9f5a68fde8"`
  - evidence: `"synthetic"`
  - kind: `"allocation"`
  - source:
    - run: `"example-allocation-1"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"5c5ce4077e890cfc0a8761f7e0628b8c60cc02b07c7e54c5e7739519a2711136"`
    - report: `null`
    - selection: `null`
  - build:
    - sha256: `"a8182d0d8e7c9684df23c7bd5c613e86914e376fcabcfa3b41215a08a4e0c7e7"`
    - compiler:
      - name: `"gcc"`
      - version: `"13.3.0"`
    - options: `["-O2"]`
  - platform:
    - architecture: `"x86_64"`
    - system: `"linux"`
  - environment:
    - cpu: `"Example CPU 1000"`
    - system_version: `"6.8.0"`
    - configuration: `"fixed frequency, turbo off, one core in use"`
    - runtime 0:
      - name: `"glibc"`
      - version: `"2.39"`
  - method:
    - tool:
      - name: `"example-heap-counter"`
      - version: `"1.0.0"`
    - technique: `"interposition"`
    - threads: `"measuring"`
    - byte_basis: `"requested"`
    - process: `"fresh"`
  - samples: `6`
- measurements 2:
  - path: `"baseline-process-memory.json"`
  - sha256: `"07d969440110a6f5d19e152afc735afb7a5d2b3fe30e0ee705ea8e40fbe566ad"`
  - evidence: `"synthetic"`
  - kind: `"process-memory"`
  - source:
    - run: `"example-memory-1"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"2cebc1559ee5cde427918843bd4e8da91f51bca606cc8e17d2a22f83846d2605"`
    - report: `null`
    - selection: `null`
  - build:
    - sha256: `"ea01aafb1ecbca4e275bfffbad3820b331c9a84c0b169e6e0bb5451071408645"`
    - compiler:
      - name: `"gcc"`
      - version: `"13.3.0"`
    - options: `["-O2"]`
  - platform:
    - architecture: `"x86_64"`
    - system: `"linux"`
  - environment:
    - cpu: `"Example CPU 1000"`
    - system_version: `"6.8.0"`
    - configuration: `"fixed frequency, turbo off, one core in use"`
    - runtime 0:
      - name: `"glibc"`
      - version: `"2.39"`
  - method:
    - tool:
      - name: `"example-launcher"`
      - version: `"1.0.0"`
    - quantity: `"peak-resident-set"`
    - interface: `"getrusage ru_maxrss"`
    - processes: `"single"`
    - window: `"process-lifetime"`
    - process: `"fresh"`
  - samples: `6`

## Candidate

- implementation:
  - name: `"example-library"`
  - version: `"2.0.0"`
- workload:
  - name: `"synthetic messages mix"`
  - digest: `"sha256:4320b44ac5cb8458755664badb6bcbb4f232f325fa8506eb729e26db1fa1b746"`
  - definition:
    - operation:
      - standard: `null`
      - request:
        - operation: `"decode"`
        - strictness: `"strict"`
        - view: `"sequence"`
      - semantics: `"Decode one message and visit every element in order. The tag and the value of each element are read and not copied."`
    - outcome: `"accept"`
    - inputs: `2`
    - warm_up: `1`
    - repetitions: `250000`
    - operations: `500000`
    - bytes: `1536000000`
    - region:
      - loop: `true`
      - setup: `true`
      - result_read: `false`
      - release: `true`
- measurements 0:
  - path: `"candidate-timing.json"`
  - sha256: `"a80efced6965a62b0c81fa250cfdaea035b15b4442323b220fd681f9905920f9"`
  - evidence: `"synthetic"`
  - kind: `"timing"`
  - source:
    - run: `"example-timing-1"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"0b4e70dd0762d6c4765b3f767e46d6a5d5781e828b3b2008958d9f06be5e9029"`
    - report: `null`
    - selection: `null`
  - build:
    - sha256: `"ea01aafb1ecbca4e275bfffbad3820b331c9a84c0b169e6e0bb5451071408645"`
    - compiler:
      - name: `"gcc"`
      - version: `"13.3.0"`
    - options: `["-O2"]`
  - platform:
    - architecture: `"x86_64"`
    - system: `"linux"`
  - environment:
    - cpu: `"Example CPU 1000"`
    - system_version: `"6.8.0"`
    - configuration: `"fixed frequency, turbo off, one core in use"`
    - runtime 0:
      - name: `"glibc"`
      - version: `"2.39"`
  - method:
    - tool:
      - name: `"example-timer"`
      - version: `"1.0.0"`
    - clock:
      - name: `"CLOCK_MONOTONIC"`
      - resolution_ns: `1`
    - process: `"fresh"`
  - samples: `6`
- measurements 1:
  - path: `"candidate-allocation.json"`
  - sha256: `"6d2799e36f5e0c5c42c72f90fc55add7a98afc2f331915642873480a47e96fbc"`
  - evidence: `"synthetic"`
  - kind: `"allocation"`
  - source:
    - run: `"example-allocation-1"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"5c5ce4077e890cfc0a8761f7e0628b8c60cc02b07c7e54c5e7739519a2711136"`
    - report: `null`
    - selection: `null`
  - build:
    - sha256: `"a8182d0d8e7c9684df23c7bd5c613e86914e376fcabcfa3b41215a08a4e0c7e7"`
    - compiler:
      - name: `"gcc"`
      - version: `"13.3.0"`
    - options: `["-O2"]`
  - platform:
    - architecture: `"x86_64"`
    - system: `"linux"`
  - environment:
    - cpu: `"Example CPU 1000"`
    - system_version: `"6.8.0"`
    - configuration: `"fixed frequency, turbo off, one core in use"`
    - runtime 0:
      - name: `"glibc"`
      - version: `"2.39"`
  - method:
    - tool:
      - name: `"example-heap-counter"`
      - version: `"1.0.0"`
    - technique: `"interposition"`
    - threads: `"measuring"`
    - byte_basis: `"requested"`
    - process: `"fresh"`
  - samples: `6`
- measurements 2:
  - path: `"candidate-process-memory.json"`
  - sha256: `"9c6540a5f390a81f7f4d98d08b09ef7a2342148164ff127d83c6871a633c9bf8"`
  - evidence: `"synthetic"`
  - kind: `"process-memory"`
  - source:
    - run: `"example-memory-1"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"2cebc1559ee5cde427918843bd4e8da91f51bca606cc8e17d2a22f83846d2605"`
    - report: `null`
    - selection: `null`
  - build:
    - sha256: `"ea01aafb1ecbca4e275bfffbad3820b331c9a84c0b169e6e0bb5451071408645"`
    - compiler:
      - name: `"gcc"`
      - version: `"13.3.0"`
    - options: `["-O2"]`
  - platform:
    - architecture: `"x86_64"`
    - system: `"linux"`
  - environment:
    - cpu: `"Example CPU 1000"`
    - system_version: `"6.8.0"`
    - configuration: `"fixed frequency, turbo off, one core in use"`
    - runtime 0:
      - name: `"glibc"`
      - version: `"2.39"`
  - method:
    - tool:
      - name: `"example-launcher"`
      - version: `"1.0.0"`
    - quantity: `"peak-resident-set"`
    - interface: `"getrusage ru_maxrss"`
    - processes: `"single"`
    - window: `"measured-region"`
    - process: `"fresh"`
  - samples: `6`

## Source members

- `time-per-operation`: `elapsed_ns`
- throughput: `elapsed_ns`
- `allocations-per-operation`: `allocations`
- `allocated-bytes-per-operation`: `allocated_bytes`
- `peak-live-bytes`: `peak_live_bytes`
- `peak-process-bytes`: `peak_process_bytes`

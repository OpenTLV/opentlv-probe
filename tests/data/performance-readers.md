# Probe performance comparison

Derived from the performance comparison artifact of saved measurements, which remain the evidence for every value. A result holds for this workload and environment. It is neither a statement of statistical significance nor a ranking, and neither a conformance verdict nor a CI result.

**Synthetic evidence:** at least one measurement has invented values, so its results say nothing about a real implementation.

## Result

- schema: `urn:opentlv:probe:schema:performance-comparison:1`
- probe version: `"VERSION"`

### Sides

| side | name | version | revision | workload | workload digest |
| --- | --- | --- | --- | --- | --- |
| `baseline` | `"Alpha"` | `"1.0"` | `not recorded` | `"Fixed decode, accepted messages"` | `sha256:5c0ffcc615f9d2724115248641987e407e46fe52fd550f35d54e181236ab33f5` |
| `candidate` | `"Beta"` | `"2.0"` | `not recorded` | `"Fixed decode, accepted messages"` | `sha256:5c0ffcc615f9d2724115248641987e407e46fe52fd550f35d54e181236ab33f5` |

### Candidate compared with the baseline

| quantity | unit | better | result | difference | low | high | relative_percent | reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `time-per-operation` | `ns/op` | `lower` | `improvement` | `-1399` | `-1428` | `-1374` | `-27.98` | `[]` |
| `throughput` | `MB/s` | `higher` | `improvement` | `0.792546` | `0.776708` | `0.807772` | `38.8503` | `[]` |
| `allocations-per-operation` | `allocations/op` | `lower` | `regression` | `2` | `2` | `2` | `200` | `[]` |
| `allocated-bytes-per-operation` | `bytes/op` | `lower` | `regression` | `96` | `96` | `96` | `150` | `[]` |
| `peak-live-bytes` | `bytes` | `lower` | `regression` | `32` | `32` | `32` | `50` | `[]` |
| `peak-process-bytes` | `bytes` | `lower` | `inconclusive` | `8192` | `-16384` | `28672` | `0.259909` | `overlap` |

- inconclusive: `there are too few samples, or the central ranges overlap, so no difference is shown`
- improvement: `the central ranges are separate, and the candidate is on the better side`
- regression: `the central ranges are separate, and the candidate is on the worse side`

### Samples

| quantity | unit | side | median | minimum | maximum | central low | central high | rank | available | samples | missing | evidence | source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `time-per-operation` | `ns/op` | `baseline` | `5000` | `4982` | `5060` | `4990` | `5020` | `2` | `10` | `10` | `[]` | `synthetic` | `measurement 0, sha256 2d0c9cc4a0f75d1a23490709d7cef70b531ee9c0cbaf2891f6c5363d6c86b4e3` |
| `time-per-operation` | `ns/op` | `candidate` | `3601` | `3588` | `5280` | `3592` | `3616` | `2` | `10` | `10` | `[]` | `synthetic` | `measurement 0, sha256 8232be3c85cfc4d2ab60230312eaed8fa556f57c39e81b1fb2b47354f9440dd0` |
| `throughput` | `MB/s` | `baseline` | `2.04` | `2.01581` | `2.04738` | `2.03187` | `2.04409` | `2` | `10` | `10` | `[]` | `synthetic` | `measurement 0, sha256 2d0c9cc4a0f75d1a23490709d7cef70b531ee9c0cbaf2891f6c5363d6c86b4e3` |
| `throughput` | `MB/s` | `candidate` | `2.83255` | `1.93181` | `2.84281` | `2.82079` | `2.83965` | `2` | `10` | `10` | `[]` | `synthetic` | `measurement 0, sha256 8232be3c85cfc4d2ab60230312eaed8fa556f57c39e81b1fb2b47354f9440dd0` |
| `allocations-per-operation` | `allocations/op` | `baseline` | `1` | `1` | `1` | `1` | `1` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 f2a51a9276e194d61c1e8a77def7cf8c14ef3b8b9e0b1b3714d39f8ca24063ac` |
| `allocations-per-operation` | `allocations/op` | `candidate` | `3` | `3` | `3` | `3` | `3` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 f918410170aaeae6feb3dc1ba0f914b49b2c4e7ab4ea1d9b38ddb1b7d77096b6` |
| `allocated-bytes-per-operation` | `bytes/op` | `baseline` | `64` | `64` | `64` | `64` | `64` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 f2a51a9276e194d61c1e8a77def7cf8c14ef3b8b9e0b1b3714d39f8ca24063ac` |
| `allocated-bytes-per-operation` | `bytes/op` | `candidate` | `160` | `160` | `160` | `160` | `160` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 f918410170aaeae6feb3dc1ba0f914b49b2c4e7ab4ea1d9b38ddb1b7d77096b6` |
| `peak-live-bytes` | `bytes` | `baseline` | `64` | `64` | `64` | `64` | `64` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 f2a51a9276e194d61c1e8a77def7cf8c14ef3b8b9e0b1b3714d39f8ca24063ac` |
| `peak-live-bytes` | `bytes` | `candidate` | `96` | `96` | `96` | `96` | `96` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 1, sha256 f918410170aaeae6feb3dc1ba0f914b49b2c4e7ab4ea1d9b38ddb1b7d77096b6` |
| `peak-process-bytes` | `bytes` | `baseline` | `3151872` | `3145728` | `3166208` | `3145728` | `3166208` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 2, sha256 7a3d139393b30663ed286d84dc202642af21891f9d1bcefbdb88ee18c82b383d` |
| `peak-process-bytes` | `bytes` | `candidate` | `3160064` | `3149824` | `3174400` | `3149824` | `3174400` | `1` | `6` | `6` | `[]` | `synthetic` | `measurement 2, sha256 031e5eaa6cd55449db0e4b50cdf183a7a0012f2a60547cab584688510e0b2aba` |

## Exclusions and limitations

- `peak-process-bytes`: `inconclusive`
  - overlap:
    - location: `null (it has none)`
    - message: `"the central ranges overlap"`

## Baseline

- implementation:
  - name: `"Alpha"`
  - version: `"1.0"`
- workload:
  - name: `"Fixed decode, accepted messages"`
  - digest: `"sha256:5c0ffcc615f9d2724115248641987e407e46fe52fd550f35d54e181236ab33f5"`
  - definition:
    - operation:
      - standard:
        - ref: `"urn:opentlv:corpus:standard:fixed"`
        - rules: `"flat"`
      - request:
        - operation: `"decode"`
        - strictness: `"strict"`
        - view: `"sequence"`
      - semantics: `"Decode one message and visit every element in order. The tag and the value of each element are read and not copied."`
    - outcome: `"accept"`
    - inputs: `5`
    - warm_up: `1`
    - repetitions: `100000`
    - operations: `500000`
    - bytes: `5100000`
    - region:
      - loop: `true`
      - setup: `true`
      - result_read: `false`
      - release: `true`
- measurements 0:
  - path: `"tests/data/performance/alpha-1.0.timing.json"`
  - sha256: `"2d0c9cc4a0f75d1a23490709d7cef70b531ee9c0cbaf2891f6c5363d6c86b4e3"`
  - evidence: `"synthetic"`
  - kind: `"timing"`
  - source:
    - run: `"example-alpha-1.0-timing"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"53d526f560fb006a2249cb015667cbbdd5d0913f05daa3a0abb17680a9c94a00"`
    - report: `null`
    - selection:
      - snapshot_sha256: `"2e30ad1ce2bd0596019718ac2a226f7b674182c43242f9c25e91e9e0e2cdae5f"`
      - excluded 0:
        - check:
          - check_id: `"fixed.flat.000014/decode"`
          - digest: `"sha256:cf30501a6b308845002e148885900ee51aacfb38c7f7f2ba3c7137a8ea6b691d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 1:
        - check:
          - check_id: `"fixed.flat.000016/decode"`
          - digest: `"sha256:58db053d873d95d40e3750aba7ebac4614b3da6932e2ed2e42caf0c2333e373d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 2:
        - check:
          - check_id: `"fixed.flat.000017/decode"`
          - digest: `"sha256:f6cf3637e0ebac9e97da859d6e937ef022c22f9cd7a39719d911afe192b03f29"`
        - reason: `"rejected messages are measured in another workload"`
  - build:
    - sha256: `"15cb4fdf9a6841cf50aaac07f4e2ce320a99f190c24937923c8b856cab057f12"`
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
  - samples: `10`
- measurements 1:
  - path: `"tests/data/performance/alpha-1.0.allocation.json"`
  - sha256: `"f2a51a9276e194d61c1e8a77def7cf8c14ef3b8b9e0b1b3714d39f8ca24063ac"`
  - evidence: `"synthetic"`
  - kind: `"allocation"`
  - source:
    - run: `"example-alpha-1.0-allocation"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"7073051faf1cecccc722275e9bd6274b6821a7903f1a49008ce570600c6f109f"`
    - report: `null`
    - selection:
      - snapshot_sha256: `"2e30ad1ce2bd0596019718ac2a226f7b674182c43242f9c25e91e9e0e2cdae5f"`
      - excluded 0:
        - check:
          - check_id: `"fixed.flat.000014/decode"`
          - digest: `"sha256:cf30501a6b308845002e148885900ee51aacfb38c7f7f2ba3c7137a8ea6b691d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 1:
        - check:
          - check_id: `"fixed.flat.000016/decode"`
          - digest: `"sha256:58db053d873d95d40e3750aba7ebac4614b3da6932e2ed2e42caf0c2333e373d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 2:
        - check:
          - check_id: `"fixed.flat.000017/decode"`
          - digest: `"sha256:f6cf3637e0ebac9e97da859d6e937ef022c22f9cd7a39719d911afe192b03f29"`
        - reason: `"rejected messages are measured in another workload"`
  - build:
    - sha256: `"15cb4fdf9a6841cf50aaac07f4e2ce320a99f190c24937923c8b856cab057f12"`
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
  - path: `"tests/data/performance/alpha-1.0.process-memory.json"`
  - sha256: `"7a3d139393b30663ed286d84dc202642af21891f9d1bcefbdb88ee18c82b383d"`
  - evidence: `"synthetic"`
  - kind: `"process-memory"`
  - source:
    - run: `"example-alpha-1.0-process-memory"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"85200795cbe6508ed993bf952d1aef33e5c05e0bae810e9335d3801319f55852"`
    - report: `null`
    - selection:
      - snapshot_sha256: `"2e30ad1ce2bd0596019718ac2a226f7b674182c43242f9c25e91e9e0e2cdae5f"`
      - excluded 0:
        - check:
          - check_id: `"fixed.flat.000014/decode"`
          - digest: `"sha256:cf30501a6b308845002e148885900ee51aacfb38c7f7f2ba3c7137a8ea6b691d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 1:
        - check:
          - check_id: `"fixed.flat.000016/decode"`
          - digest: `"sha256:58db053d873d95d40e3750aba7ebac4614b3da6932e2ed2e42caf0c2333e373d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 2:
        - check:
          - check_id: `"fixed.flat.000017/decode"`
          - digest: `"sha256:f6cf3637e0ebac9e97da859d6e937ef022c22f9cd7a39719d911afe192b03f29"`
        - reason: `"rejected messages are measured in another workload"`
  - build:
    - sha256: `"15cb4fdf9a6841cf50aaac07f4e2ce320a99f190c24937923c8b856cab057f12"`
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
  - name: `"Beta"`
  - version: `"2.0"`
- workload:
  - name: `"Fixed decode, accepted messages"`
  - digest: `"sha256:5c0ffcc615f9d2724115248641987e407e46fe52fd550f35d54e181236ab33f5"`
  - definition:
    - operation:
      - standard:
        - ref: `"urn:opentlv:corpus:standard:fixed"`
        - rules: `"flat"`
      - request:
        - operation: `"decode"`
        - strictness: `"strict"`
        - view: `"sequence"`
      - semantics: `"Decode one message and visit every element in order. The tag and the value of each element are read and not copied."`
    - outcome: `"accept"`
    - inputs: `5`
    - warm_up: `1`
    - repetitions: `100000`
    - operations: `500000`
    - bytes: `5100000`
    - region:
      - loop: `true`
      - setup: `true`
      - result_read: `false`
      - release: `true`
- measurements 0:
  - path: `"tests/data/performance/beta-2.0.timing.json"`
  - sha256: `"8232be3c85cfc4d2ab60230312eaed8fa556f57c39e81b1fb2b47354f9440dd0"`
  - evidence: `"synthetic"`
  - kind: `"timing"`
  - source:
    - run: `"example-beta-2.0-timing"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"5d18ab3c29670e200b062d5a288ffe1ca7e396892af2303f3d55d8bac0480ce1"`
    - report: `null`
    - selection:
      - snapshot_sha256: `"2e30ad1ce2bd0596019718ac2a226f7b674182c43242f9c25e91e9e0e2cdae5f"`
      - excluded 0:
        - check:
          - check_id: `"fixed.flat.000014/decode"`
          - digest: `"sha256:cf30501a6b308845002e148885900ee51aacfb38c7f7f2ba3c7137a8ea6b691d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 1:
        - check:
          - check_id: `"fixed.flat.000016/decode"`
          - digest: `"sha256:58db053d873d95d40e3750aba7ebac4614b3da6932e2ed2e42caf0c2333e373d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 2:
        - check:
          - check_id: `"fixed.flat.000017/decode"`
          - digest: `"sha256:f6cf3637e0ebac9e97da859d6e937ef022c22f9cd7a39719d911afe192b03f29"`
        - reason: `"rejected messages are measured in another workload"`
  - build:
    - sha256: `"603114f5383bc44fb4cb5c719fba3ada9e4d67a04f26edcc5973f85c9d4ca225"`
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
  - samples: `10`
- measurements 1:
  - path: `"tests/data/performance/beta-2.0.allocation.json"`
  - sha256: `"f918410170aaeae6feb3dc1ba0f914b49b2c4e7ab4ea1d9b38ddb1b7d77096b6"`
  - evidence: `"synthetic"`
  - kind: `"allocation"`
  - source:
    - run: `"example-beta-2.0-allocation"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"8342c672010cd74bcc02f2e976c809c3e1519d5b3a733e450bf055f04db1d87a"`
    - report: `null`
    - selection:
      - snapshot_sha256: `"2e30ad1ce2bd0596019718ac2a226f7b674182c43242f9c25e91e9e0e2cdae5f"`
      - excluded 0:
        - check:
          - check_id: `"fixed.flat.000014/decode"`
          - digest: `"sha256:cf30501a6b308845002e148885900ee51aacfb38c7f7f2ba3c7137a8ea6b691d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 1:
        - check:
          - check_id: `"fixed.flat.000016/decode"`
          - digest: `"sha256:58db053d873d95d40e3750aba7ebac4614b3da6932e2ed2e42caf0c2333e373d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 2:
        - check:
          - check_id: `"fixed.flat.000017/decode"`
          - digest: `"sha256:f6cf3637e0ebac9e97da859d6e937ef022c22f9cd7a39719d911afe192b03f29"`
        - reason: `"rejected messages are measured in another workload"`
  - build:
    - sha256: `"603114f5383bc44fb4cb5c719fba3ada9e4d67a04f26edcc5973f85c9d4ca225"`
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
  - path: `"tests/data/performance/beta-2.0.process-memory.json"`
  - sha256: `"031e5eaa6cd55449db0e4b50cdf183a7a0012f2a60547cab584688510e0b2aba"`
  - evidence: `"synthetic"`
  - kind: `"process-memory"`
  - source:
    - run: `"example-beta-2.0-process-memory"`
    - collector:
      - name: `"example-collector"`
      - version: `"1.0.0"`
    - raw_sha256: `"4f50fbf4919f737dec3bb7f02e7575913e0c602b62bb4174e7f5e6123ccf23f4"`
    - report: `null`
    - selection:
      - snapshot_sha256: `"2e30ad1ce2bd0596019718ac2a226f7b674182c43242f9c25e91e9e0e2cdae5f"`
      - excluded 0:
        - check:
          - check_id: `"fixed.flat.000014/decode"`
          - digest: `"sha256:cf30501a6b308845002e148885900ee51aacfb38c7f7f2ba3c7137a8ea6b691d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 1:
        - check:
          - check_id: `"fixed.flat.000016/decode"`
          - digest: `"sha256:58db053d873d95d40e3750aba7ebac4614b3da6932e2ed2e42caf0c2333e373d"`
        - reason: `"rejected messages are measured in another workload"`
      - excluded 2:
        - check:
          - check_id: `"fixed.flat.000017/decode"`
          - digest: `"sha256:f6cf3637e0ebac9e97da859d6e937ef022c22f9cd7a39719d911afe192b03f29"`
        - reason: `"rejected messages are measured in another workload"`
  - build:
    - sha256: `"603114f5383bc44fb4cb5c719fba3ada9e4d67a04f26edcc5973f85c9d4ca225"`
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

## Source members

- `time-per-operation`: `elapsed_ns`
- throughput: `elapsed_ns`
- `allocations-per-operation`: `allocations`
- `allocated-bytes-per-operation`: `allocated_bytes`
- `peak-live-bytes`: `peak_live_bytes`
- `peak-process-bytes`: `peak_process_bytes`

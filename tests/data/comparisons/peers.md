# Probe comparison

Derived from the comparison artifact of saved reports, which remain the evidence for every value. A comparison is neither a conformance verdict nor a CI result: runs can agree and all fail.

## Result

- schema: `urn:opentlv:probe:schema:comparison:1`
- probe version: `"VERSION"`
- mode: `peer`
- result: `no-evidence`
- reasons:
  - `no-shared-judged-checks`
  - `session-incomplete`
  - `definition-changed`
  - `check-missing`
  - `execution-error`
  - `ci-differs`
- shared judged checks: `0`

## Coverage

### Runs

| run | name | version | revision | platform | report |
| --- | --- | --- | --- | --- | --- |
| `run 0` | `"stub-implementation"` | `"0"` | `not recorded` | `"linux"` | `"report-2.json"` |
| `run 1` | `"stub-implementation"` | `"0"` | `not recorded` | `"linux"` | `"report-3.json"` |
| `run 2` | `"stub-implementation"` | `"0"` | `not recorded` | `"linux"` | `"report-1.json"` |

### Coverage of each run

| run | selected | common | definition_changed | definition_conflict | partial | judged | shared_judged | judged_not_by_all | judged_not_common |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `run 0` | `2` | `0` | `1` | `0` | `1` | `2` | `0` | `0` | `2` |
| `run 1` | `8` | `0` | `1` | `0` | `7` | `4` | `0` | `0` | `4` |
| `run 2` | `4` | `0` | `1` | `0` | `3` | `1` | `0` | `0` | `1` |

### Counts of each report

| run | selected | attempted | judged | pass | fail | unsupported | not_applicable | error | undeclared_limit | support_conflict | known | unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `run 0` | `2` | `2` | `2` | `0` | `2` | `0` | `0` | `0` | `0` | `0` | `1` | `1` |
| `run 1` | `8` | `4` | `4` | `2` | `2` | `4` | `0` | `0` | `0` | `0` | `2` | `0` |
| `run 2` | `4` | `2` | `1` | `0` | `1` | `0` | `0` | `3` | `0` | `0` | `not recorded` | `not recorded` |

## Totals

- entries: `12`
- shared_judged: `0`

### Number of entries

| compared | value | entries |
| --- | --- | --- |
| `matching` | `common` | `0` |
| `matching` | `definition_changed` | `2` |
| `matching` | `definition_conflict` | `0` |
| `matching` | `partial` | `10` |
| `support` | `same` | `0` |
| `support` | `different` | `0` |
| `support` | `undetermined` | `0` |
| `verdict` | `all_pass` | `0` |
| `verdict` | `all_fail` | `0` |
| `verdict` | `mixed` | `0` |
| `observation` | `identical` | `0` |
| `observation` | `reason_only` | `0` |
| `observation` | `different` | `0` |
| `reason_match` | `same` | `0` |
| `reason_match` | `different` | `0` |
| `disposition` | `same` | `0` |
| `disposition` | `different` | `0` |

## Checks

### All checks

| check_id | matching | support | verdict | observation | reason_match | disposition | run 0 | run 1 | run 2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `"demo.flat.000001/decode"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `unsupported` | `missing (case-changed)` |
| `"demo.flat.000001/first"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `missing (case-changed)` | `fail` |
| `"demo.flat.000001/sequence"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `missing (case-changed)` | `error` |
| `"demo.flat.000002/decode"` | `definition-changed` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `fail` | `other-definition` | `error` |
| `"demo.flat.000002/decode"` | `definition-changed` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `other-definition` | `unsupported` | `other-definition` |
| `"demo.flat.000003/decode"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `fail` | `missing (case-changed)` | `error` |
| `"demo.flat.000003/find-any"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-changed)` | `unsupported` | `missing (case-changed)` |
| `"demo.flat.000003/find-first"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-changed)` | `pass` | `missing (case-changed)` |
| `"demo.flat.000003/find-last"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-changed)` | `fail` | `missing (case-changed)` |
| `"demo.flat.000004/find-any"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `unsupported` | `missing (case-not-named)` |
| `"demo.flat.000004/find-first"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `pass` | `missing (case-not-named)` |
| `"demo.flat.000004/find-last"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `fail` | `missing (case-not-named)` |

- not shared: `not every run judged the check with the same definition`
- support null: `the entry is not common`

## Differences and gaps

- `"demo.flat.000001/decode"`:
  - entry: `/entries/0`
  - digest: `"sha256:9b86607e094f96e7d55f007d42478a05cee2581f899bf674acc62afdd2d93e69"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `unsupported`
    - pointer: `/implementations/0/checks/0`
    - lifecycle: `active`
    - execution: `unsupported`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
    - cause: `null (the report records none)`
    - limit: `null (the report records none)`
    - undeclared_limit: `false`
    - support_conflict: `false`
  - run 2: `missing (case-changed)`
- `"demo.flat.000001/first"`:
  - entry: `/entries/1`
  - digest: `"sha256:cc2c70cc299189305ecb7573002baaf2a2e089a493c8900822bce5aeba66e701"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `missing (case-changed)`
  - run 2: `fail`
    - pointer: `/implementations/0/checks/0`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `unresolved`
- `"demo.flat.000001/sequence"`:
  - entry: `/entries/2`
  - digest: `"sha256:cc2c70cc299189305ecb7573002baaf2a2e089a493c8900822bce5aeba66e701"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `missing (case-changed)`
  - run 2: `error`
    - pointer: `/implementations/0/checks/1`
    - lifecycle: `active`
    - execution: `crashed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
- `"demo.flat.000002/decode"`:
  - entry: `/entries/3`
  - digest: `"sha256:b77219a903a830362f51a2ca74e29019cab5a478d96f6b02c6e149dfde92d0e4"`
  - matching: `definition-changed`
  - run 0: `fail`
    - pointer: `/implementations/0/checks/0`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `unresolved`
  - run 1: `other-definition`
  - run 2: `error`
    - pointer: `/implementations/0/checks/2`
    - lifecycle: `active`
    - execution: `not-run`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
- `"demo.flat.000002/decode"`:
  - entry: `/entries/4`
  - digest: `"sha256:bd277b3269e378b273d78970dbccdf64ee7e5e72295ad9ba18b4fa01edf76b96"`
  - matching: `definition-changed`
  - run 0: `other-definition`
  - run 1: `unsupported`
    - pointer: `/implementations/0/checks/1`
    - lifecycle: `active`
    - execution: `unsupported`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
    - cause: `null (the report records none)`
    - limit: `null (the report records none)`
    - undeclared_limit: `false`
    - support_conflict: `false`
  - run 2: `other-definition`
- `"demo.flat.000003/decode"`:
  - entry: `/entries/5`
  - digest: `"sha256:514d4c856bdf6216463b0db4f9474d86cd8fe3552861b03975255d0cf0b1b052"`
  - matching: `partial`
  - run 0: `fail`
    - pointer: `/implementations/0/checks/1`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `known`
  - run 1: `missing (case-changed)`
  - run 2: `error`
    - pointer: `/implementations/0/checks/3`
    - lifecycle: `active`
    - execution: `not-run`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
- `"demo.flat.000003/find-any"`:
  - entry: `/entries/6`
  - digest: `"sha256:baad7ead4b76c367940e9f33a8694fa02461f6e70b1d7b8198940a34f7b09c36"`
  - matching: `partial`
  - run 0: `missing (case-changed)`
  - run 1: `unsupported`
    - pointer: `/implementations/0/checks/2`
    - lifecycle: `active`
    - execution: `unsupported`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
    - cause: `null (the report records none)`
    - limit: `null (the report records none)`
    - undeclared_limit: `false`
    - support_conflict: `false`
  - run 2: `missing (case-changed)`
- `"demo.flat.000003/find-first"`:
  - entry: `/entries/7`
  - digest: `"sha256:baad7ead4b76c367940e9f33a8694fa02461f6e70b1d7b8198940a34f7b09c36"`
  - matching: `partial`
  - run 0: `missing (case-changed)`
  - run 1: `pass`
    - pointer: `/implementations/0/checks/3`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
  - run 2: `missing (case-changed)`
- `"demo.flat.000003/find-last"`:
  - entry: `/entries/8`
  - digest: `"sha256:baad7ead4b76c367940e9f33a8694fa02461f6e70b1d7b8198940a34f7b09c36"`
  - matching: `partial`
  - run 0: `missing (case-changed)`
  - run 1: `fail`
    - pointer: `/implementations/0/checks/4`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `known`
  - run 2: `missing (case-changed)`
- `"demo.flat.000004/find-any"`:
  - entry: `/entries/9`
  - digest: `"sha256:15e626659373fda4bfd79509b943c277afdc242ade26bacd7a3d706e904b65c3"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `unsupported`
    - pointer: `/implementations/0/checks/5`
    - lifecycle: `active`
    - execution: `unsupported`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
    - cause: `null (the report records none)`
    - limit: `null (the report records none)`
    - undeclared_limit: `false`
    - support_conflict: `false`
  - run 2: `missing (case-not-named)`
- `"demo.flat.000004/find-first"`:
  - entry: `/entries/10`
  - digest: `"sha256:15e626659373fda4bfd79509b943c277afdc242ade26bacd7a3d706e904b65c3"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `pass`
    - pointer: `/implementations/0/checks/6`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
  - run 2: `missing (case-not-named)`
- `"demo.flat.000004/find-last"`:
  - entry: `/entries/11`
  - digest: `"sha256:15e626659373fda4bfd79509b943c277afdc242ade26bacd7a3d706e904b65c3"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `fail`
    - pointer: `/implementations/0/checks/7`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `known`
  - run 2: `missing (case-not-named)`

## Run 0

- report:
  - path: `"report-2.json"`
  - schema: `urn:opentlv:probe:schema:report:2`
  - sha256: `"8aabc182ced6cb0d60928540aa6f6a1a03e2b96eb4127101478d3b471f0e7fc9"`
- CI result:
  - result: `mismatch`
  - exit_code: `3`
  - reasons: `unresolved-mismatch`
- known_defects_sha256: `"1a46d84aae9ad11bb0e20a3bbdb656721a06b78b871cd5512890de1ff8643216"`
- adapter:
  - name: `"stub-adapter"`
  - version: `"0"`
  - revision: `not recorded`
- implementation:
  - name: `"stub-implementation"`
  - version: `"0"`
  - revision: `not recorded`
- session:
  - status: `completed`
  - handshake_timeout_ms: `30000`
  - response_timeout_ms: `30000`
  - exit_timeout_ms: `10000`
  - record_limit: `4194304`
  - stderr_limit: `65536`
- probe version: `"0.1.0"`
- reproduction:
  - python: `"3.11.9"`
  - platform: `"linux"`
  - dependencies: `{"jsonschema": "4.26.0"}`
- selection:
  - cases: `["demo.flat.000002", "demo.flat.000003"]`
  - include_deprecated: `false`
  - checks: `2`
  - excluded: `[]`
- corpus:
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - files:
    - path: `"registry.json"`
    - sha256: `"af26b322a9388e198d5aa6b1860258f67c8691eba04833181416b91cfb7c9982"`
    - path: `"lifecycle.json"`
    - sha256: `"6843e897f40124b40e30ce4f9cffba87e9334bda33a6cb51a4f93af07d6a661f"`
  - defects: `[]`

## Run 1

- report:
  - path: `"report-3.json"`
  - schema: `urn:opentlv:probe:schema:report:3`
  - sha256: `"c2471887eb8c6be82c3d6f8c48d6d98810d09057d779d73fef84a2986d37fbaf"`
- CI result:
  - result: `success`
  - exit_code: `0`
  - reasons: `[]`
- known_defects_sha256: `"d0621cd2253cbd6675e4e5b5904f562406f5d8ac13561da29e3278c6924e805f"`
- adapter:
  - name: `"stub-adapter"`
  - version: `"0"`
  - revision: `not recorded`
- implementation:
  - name: `"stub-implementation"`
  - version: `"0"`
  - revision: `not recorded`
- session:
  - status: `completed`
  - handshake_timeout_ms: `30000`
  - response_timeout_ms: `30000`
  - exit_timeout_ms: `10000`
  - record_limit: `4194304`
  - stderr_limit: `65536`
- probe version: `"0.1.0"`
- reproduction:
  - python: `"3.11.9"`
  - platform: `"linux"`
  - dependencies: `{"jsonschema": "4.26.0"}`
- selection:
  - cases: `[]`
  - include_deprecated: `false`
  - checks: `8`
  - excluded: `[]`
- corpus:
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - files:
    - path: `"registry.json"`
    - sha256: `"4f93027f782279e1074a5dd575996f018da1af7021c3e8e45e7e2e21f2f9de45"`
    - path: `"lifecycle.json"`
    - sha256: `"3ac67c25dd41fb959db37176ad3cb682b6ba749c05d8c93cdb02184a7dea3017"`
  - defects: `[]`

## Run 2

- report:
  - path: `"report-1.json"`
  - schema: `urn:opentlv:probe:schema:report:1`
  - sha256: `"ecb86018b718f1ce430b33a91a437118383173e006a7ed92c29dac446598e755"`
- CI result:
  - result: `failure`
  - exit_code: `1`
  - reasons: `session-failed, execution-error, unresolved-mismatch`
- known_defects_sha256: `null (no declarations were applied)`
- adapter:
  - name: `"stub-adapter"`
  - version: `"0"`
  - revision: `not recorded`
- implementation:
  - name: `"stub-implementation"`
  - version: `"0"`
  - revision: `not recorded`
- session:
  - status: `terminated`
  - handshake_timeout_ms: `30000`
  - response_timeout_ms: `30000`
  - exit_timeout_ms: `10000`
  - record_limit: `4194304`
  - stderr_limit: `65536`
- probe version: `"0.1.0"`
- reproduction:
  - python: `"3.11.9"`
  - platform: `"linux"`
  - dependencies: `{"jsonschema": "4.26.0"}`
- selection:
  - cases: `["demo.flat.000001", "demo.flat.000002", "demo.flat.000003"]`
  - include_deprecated: `false`
  - checks: `4`
  - excluded: `[]`
- corpus:
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - files:
    - path: `"registry.json"`
    - sha256: `"af26b322a9388e198d5aa6b1860258f67c8691eba04833181416b91cfb7c9982"`
    - path: `"lifecycle.json"`
    - sha256: `"6843e897f40124b40e30ce4f9cffba87e9334bda33a6cb51a4f93af07d6a661f"`
  - defects: `[]`

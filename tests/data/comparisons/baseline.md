# Probe comparison

Derived from the comparison artifact of saved reports, which remain the evidence for every value. A comparison is neither a conformance verdict nor a CI result: runs can agree and all fail.

## Result

- schema: `urn:opentlv:probe:schema:comparison:1`
- probe version: `"VERSION"`
- mode: `baseline`
- result: `no-evidence`
- reasons:
  - `no-shared-judged-checks`
  - `session-incomplete`
  - `check-missing`
  - `execution-error`
  - `ci-differs`
- shared judged checks: `0`

## Coverage

### Runs

| run | name | version | revision | platform | report |
| --- | --- | --- | --- | --- | --- |
| `baseline` | `"stub-implementation"` | `"0"` | `not recorded` | `"linux"` | `"report-1.json"` |
| `candidate` | `"stub-implementation"` | `"0"` | `not recorded` | `"linux"` | `"report-2.json"` |

### Coverage of each run

| run | selected | common | definition_changed | definition_conflict | partial | judged | shared_judged | judged_not_by_all | judged_not_common |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | `4` | `2` | `0` | `0` | `2` | `1` | `0` | `0` | `1` |
| `candidate` | `2` | `2` | `0` | `0` | `0` | `2` | `0` | `2` | `0` |

### Counts of each report

| run | selected | attempted | judged | pass | fail | unsupported | not_applicable | error | undeclared_limit | support_conflict | known | unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | `4` | `2` | `1` | `0` | `1` | `0` | `0` | `3` | `0` | `0` | `not recorded` | `not recorded` |
| `candidate` | `2` | `2` | `2` | `0` | `2` | `0` | `0` | `0` | `0` | `0` | `1` | `1` |

## Totals

- entries: `4`
- shared_judged: `0`

### Number of entries

| compared | value | entries |
| --- | --- | --- |
| `matching` | `common` | `2` |
| `matching` | `definition_changed` | `0` |
| `matching` | `definition_conflict` | `0` |
| `matching` | `partial` | `2` |
| `support` | `same` | `0` |
| `support` | `different` | `0` |
| `support` | `undetermined` | `2` |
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
| `changes.change` | `regression` | `0` |
| `changes.change` | `improvement` | `0` |
| `changes.change` | `unchanged` | `0` |
| `changes.change` | `support_lost` | `0` |
| `changes.change` | `support_gained` | `0` |
| `changes.change` | `support_changed` | `0` |
| `changes.change` | `not_judged` | `0` |
| `changes.change` | `incomparable` | `4` |
| `changes.reason_match` | `more_specific` | `0` |
| `changes.reason_match` | `less_specific` | `0` |
| `changes.reason_match` | `changed` | `0` |
| `changes.disposition` | `now_known` | `0` |
| `changes.disposition` | `no_longer_known` | `0` |

## Changes

### Changes of the candidate

| check_id | change | cause | reason_match | disposition | baseline | candidate |
| --- | --- | --- | --- | --- | --- | --- |
| `"demo.flat.000001/first"` | `incomparable` | `check-missing` | `null` | `null` | `fail` | `missing (case-not-named)` |
| `"demo.flat.000001/sequence"` | `incomparable` | `check-missing` | `null` | `null` | `error` | `missing (case-not-named)` |
| `"demo.flat.000002/decode"` | `incomparable` | `execution-error` | `null` | `null` | `error` | `fail` |
| `"demo.flat.000003/decode"` | `incomparable` | `execution-error` | `null` | `null` | `error` | `fail` |

- cause null: `the entry is comparable`
- reason_match null and disposition null: `no change`

## Checks

### All checks

| check_id | matching | support | verdict | observation | reason_match | disposition | baseline | candidate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `"demo.flat.000001/first"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `fail` | `missing (case-not-named)` |
| `"demo.flat.000001/sequence"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `error` | `missing (case-not-named)` |
| `"demo.flat.000002/decode"` | `common` | `undetermined` | `not shared` | `not shared` | `not shared` | `not shared` | `error` | `fail` |
| `"demo.flat.000003/decode"` | `common` | `undetermined` | `not shared` | `not shared` | `not shared` | `not shared` | `error` | `fail` |

- not shared: `not every run judged the check with the same definition`
- support null: `the entry is not common`

## Differences and gaps

- `"demo.flat.000001/first"`:
  - entry: `/entries/0`
  - digest: `"sha256:cc2c70cc299189305ecb7573002baaf2a2e089a493c8900822bce5aeba66e701"`
  - matching: `partial`
  - baseline: `fail`
    - pointer: `/implementations/0/checks/0`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `unresolved`
  - candidate: `missing (case-not-named)`
- `"demo.flat.000001/sequence"`:
  - entry: `/entries/1`
  - digest: `"sha256:cc2c70cc299189305ecb7573002baaf2a2e089a493c8900822bce5aeba66e701"`
  - matching: `partial`
  - baseline: `error`
    - pointer: `/implementations/0/checks/1`
    - lifecycle: `active`
    - execution: `crashed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
  - candidate: `missing (case-not-named)`
- `"demo.flat.000002/decode"`:
  - entry: `/entries/2`
  - digest: `"sha256:b77219a903a830362f51a2ca74e29019cab5a478d96f6b02c6e149dfde92d0e4"`
  - matching: `common`
  - baseline: `error`
    - pointer: `/implementations/0/checks/2`
    - lifecycle: `active`
    - execution: `not-run`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
  - candidate: `fail`
    - pointer: `/implementations/0/checks/0`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `unresolved`
- `"demo.flat.000003/decode"`:
  - entry: `/entries/3`
  - digest: `"sha256:514d4c856bdf6216463b0db4f9474d86cd8fe3552861b03975255d0cf0b1b052"`
  - matching: `common`
  - baseline: `error`
    - pointer: `/implementations/0/checks/3`
    - lifecycle: `active`
    - execution: `not-run`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
  - candidate: `fail`
    - pointer: `/implementations/0/checks/1`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `known`

## Baseline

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

## Candidate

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

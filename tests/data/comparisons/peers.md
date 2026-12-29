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
  - `check-missing`
  - `execution-error`
  - `ci-differs`
- shared judged checks: `0`

## Coverage

### Runs

| run | name | version | revision | platform | report |
| --- | --- | --- | --- | --- | --- |
| `run 0` | `"<img src=x onerror=alert(1)> [link](https://example.com/) ![image](https://example.com/x.png)"` | `"0"` | `"\u0060 **bold** _em_ ~~no~~ \u0060\u0060 \u007c cell \u007c &lt; \\\u0060 \\\u007c"` | `"linux"` | `"report-special.json"` |
| `run 1` | `"stub-implementation"` | `"0"` | `not recorded` | `"linux"` | `"report-1.json"` |
| `run 2` | `"stub-implementation"` | `"0"` | `not recorded` | `"linux"` | `"report-2.json"` |

### Coverage of each run

| run | selected | common | definition_changed | definition_conflict | partial | judged | shared_judged | judged_not_by_all | judged_not_common |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `run 0` | `2` | `0` | `0` | `0` | `2` | `0` | `0` | `0` | `0` |
| `run 1` | `4` | `0` | `0` | `0` | `4` | `1` | `0` | `0` | `1` |
| `run 2` | `2` | `0` | `0` | `0` | `2` | `2` | `0` | `0` | `2` |

### Counts of each report

| run | selected | attempted | judged | pass | fail | unsupported | not_applicable | error | undeclared_limit | support_conflict | known | unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `run 0` | `2` | `0` | `0` | `0` | `0` | `1` | `1` | `0` | `0` | `0` | `0` | `0` |
| `run 1` | `4` | `2` | `1` | `0` | `1` | `0` | `0` | `3` | `0` | `0` | `0` | `1` |
| `run 2` | `2` | `2` | `2` | `0` | `2` | `0` | `0` | `0` | `0` | `0` | `1` | `1` |

## Totals

- entries: `6`
- shared_judged: `0`

### Number of entries

| compared | value | entries |
| --- | --- | --- |
| `matching` | `common` | `0` |
| `matching` | `definition_changed` | `0` |
| `matching` | `definition_conflict` | `0` |
| `matching` | `partial` | `6` |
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
| `"demo.flat.000001/first"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `fail` | `missing (case-not-named)` |
| `"demo.flat.000001/sequence"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `error` | `missing (case-not-named)` |
| `"demo.flat.000002/decode"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `error` | `fail` |
| `"demo.flat.000003/decode"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `missing (case-not-named)` | `error` | `fail` |
| `"demo.flat.000008/decode"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `not-applicable` | `missing (case-not-named)` | `missing (case-not-named)` |
| `"demo.flat.000009/decode"` | `partial` | `null` | `not shared` | `not shared` | `not shared` | `not shared` | `unsupported` | `missing (case-not-named)` | `missing (case-not-named)` |

- not shared: `not every run judged the check with the same definition`
- support null: `the entry is not common`

## Differences and gaps

- `"demo.flat.000001/first"`:
  - entry: `/entries/0`
  - digest: `"sha256:12b73dbbc4bc63d81681596d02aa380b648fc07cf3e36a1fa4571fe256209400"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `fail`
    - pointer: `/implementations/0/checks/0`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `unresolved`
  - run 2: `missing (case-not-named)`
- `"demo.flat.000001/sequence"`:
  - entry: `/entries/1`
  - digest: `"sha256:12b73dbbc4bc63d81681596d02aa380b648fc07cf3e36a1fa4571fe256209400"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `error`
    - pointer: `/implementations/0/checks/1`
    - lifecycle: `active`
    - execution: `crashed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
  - run 2: `missing (case-not-named)`
- `"demo.flat.000002/decode"`:
  - entry: `/entries/2`
  - digest: `"sha256:bd4adfcccbbc5e89da7964b60565ac12dd4e736ae5abe9f0edaa5480b400a84c"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `error`
    - pointer: `/implementations/0/checks/2`
    - lifecycle: `active`
    - execution: `not-run`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
  - run 2: `fail`
    - pointer: `/implementations/0/checks/0`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `unresolved`
- `"demo.flat.000003/decode"`:
  - entry: `/entries/3`
  - digest: `"sha256:9d816bdb3f3b9587227489061bc6cf20c649f6675387882c2d1b4fadeea74931"`
  - matching: `partial`
  - run 0: `missing (case-not-named)`
  - run 1: `error`
    - pointer: `/implementations/0/checks/3`
    - lifecycle: `active`
    - execution: `not-run`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
  - run 2: `fail`
    - pointer: `/implementations/0/checks/1`
    - lifecycle: `active`
    - execution: `completed`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `known`
- `"demo.flat.000008/decode"`:
  - entry: `/entries/4`
  - digest: `"sha256:647e2b7f9a0624bf8a34aa2ec7cfd8c59d222dedfb1738b00c0aadd969d6f9ad"`
  - matching: `partial`
  - run 0: `not-applicable`
    - pointer: `/implementations/0/checks/0`
    - lifecycle: `active`
    - execution: `not-applicable`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
  - run 1: `missing (case-not-named)`
  - run 2: `missing (case-not-named)`
- `"demo.flat.000009/decode"`:
  - entry: `/entries/5`
  - digest: `"sha256:d2a3455a61938fd5d74d4a8a167aa505848dc0fca6aea75593512e6dc9d6b517"`
  - matching: `partial`
  - run 0: `unsupported`
    - pointer: `/implementations/0/checks/1`
    - lifecycle: `active`
    - execution: `unsupported`
    - reason_match: `null (no observed rejection was compared with an expected rejection)`
    - disposition: `null (the check is not a finding)`
    - cause: `null (the report records none)`
    - limit: `null (the report records none)`
    - undeclared_limit: `false`
    - support_conflict: `false`
  - run 1: `missing (case-not-named)`
  - run 2: `missing (case-not-named)`

## Run 0

- report:
  - path: `"report-special.json"`
  - schema: `urn:opentlv:probe:schema:report:5`
  - sha256: `"8559bbfc64cc2e2d6ae10133d363f4699cbbfc327fbfd88d23bf23422c9563a9"`
- CI result:
  - result: `failure`
  - exit_code: `1`
  - reasons: `no-judged-checks`
- known_defects_sha256: `null (no declarations were applied)`
- adapter:
  - name: `"stub-adapter"`
  - version: `"0"`
  - revision: `not recorded`
- implementation:
  - name: `"<img src=x onerror=alert(1)> [link](https://example.com/) ![image](https://example.com/x.png)"`
  - version: `"0"`
  - revision: `"\u0060 **bold** _em_ ~~no~~ \u0060\u0060 \u007c cell \u007c &lt; \\\u0060 \\\u007c"`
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
  - requests: `[]`
  - cases: `["demo.flat.000008", "demo.flat.000009", "demo.flat.000010"]`
  - include_deprecated: `false`
  - checks: `2`
  - excluded:
    - `"demo.flat.000010"`: `deprecated, "a \u007c b \\\u007c c \u0060\u007c d \u007c\u0060"`
- corpus:
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - snapshot: `{"commit": null, "release": null, "sha256": "82c029fad5e61ed23a507ee1064d6e55ac35878d7ca90674461bddfefd9aa885"}`
  - files:
    - path: `"demo/cases/demo.flat.000001.json"`
    - sha256: `"eedf4ae977a5c6bbd7e876f6f8da178532723504c0715d1f3071145babe2c537"`
    - path: `"demo/cases/demo.flat.000002.json"`
    - sha256: `"2c37f5f7b9f9cf17fe26c5617e1c759349ff233bd2bd47a25f478e3794d3fca1"`
    - path: `"demo/cases/demo.flat.000003.json"`
    - sha256: `"0c47d50cbe1013b0b296103351b1522903e619dd0c9091e2c9cca0d77af96171"`
    - path: `"demo/cases/demo.flat.000004.json"`
    - sha256: `"e45520603a2dd0f098e455fb43ab387f890c512008f1bbc56f8907b09fdd6fbf"`
    - path: `"demo/cases/demo.flat.000005.json"`
    - sha256: `"67a85f533e5e6699c20732902cff8ef6ff25aff504d575275c7e2d1caf3b95df"`
    - path: `"demo/cases/demo.flat.000006.json"`
    - sha256: `"ebb560efdb404a3bc11e4436bf4f45621293360363ed6c707e1d0591272bd67a"`
    - path: `"demo/cases/demo.flat.000007.json"`
    - sha256: `"6a3e128acbb1bdae4fb1721fba09f382d7724615a86e3ed702ebbf58ef6acbf7"`
    - path: `"demo/cases/demo.flat.000008.json"`
    - sha256: `"5ae7a287c92bdaf7c60b2825a250d5f4eeac094420748feffaa1f2fcaab2f188"`
    - path: `"demo/cases/demo.flat.000009.json"`
    - sha256: `"fa9252f9ecccc0e6bf88e813c7aa0e056d0a8e6b826143f6020e1886e28efde2"`
    - path: `"demo/cases/demo.flat.000010.json"`
    - sha256: `"f502e5c82590855e07ff3314c8e4b2311b145095718296b98d1ba9e29a4cf871"`
    - path: `"demo/cases/demo.flat.000011.json"`
    - sha256: `"65bd0f75f355730b82f959c3d8c5d99de3885893c476ce098f922159fdf76668"`
    - path: `"examples/cases/example.case.000001.json"`
    - sha256: `"26b5df55fc4b7fab7bcc82a7684a5abba10487ff85a420c30cf9abe4f659ad47"`
    - path: `"examples/cases/example.case.000002.json"`
    - sha256: `"d50e5993eb144556200114e8be02b0dd8ceb9d7d6889d4377aeb2c6e057f2b90"`
    - path: `"examples/cases/example.case.000003.json"`
    - sha256: `"dd0b9ee4ec8d1886feb3bf320ff70b4e1ca83bc54a1d67140e5cd13d8d114afd"`
    - path: `"examples/lifecycle.json"`
    - sha256: `"d11266d06d9570d8849810a2662ff7c94192624aaa4e4d299fbb4cd29c92b883"`
    - path: `"lifecycle.json"`
    - sha256: `"f2d6b20b10d39a8689d61fb6f75f2e27b8a86205330f8256648c01b06d1cc810"`
    - path: `"registry.json"`
    - sha256: `"a32f35b2e2620a82b94e21495b12de4f7df650e0bddbdf831feb9c0d3ae5acbd"`
    - path: `"schemas/case.schema.json"`
    - sha256: `"d6f7db3aa07e2b153b29f5e7142a8add31db6ac8a9a281e6f6934d1d5c8960a2"`
    - path: `"schemas/demo.schema.json"`
    - sha256: `"7a96eb01d0440e8d00af49bebe4dd191503fe970db57ff1fc54685d9e80fc9a8"`
    - path: `"schemas/fixed.schema.json"`
    - sha256: `"c39a678cfdfb9c719a6040719d752eecbf5888e1acf2d61f39525133e1c7ab96"`
    - path: `"schemas/lifecycle.schema.json"`
    - sha256: `"95ed3a7edfbf9b9272013ebce7416bb15c89374c89ce3ebe738cb71d169006a8"`
    - path: `"schemas/registry.schema.json"`
    - sha256: `"259cc96d839941595005f1042e2e28178d8d5e781944a5e5abc9aedb728a5625"`
  - defects: `[]`

## Run 1

- report:
  - path: `"report-1.json"`
  - schema: `urn:opentlv:probe:schema:report:5`
  - sha256: `"0ffcbd488ac2f4317deca21d5c8cfbdaf727d86fa1b84f0be51310c5d173cc8d"`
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
  - requests: `[]`
  - cases: `["demo.flat.000001", "demo.flat.000002", "demo.flat.000003"]`
  - include_deprecated: `false`
  - checks: `4`
  - excluded: `[]`
- corpus:
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - snapshot: `{"commit": null, "release": null, "sha256": "82c029fad5e61ed23a507ee1064d6e55ac35878d7ca90674461bddfefd9aa885"}`
  - files:
    - path: `"demo/cases/demo.flat.000001.json"`
    - sha256: `"eedf4ae977a5c6bbd7e876f6f8da178532723504c0715d1f3071145babe2c537"`
    - path: `"demo/cases/demo.flat.000002.json"`
    - sha256: `"2c37f5f7b9f9cf17fe26c5617e1c759349ff233bd2bd47a25f478e3794d3fca1"`
    - path: `"demo/cases/demo.flat.000003.json"`
    - sha256: `"0c47d50cbe1013b0b296103351b1522903e619dd0c9091e2c9cca0d77af96171"`
    - path: `"demo/cases/demo.flat.000004.json"`
    - sha256: `"e45520603a2dd0f098e455fb43ab387f890c512008f1bbc56f8907b09fdd6fbf"`
    - path: `"demo/cases/demo.flat.000005.json"`
    - sha256: `"67a85f533e5e6699c20732902cff8ef6ff25aff504d575275c7e2d1caf3b95df"`
    - path: `"demo/cases/demo.flat.000006.json"`
    - sha256: `"ebb560efdb404a3bc11e4436bf4f45621293360363ed6c707e1d0591272bd67a"`
    - path: `"demo/cases/demo.flat.000007.json"`
    - sha256: `"6a3e128acbb1bdae4fb1721fba09f382d7724615a86e3ed702ebbf58ef6acbf7"`
    - path: `"demo/cases/demo.flat.000008.json"`
    - sha256: `"5ae7a287c92bdaf7c60b2825a250d5f4eeac094420748feffaa1f2fcaab2f188"`
    - path: `"demo/cases/demo.flat.000009.json"`
    - sha256: `"fa9252f9ecccc0e6bf88e813c7aa0e056d0a8e6b826143f6020e1886e28efde2"`
    - path: `"demo/cases/demo.flat.000010.json"`
    - sha256: `"f502e5c82590855e07ff3314c8e4b2311b145095718296b98d1ba9e29a4cf871"`
    - path: `"demo/cases/demo.flat.000011.json"`
    - sha256: `"65bd0f75f355730b82f959c3d8c5d99de3885893c476ce098f922159fdf76668"`
    - path: `"examples/cases/example.case.000001.json"`
    - sha256: `"26b5df55fc4b7fab7bcc82a7684a5abba10487ff85a420c30cf9abe4f659ad47"`
    - path: `"examples/cases/example.case.000002.json"`
    - sha256: `"d50e5993eb144556200114e8be02b0dd8ceb9d7d6889d4377aeb2c6e057f2b90"`
    - path: `"examples/cases/example.case.000003.json"`
    - sha256: `"dd0b9ee4ec8d1886feb3bf320ff70b4e1ca83bc54a1d67140e5cd13d8d114afd"`
    - path: `"examples/lifecycle.json"`
    - sha256: `"d11266d06d9570d8849810a2662ff7c94192624aaa4e4d299fbb4cd29c92b883"`
    - path: `"lifecycle.json"`
    - sha256: `"f2d6b20b10d39a8689d61fb6f75f2e27b8a86205330f8256648c01b06d1cc810"`
    - path: `"registry.json"`
    - sha256: `"a32f35b2e2620a82b94e21495b12de4f7df650e0bddbdf831feb9c0d3ae5acbd"`
    - path: `"schemas/case.schema.json"`
    - sha256: `"d6f7db3aa07e2b153b29f5e7142a8add31db6ac8a9a281e6f6934d1d5c8960a2"`
    - path: `"schemas/demo.schema.json"`
    - sha256: `"7a96eb01d0440e8d00af49bebe4dd191503fe970db57ff1fc54685d9e80fc9a8"`
    - path: `"schemas/fixed.schema.json"`
    - sha256: `"c39a678cfdfb9c719a6040719d752eecbf5888e1acf2d61f39525133e1c7ab96"`
    - path: `"schemas/lifecycle.schema.json"`
    - sha256: `"95ed3a7edfbf9b9272013ebce7416bb15c89374c89ce3ebe738cb71d169006a8"`
    - path: `"schemas/registry.schema.json"`
    - sha256: `"259cc96d839941595005f1042e2e28178d8d5e781944a5e5abc9aedb728a5625"`
  - defects: `[]`

## Run 2

- report:
  - path: `"report-2.json"`
  - schema: `urn:opentlv:probe:schema:report:5`
  - sha256: `"ab4db3ca5dfdecb9c46b35964b70a5946c5dbe08ff636b2102cbc75bca7edbcb"`
- CI result:
  - result: `mismatch`
  - exit_code: `3`
  - reasons: `unresolved-mismatch`
- known_defects_sha256: `"da0463993d6b1312610fb5259c31d8e70b2917b8bde28fb932feb82c5a441037"`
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
  - requests: `[]`
  - cases: `["demo.flat.000002", "demo.flat.000003"]`
  - include_deprecated: `false`
  - checks: `2`
  - excluded: `[]`
- corpus:
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - snapshot: `{"commit": null, "release": null, "sha256": "82c029fad5e61ed23a507ee1064d6e55ac35878d7ca90674461bddfefd9aa885"}`
  - files:
    - path: `"demo/cases/demo.flat.000001.json"`
    - sha256: `"eedf4ae977a5c6bbd7e876f6f8da178532723504c0715d1f3071145babe2c537"`
    - path: `"demo/cases/demo.flat.000002.json"`
    - sha256: `"2c37f5f7b9f9cf17fe26c5617e1c759349ff233bd2bd47a25f478e3794d3fca1"`
    - path: `"demo/cases/demo.flat.000003.json"`
    - sha256: `"0c47d50cbe1013b0b296103351b1522903e619dd0c9091e2c9cca0d77af96171"`
    - path: `"demo/cases/demo.flat.000004.json"`
    - sha256: `"e45520603a2dd0f098e455fb43ab387f890c512008f1bbc56f8907b09fdd6fbf"`
    - path: `"demo/cases/demo.flat.000005.json"`
    - sha256: `"67a85f533e5e6699c20732902cff8ef6ff25aff504d575275c7e2d1caf3b95df"`
    - path: `"demo/cases/demo.flat.000006.json"`
    - sha256: `"ebb560efdb404a3bc11e4436bf4f45621293360363ed6c707e1d0591272bd67a"`
    - path: `"demo/cases/demo.flat.000007.json"`
    - sha256: `"6a3e128acbb1bdae4fb1721fba09f382d7724615a86e3ed702ebbf58ef6acbf7"`
    - path: `"demo/cases/demo.flat.000008.json"`
    - sha256: `"5ae7a287c92bdaf7c60b2825a250d5f4eeac094420748feffaa1f2fcaab2f188"`
    - path: `"demo/cases/demo.flat.000009.json"`
    - sha256: `"fa9252f9ecccc0e6bf88e813c7aa0e056d0a8e6b826143f6020e1886e28efde2"`
    - path: `"demo/cases/demo.flat.000010.json"`
    - sha256: `"f502e5c82590855e07ff3314c8e4b2311b145095718296b98d1ba9e29a4cf871"`
    - path: `"demo/cases/demo.flat.000011.json"`
    - sha256: `"65bd0f75f355730b82f959c3d8c5d99de3885893c476ce098f922159fdf76668"`
    - path: `"examples/cases/example.case.000001.json"`
    - sha256: `"26b5df55fc4b7fab7bcc82a7684a5abba10487ff85a420c30cf9abe4f659ad47"`
    - path: `"examples/cases/example.case.000002.json"`
    - sha256: `"d50e5993eb144556200114e8be02b0dd8ceb9d7d6889d4377aeb2c6e057f2b90"`
    - path: `"examples/cases/example.case.000003.json"`
    - sha256: `"dd0b9ee4ec8d1886feb3bf320ff70b4e1ca83bc54a1d67140e5cd13d8d114afd"`
    - path: `"examples/lifecycle.json"`
    - sha256: `"d11266d06d9570d8849810a2662ff7c94192624aaa4e4d299fbb4cd29c92b883"`
    - path: `"lifecycle.json"`
    - sha256: `"f2d6b20b10d39a8689d61fb6f75f2e27b8a86205330f8256648c01b06d1cc810"`
    - path: `"registry.json"`
    - sha256: `"a32f35b2e2620a82b94e21495b12de4f7df650e0bddbdf831feb9c0d3ae5acbd"`
    - path: `"schemas/case.schema.json"`
    - sha256: `"d6f7db3aa07e2b153b29f5e7142a8add31db6ac8a9a281e6f6934d1d5c8960a2"`
    - path: `"schemas/demo.schema.json"`
    - sha256: `"7a96eb01d0440e8d00af49bebe4dd191503fe970db57ff1fc54685d9e80fc9a8"`
    - path: `"schemas/fixed.schema.json"`
    - sha256: `"c39a678cfdfb9c719a6040719d752eecbf5888e1acf2d61f39525133e1c7ab96"`
    - path: `"schemas/lifecycle.schema.json"`
    - sha256: `"95ed3a7edfbf9b9272013ebce7416bb15c89374c89ce3ebe738cb71d169006a8"`
    - path: `"schemas/registry.schema.json"`
    - sha256: `"259cc96d839941595005f1042e2e28178d8d5e781944a5e5abc9aedb728a5625"`
  - defects: `[]`

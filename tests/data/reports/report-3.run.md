# Probe report

Derived from a saved report, which remains the evidence for every value.

## Source

- schema: `urn:opentlv:probe:schema:report:5`
- size: `22530 bytes`
- sha256: `"d6da80f47f91101ab10ee032f96b2f8692c4e3954a41b2970e2c268aa3aec8e4"`

## CI result

- result: `mismatch`
- exit_code: `3`
- reasons:
  - `unresolved-mismatch`:
    - `/implementations/0/checks/7/disposition`
- known findings:
  - `/implementations/0/checks/4`: `"demo.flat.000003/find-last", verdict fail, disposition known, declaration 0`

## Run

- probe version: `"0.1.0"`
- reproduction:
  - command: `["opentlv-probe", "run", "--corpus", "/data/corpus", "--report", "/data/run/report.json", "--known-defects", "/data/run/known-defects.json", "--", "python3", "-I", "stub_adapter.py", "ok", "handshake=/data/run/handshake.json", "responses=/data/run/responses.json"]`
  - python: `"3.11.9"`
  - platform: `"linux"`
  - dependencies: `{"jsonschema": "4.26.0"}`
- corpus:
  - path: `"/data/corpus"`
  - root: `"/data/corpus"`
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - snapshot: `{"commit": null, "release": null, "sha256": "9a931c15b6c10dca9fdc687330d33873e4d81b6b28a600b426ea830932cbcf8a"}`
  - files:
    - path: `"demo/cases/demo.flat.000001.json"`
    - sha256: `"9d56fa596336f7031b1c470effe9d487dcf8416cfb33208beb86c6d0052b095d"`
    - path: `"demo/cases/demo.flat.000002.json"`
    - sha256: `"47c4f1f49d82127566f64fbb0688effce32a49226526c7e2cba095564a5b6d3e"`
    - path: `"examples/cases/example.case.000001.json"`
    - sha256: `"26b5df55fc4b7fab7bcc82a7684a5abba10487ff85a420c30cf9abe4f659ad47"`
    - path: `"examples/cases/example.case.000002.json"`
    - sha256: `"d50e5993eb144556200114e8be02b0dd8ceb9d7d6889d4377aeb2c6e057f2b90"`
    - path: `"examples/cases/example.case.000003.json"`
    - sha256: `"dd0b9ee4ec8d1886feb3bf320ff70b4e1ca83bc54a1d67140e5cd13d8d114afd"`
    - path: `"examples/lifecycle.json"`
    - sha256: `"d11266d06d9570d8849810a2662ff7c94192624aaa4e4d299fbb4cd29c92b883"`
    - path: `"lifecycle.json"`
    - sha256: `"9522f07c8d087f5ca28d98b7a528c8f0591f2cc0c6db4912a3ad3c8d45924d74"`
    - path: `"registry.json"`
    - sha256: `"778cb58771607dc725a536e64f54c05e501835d421ec0c0243005031c5571cc6"`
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
    - path: `"schemas/search.schema.json"`
    - sha256: `"55351db0844d7938238a56b182c8bdaf67fd8ad10ad7887b7259e85eb26d6785"`
    - path: `"search/cases/demo.flat.000003.json"`
    - sha256: `"11ddb28cffb385ef48af2d8dc488047508ab7f3063ec3af5b208cdd352d85ff4"`
    - path: `"search/cases/demo.flat.000004.json"`
    - sha256: `"1bdccf5f058824deb3fba178bea0ff84d605f1e972e7513715b6c4214eace8b4"`
  - defects: `[]`

## Selection

- requests: `[]`
- cases: `[]`
- include_deprecated: `false`
- checks: `8`
- excluded: `[]`

## Declarations

- path: `"/data/run/known-defects.json"`
- schema: `urn:opentlv:probe:schema:known-defects:2`
- sha256: `"c819f4a446d28e39a25bd6482b9bf62c5fef0bd5cf0e4455c77fe841a309ff03"`
- declarations:
  - declaration 0:
    - finding: `"EX-1"`
    - implementation:
      - name: `"stub-implementation"`
      - version: `"0"`
      - revision: `not recorded`
    - check_id: `"demo.flat.000003/find-last"`
    - digest: `"sha256:580f9e1bf2977e26fe5885984a9784d8e7cf599a18393dc779adfbd248164266"`
    - observation: `{"elements": [{"tag": "01", "value": ""}], "outcome": "accept"}`
    - review:
      - status: `reviewed`
      - reviewers: `["run-reviewer"]`
      - date: `"2026-12-16"`
    - required: `true`

## Session 0

- adapter:
  - name: `"stub-adapter"`
  - version: `"0"`
  - revision: `not recorded`
- implementation:
  - name: `"stub-implementation"`
  - version: `"0"`
  - revision: `not recorded`
- command:
  - program: `"python3"`
  - arguments: `["-I", "stub_adapter.py", "ok", "handshake=/data/run/handshake.json", "responses=/data/run/responses.json"]`
  - environment: `inherited`
  - working_directory: `null (the working directory of Probe)`
- protocol:
  - offered: `[2]`
  - selected: `2`
  - handshake: `{"adapter": {"name": "stub-adapter", "version": "0"}, "implementation": {"name": "stub-implementation", "version": "0"}, "limits": {"complete": false, "known": [{"description": "Values up to 255 octets", "id": "value-length"}]}, "standards": [{"capabilities": [], "configurations": true, "ref": "urn:opentlv:corpus:standard:search", "request": {"operation": "find", "strictness": "strict", "view": "first"}, "rules": "flat"}, {"capabilities": [], "configurations": true, "ref": "urn:opentlv:corpus:standard:search", "request": {"operation": "find", "strictness": "strict", "view": "last"}, "rules": "flat"}], "type": "handshake", "version": 2}`
- containment: `process-group`
- controls:
  - handshake_timeout_ms: `30000`
  - response_timeout_ms: `30000`
  - exit_timeout_ms: `10000`
  - record_limit: `4194304`
  - stderr_limit: `65536`
- status: `completed`
- exit_status: `0`
- terminated: `false`
- counts:
  - selected: `8`
  - attempted: `4`
  - judged: `4`
  - pass: `2`
  - fail: `2`
  - unsupported: `4`
  - not_applicable: `0`
  - error: `0`
  - undeclared_limit: `0`
  - support_conflict: `0`
  - known: `1`
  - unresolved: `1`
- declarations:
  - declaration 0: `outcome matched, cause null (the declaration is not stale)`

### Groups

| ref | rules | operation | strictness | view | selected | attempted | judged | pass | fail | unsupported | not_applicable | error | undeclared_limit | support_conflict | known | unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `"urn:opentlv:corpus:standard:demo"` | `"flat"` | `"decode"` | `"strict"` | `"sequence"` | `2` | `0` | `0` | `0` | `0` | `2` | `0` | `0` | `0` | `0` | `0` | `0` |
| `"urn:opentlv:corpus:standard:search"` | `"flat"` | `"find"` | `"strict"` | `"any"` | `2` | `0` | `0` | `0` | `0` | `2` | `0` | `0` | `0` | `0` | `0` | `0` |
| `"urn:opentlv:corpus:standard:search"` | `"flat"` | `"find"` | `"strict"` | `"first"` | `2` | `2` | `2` | `2` | `0` | `0` | `0` | `0` | `0` | `0` | `0` | `0` |
| `"urn:opentlv:corpus:standard:search"` | `"flat"` | `"find"` | `"strict"` | `"last"` | `2` | `2` | `2` | `0` | `2` | `0` | `0` | `0` | `0` | `0` | `1` | `1` |

### Not_judged

| ref | rules | operation | strictness | view |
| --- | --- | --- | --- | --- |
| `"urn:opentlv:corpus:standard:demo"` | `"flat"` | `"decode"` | `"strict"` | `"sequence"` |
| `"urn:opentlv:corpus:standard:search"` | `"flat"` | `"find"` | `"strict"` | `"any"` |

### Checks

| check_id | execution | verdict | reason_match | disposition | declaration |
| --- | --- | --- | --- | --- | --- |
| `"demo.flat.000001/decode"` | `unsupported` | `unsupported` | `null` | `null` | `null` |
| `"demo.flat.000002/decode"` | `unsupported` | `unsupported` | `null` | `null` | `null` |
| `"demo.flat.000003/find-any"` | `unsupported` | `unsupported` | `null` | `null` | `null` |
| `"demo.flat.000003/find-first"` | `completed` | `pass` | `null` | `null` | `null` |
| `"demo.flat.000003/find-last"` | `completed` | `fail` | `null` | `known` | `0` |
| `"demo.flat.000004/find-any"` | `unsupported` | `unsupported` | `null` | `null` | `null` |
| `"demo.flat.000004/find-first"` | `completed` | `pass` | `null` | `null` | `null` |
| `"demo.flat.000004/find-last"` | `completed` | `fail` | `null` | `unresolved` | `null` |

- reason_match null: `no observed rejection was compared with an expected rejection`
- disposition null: `the check is not a finding`
- declaration null: `no declaration is in scope`

### Checks not judged

| check_id | execution | support | response.cause | response.limit |
| --- | --- | --- | --- | --- |
| `"demo.flat.000001/decode"` | `unsupported` | `unsupported` | `not recorded` | `not recorded` |
| `"demo.flat.000002/decode"` | `unsupported` | `unsupported` | `not recorded` | `not recorded` |
| `"demo.flat.000003/find-any"` | `unsupported` | `unsupported` | `not recorded` | `not recorded` |
| `"demo.flat.000004/find-any"` | `unsupported` | `unsupported` | `not recorded` | `not recorded` |

## Diagnostics (never affect a result)

- session 0:
  - detail: `""`
  - stderr:
    - size: `0`
    - truncated: `false`
    - text: `""`

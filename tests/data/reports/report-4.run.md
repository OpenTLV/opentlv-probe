# Probe report

Derived from a saved report, which remains the evidence for every value.

## Source

- schema: `urn:opentlv:probe:schema:report:6`
- size: `11460 bytes`
- sha256: `"5c6bc44515136ef5f063c17404b74e9caacc76b803d07f95637c7d1ef749ba35"`

## CI result

- result: `failure`
- exit_code: `1`
- reasons:
  - `session-failed`:
    - `/implementations/0/sessions/0/status`
  - `execution-error`:
    - `/implementations/0/checks/1/verdict`
- known findings: `[]`

## Run

- probe version: `"0.1.0"`
- reproduction:
  - command: `null (the Python API built the report)`
  - python: `"3.11.9"`
  - platform: `"linux"`
  - dependencies: `{"jsonschema": "4.26.0"}`
- corpus:
  - path: `"/data/corpus"`
  - root: `"/data/corpus"`
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - snapshot: `{"commit": null, "release": null, "sha256": "c4e1f38cb1432deb8d43290101cbd315534fe24e0a47a81d3374661996e81537"}`
  - files:
    - path: `"demo/cases/demo.flat.000001.json"`
    - sha256: `"9d56fa596336f7031b1c470effe9d487dcf8416cfb33208beb86c6d0052b095d"`
    - path: `"demo/cases/demo.flat.000002.json"`
    - sha256: `"47c4f1f49d82127566f64fbb0688effce32a49226526c7e2cba095564a5b6d3e"`
    - path: `"demo/cases/demo.flat.000003.json"`
    - sha256: `"6327121ffec9736b6ef1781a431b56c48a5bb90977593b877e8ce8d9bdc1ff08"`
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
    - sha256: `"cf495fc9f504f42dbf285f1a8cb460cbd0ad28c655d57bec6eb394469b3f37e0"`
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

## Selection

- requests: `[]`
- cases: `[]`
- include_deprecated: `false`
- checks: `3`
- excluded: `[]`

## Declarations: null (no known-defect document was given)

## Execution 0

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
  - arguments: `["-I", "stub_adapter.py", "ok", "handshake=/data/run/handshake.json", "record=/data/run/stdin.jsonl", "sessions=/data/run/sessions.json"]`
  - environment: `inherited`
  - working_directory: `null (the working directory of Probe)`
- isolation:
  - mode: `none`
  - restart_budget: `1`
  - restarts_used: `1`
  - stop reason: `finished`
- protocol:
  - offered: `[2]`
  - selected: `2`
  - handshake: `{"adapter": {"name": "stub-adapter", "version": "0"}, "implementation": {"name": "stub-implementation", "version": "0"}, "limits": {"complete": false, "known": [{"description": "Values up to 255 octets", "id": "value-length"}]}, "standards": [{"capabilities": [], "configurations": true, "ref": "urn:opentlv:corpus:standard:demo", "request": {"operation": "decode", "strictness": "strict", "view": "sequence"}, "rules": "flat"}], "type": "handshake", "version": 2}`
- containment: `process-group`
- controls:
  - handshake_timeout_ms: `30000`
  - response_timeout_ms: `30000`
  - exit_timeout_ms: `30000`
  - record_limit: `4194304`
  - stderr_limit: `65536`
  - cpu_time:
    - state: `enforced`
    - required: `true`
    - requested_ms: `10000`
    - effective_ms: `10000`
    - scope: `process`
    - mechanism: `rlimit-cpu`
    - detail: `""`
  - memory: `null (no limit was requested)`
- sessions:
  - session 0:
    - status: `terminated`
    - start: `initial`
    - handshake: `reference`
    - changed_handshake: `null (the handshake is not changed)`
    - requests: `2`
    - exit_status: `70`
    - terminated: `false`
    - cleanup: `confirmed`
    - limit_events: `[]`
  - session 1:
    - status: `completed`
    - start: `restart`
    - handshake: `equal`
    - changed_handshake: `null (the handshake is not changed)`
    - requests: `1`
    - exit_status: `0`
    - terminated: `false`
    - cleanup: `confirmed`
    - limit_events: `[]`
- counts:
  - selected: `3`
  - attempted: `3`
  - not_run: `0`
  - judged: `2`
  - pass: `2`
  - fail: `0`
  - unsupported: `0`
  - not_applicable: `0`
  - error: `1`
  - undeclared_limit: `0`
  - support_conflict: `0`
  - known: `0`
  - unresolved: `0`
- declarations: `[]`

### Groups

| ref | rules | operation | strictness | view | selected | attempted | not_run | judged | pass | fail | unsupported | not_applicable | error | undeclared_limit | support_conflict | known | unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `"urn:opentlv:corpus:standard:demo"` | `"flat"` | `"decode"` | `"strict"` | `"sequence"` | `3` | `3` | `0` | `2` | `2` | `0` | `0` | `0` | `1` | `0` | `0` | `0` | `0` |

- not_judged: `[]`

### Checks

| check_id | execution | verdict | session | reason_match | disposition | declaration |
| --- | --- | --- | --- | --- | --- | --- |
| `"demo.flat.000001/decode"` | `completed` | `pass` | `0` | `null` | `null` | `null` |
| `"demo.flat.000002/decode"` | `crashed` | `error` | `0` | `null` | `null` | `null` |
| `"demo.flat.000003/decode"` | `completed` | `pass` | `1` | `null` | `null` | `null` |

- reason_match null: `no observed rejection was compared with an expected rejection`
- disposition null: `the check is not a finding`
- declaration null: `no declaration is in scope`

### Checks not judged

| check_id | execution | support | response.cause | response.limit |
| --- | --- | --- | --- | --- |
| `"demo.flat.000002/decode"` | `crashed` | `applicable` | `not recorded` | `not recorded` |

## Diagnostics (never affect a result)

- execution 0:
  - stop detail: `""`
  - session 0:
    - detail: `"request 2 ended in crashed: the adapter closed standard output and exited with status 70"`
    - stderr:
      - size: `66`
      - truncated: `false`
      - text: `"Traceback (most recent call last):\r\nstub-adapter: internal error\r\n"`
  - session 1:
    - detail: `""`
    - stderr:
      - size: `0`
      - truncated: `false`
      - text: `""`

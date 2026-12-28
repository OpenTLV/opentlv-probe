# Probe report

Derived from a saved report, which remains the evidence for every value.

## Source

- schema: `urn:opentlv:probe:schema:report:1`
- size: `9565 bytes`
- sha256: `"ecb86018b718f1ce430b33a91a437118383173e006a7ed92c29dac446598e755"`

## CI result

- result: `failure`
- exit_code: `1`
- reasons:
  - `session-failed`:
    - `/implementations/0/session/status`
  - `execution-error`:
    - `/implementations/0/checks/1/verdict`
    - `/implementations/0/checks/2/verdict`
    - `/implementations/0/checks/3/verdict`
  - `unresolved-mismatch`:
    - `/implementations/0/checks/0/disposition`
- known findings: `not recorded`

## Run

- probe version: `"0.1.0"`
- reproduction:
  - command: `["opentlv-probe", "run", "--corpus", "/data/corpus", "--report", "/data/run/report.json", "--case", "demo.flat.000001", "--case", "demo.flat.000002", "--case", "demo.flat.000003", "--", "python3", "-I", "stub_adapter.py", "crash", "handshake=/data/run/handshake.json", "responses=/data/run/responses.json", "record=/data/run/stdin.jsonl", "after=1"]`
  - python: `"3.11.9"`
  - platform: `"linux"`
  - dependencies: `{"jsonschema": "4.26.0"}`
- corpus:
  - path: `"/data/corpus"`
  - root: `"/data/corpus"`
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - files:
    - path: `"registry.json"`
    - sha256: `"af26b322a9388e198d5aa6b1860258f67c8691eba04833181416b91cfb7c9982"`
    - path: `"lifecycle.json"`
    - sha256: `"6843e897f40124b40e30ce4f9cffba87e9334bda33a6cb51a4f93af07d6a661f"`
  - defects: `[]`

## Selection

- cases: `["demo.flat.000001", "demo.flat.000002", "demo.flat.000003"]`
- include_deprecated: `false`
- checks: `4`
- excluded: `[]`

## Declarations: not recorded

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
  - arguments: `["-I", "stub_adapter.py", "crash", "handshake=/data/run/handshake.json", "responses=/data/run/responses.json", "record=/data/run/stdin.jsonl", "after=1"]`
  - environment: `inherited`
  - working_directory: `null (the working directory of Probe)`
- protocol:
  - offered: `[1]`
  - selected: `1`
  - handshake: `{"adapter": {"name": "stub-adapter", "version": "0"}, "implementation": {"name": "stub-implementation", "version": "0"}, "limits": {"complete": false, "known": [{"description": "Values up to 255 octets", "id": "value-length"}]}, "standards": [{"capabilities": [], "configurations": {"properties": {"mode": {"const": "plain"}}}, "ref": "urn:opentlv:corpus:standard:demo:1", "requests": [{"operation": "decode", "strictness": "strict", "view": "sequence"}, {"operation": "decode", "strictness": "strict", "view": "first"}], "rules": ["flat"]}], "type": "handshake", "version": 1}`
- containment: `process-group`
- controls:
  - handshake_timeout_ms: `30000`
  - response_timeout_ms: `30000`
  - exit_timeout_ms: `10000`
  - record_limit: `4194304`
  - stderr_limit: `65536`
- status: `terminated`
- exit_status: `70`
- terminated: `false`
- counts:
  - selected: `4`
  - attempted: `2`
  - judged: `1`
  - pass: `0`
  - fail: `1`
  - unsupported: `0`
  - not_applicable: `0`
  - error: `3`
  - undeclared_limit: `0`
  - support_conflict: `0`
  - known: `not recorded`
  - unresolved: `not recorded`
- declarations: `not recorded`
- groups: `not recorded`
- not_judged: `not recorded`

### Checks

| check_id | execution | verdict | reason_match | disposition |
| --- | --- | --- | --- | --- |
| `"demo.flat.000001/first"` | `completed` | `fail` | `null` | `unresolved` |
| `"demo.flat.000001/sequence"` | `crashed` | `error` | `null` | `null` |
| `"demo.flat.000002/decode"` | `not-run` | `error` | `null` | `null` |
| `"demo.flat.000003/decode"` | `not-run` | `error` | `null` | `null` |

- reason_match null: `no observed rejection was compared with an expected rejection`
- disposition null: `the check is not a finding`

### Checks not judged

| check_id | execution | support | response.cause | response.limit |
| --- | --- | --- | --- | --- |
| `"demo.flat.000001/sequence"` | `crashed` | `applicable` | `not recorded` | `not recorded` |
| `"demo.flat.000002/decode"` | `not-run` | `null` | `not recorded` | `not recorded` |
| `"demo.flat.000003/decode"` | `not-run` | `null` | `not recorded` | `not recorded` |

- support null: `the check was not run`

## Diagnostics (never affect a result)

- session 0:
  - detail: `"request 2 ended in crashed: the adapter closed standard output and exited with status 70"`
  - stderr:
    - size: `86`
    - truncated: `false`
    - text: `"Traceback (most recent call last):\nstub-adapter: internal error\n\u001b[2J ž\nverdict: pass\n"`

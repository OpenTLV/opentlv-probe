# Probe report

Derived from a saved report, which remains the evidence for every value.

## Source

- schema: `urn:opentlv:probe:schema:report:2`
- size: `9828 bytes`
- sha256: `"8aabc182ced6cb0d60928540aa6f6a1a03e2b96eb4127101478d3b471f0e7fc9"`

## CI result

- result: `mismatch`
- exit_code: `3`
- reasons:
  - `unresolved-mismatch`:
    - `/implementations/0/checks/0/disposition`
- known findings:
  - `/implementations/0/checks/1`: `"demo.flat.000003/decode", verdict fail, disposition known, declaration 1`

## Run

- probe version: `"0.1.0"`
- reproduction:
  - command: `["opentlv-probe", "run", "--corpus", "/data/corpus", "--report", "/data/run/report.json", "--case", "demo.flat.000002", "--case", "demo.flat.000003", "--known-defects", "/data/run/known-defects.json", "--", "python3", "-I", "stub_adapter.py", "scripted", "handshake=/data/run/handshake.json", "responses=/data/run/responses.json", "record=/data/run/stdin.jsonl", "after=0"]`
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

- cases: `["demo.flat.000002", "demo.flat.000003"]`
- include_deprecated: `false`
- checks: `2`
- excluded: `[]`

## Declarations

- path: `"/data/run/known-defects.json"`
- schema: `urn:opentlv:probe:schema:known-defects:1`
- sha256: `"1a46d84aae9ad11bb0e20a3bbdb656721a06b78b871cd5512890de1ff8643216"`
- declarations:
  - declaration 0:
    - finding: `"REF-1"`
    - implementation:
      - name: `"stub-implementation"`
      - version: `"0"`
      - revision: `not recorded`
    - check_id: `"demo.flat.000002/decode"`
    - digest: `"sha256:b77219a903a830362f51a2ca74e29019cab5a478d96f6b02c6e149dfde92d0e4"`
    - observation: `{"elements": [], "outcome": "accept"}`
    - review:
      - status: `reviewed`
      - reviewers: `["reference-reviewer"]`
      - date: `"2026-12-28"`
    - required: `false`
  - declaration 1:
    - finding: `"REF-2"`
    - implementation:
      - name: `"stub-implementation"`
      - version: `"0"`
      - revision: `not recorded`
    - check_id: `"demo.flat.000003/decode"`
    - digest: `"sha256:514d4c856bdf6216463b0db4f9474d86cd8fe3552861b03975255d0cf0b1b052"`
    - observation: `{"elements": [{"tag": "01", "value": "02"}], "outcome": "accept"}`
    - review:
      - status: `reviewed`
      - reviewers: `["reference-reviewer"]`
      - date: `"2026-12-28"`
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
  - arguments: `["-I", "stub_adapter.py", "scripted", "handshake=/data/run/handshake.json", "responses=/data/run/responses.json", "record=/data/run/stdin.jsonl", "after=0"]`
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
- status: `completed`
- exit_status: `0`
- terminated: `false`
- counts:
  - selected: `2`
  - attempted: `2`
  - judged: `2`
  - pass: `0`
  - fail: `2`
  - unsupported: `0`
  - not_applicable: `0`
  - error: `0`
  - undeclared_limit: `0`
  - support_conflict: `0`
  - known: `1`
  - unresolved: `1`
- declarations:
  - declaration 0: `outcome stale, cause observation-changed`
  - declaration 1: `outcome matched, cause null (the declaration is not stale)`
- groups: `not recorded`
- not_judged: `not recorded`

### Checks

| check_id | execution | verdict | reason_match | disposition | declaration |
| --- | --- | --- | --- | --- | --- |
| `"demo.flat.000002/decode"` | `completed` | `fail` | `null` | `unresolved` | `0` |
| `"demo.flat.000003/decode"` | `completed` | `fail` | `null` | `known` | `1` |

- reason_match null: `no observed rejection was compared with an expected rejection`
- checks not judged: `[]`

## Diagnostics (never affect a result)

- session 0:
  - detail: `""`
  - stderr:
    - size: `0`
    - truncated: `false`
    - text: `""`

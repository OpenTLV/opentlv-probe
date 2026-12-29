# Probe report

Derived from a saved report, which remains the evidence for every value.

## Source

- schema: `urn:opentlv:probe:schema:report:4`
- size: `10934 bytes`
- sha256: `"60b82693722389ee806faa47935acae17c2a6d68c205171a9a8ea423c6f25580"`

## CI result

- result: `failure`
- exit_code: `1`
- reasons:
  - `session-failed`:
    - `/implementations/0/sessions/0/status`
  - `execution-error`:
    - `/implementations/0/checks/1/verdict`
- known findings:
  - `/implementations/0/checks/2`: `"demo.flat.000003/decode", verdict fail, disposition known, declaration 0`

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
  - files:
    - path: `"registry.json"`
    - sha256: `"2e6da899d91b5d503db744bc8858cc38a9d9a23cf3ce96c3f79823ab0cf0d381"`
    - path: `"lifecycle.json"`
    - sha256: `"3ac67c25dd41fb959db37176ad3cb682b6ba749c05d8c93cdb02184a7dea3017"`
  - defects: `[]`

## Selection

- cases: `[]`
- include_deprecated: `false`
- checks: `3`
- excluded: `[]`

## Declarations

- path: `null (the Python API built the report)`
- schema: `urn:opentlv:probe:schema:known-defects:1`
- sha256: `"402f8668bb29b2c9403c93b7534b1e124e2ec7e1ab312b70f749860cb786a97c"`
- declarations:
  - declaration 0:
    - finding: `"EX-3"`
    - implementation:
      - name: `"stub-implementation"`
      - version: `"0"`
      - revision: `not recorded`
    - check_id: `"demo.flat.000003/decode"`
    - digest: `"sha256:e9ba6fe43f863f6ba4c431990451bd49b1e44f8e3b14799b6d6a6c8fd53d07f2"`
    - observation: `{"elements": [{"tag": "01", "value": ""}], "outcome": "accept"}`
    - review:
      - status: `reviewed`
      - reviewers: `["run-reviewer"]`
      - date: `"2026-12-16"`
    - required: `true`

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
  - offered: `[1]`
  - selected: `1`
  - handshake: `{"adapter": {"name": "stub-adapter", "version": "0"}, "implementation": {"name": "stub-implementation", "version": "0"}, "limits": {"complete": false, "known": [{"description": "Values up to 255 octets", "id": "value-length"}]}, "standards": [{"capabilities": [], "configurations": true, "ref": "urn:opentlv:corpus:standard:demo:1", "requests": [{"operation": "decode", "strictness": "strict", "view": "sequence"}], "rules": ["flat"]}], "type": "handshake", "version": 1}`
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
  - pass: `1`
  - fail: `1`
  - unsupported: `0`
  - not_applicable: `0`
  - error: `1`
  - undeclared_limit: `0`
  - support_conflict: `0`
  - known: `1`
  - unresolved: `0`
- declarations:
  - declaration 0: `outcome matched, cause null (the declaration is not stale)`

### Groups

| ref | rules | operation | strictness | view | selected | attempted | not_run | judged | pass | fail | unsupported | not_applicable | error | undeclared_limit | support_conflict | known | unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `"urn:opentlv:corpus:standard:demo:1"` | `"flat"` | `"decode"` | `"strict"` | `"sequence"` | `3` | `3` | `0` | `2` | `1` | `1` | `0` | `0` | `1` | `0` | `0` | `1` | `0` |

- not_judged: `[]`

### Checks

| check_id | execution | verdict | session | reason_match | disposition | declaration |
| --- | --- | --- | --- | --- | --- | --- |
| `"demo.flat.000001/decode"` | `completed` | `pass` | `0` | `null` | `null` | `null` |
| `"demo.flat.000002/decode"` | `crashed` | `error` | `0` | `null` | `null` | `null` |
| `"demo.flat.000003/decode"` | `completed` | `fail` | `1` | `null` | `known` | `0` |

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
      - size: `64`
      - truncated: `false`
      - text: `"Traceback (most recent call last):\nstub-adapter: internal error\n"`
  - session 1:
    - detail: `""`
    - stderr:
      - size: `0`
      - truncated: `false`
      - text: `""`

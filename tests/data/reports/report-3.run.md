# Probe report

Derived from a saved report, which remains the evidence for every value.

## Source

- schema: `urn:opentlv:probe:schema:report:3`
- size: `20362 bytes`
- sha256: `"c2471887eb8c6be82c3d6f8c48d6d98810d09057d779d73fef84a2986d37fbaf"`

## CI result

- result: `success`
- exit_code: `0`
- reasons: `[]`
- known findings:
  - `/implementations/0/checks/4`: `"demo.flat.000003/find-last", verdict fail, disposition known, declaration 0`
  - `/implementations/0/checks/7`: `"demo.flat.000004/find-last", verdict fail, disposition known, declaration 1`

## Run

- probe version: `"0.1.0"`
- reproduction:
  - command: `["opentlv-probe", "run", "--corpus", "/data/corpus", "--report", "/data/run/report.json", "--report-version", "3", "--known-defects", "/data/run/known-defects.json", "--", "python3", "-I", "stub_adapter.py", "ok", "handshake=/data/run/handshake.json", "responses=/data/run/responses.json"]`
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
    - sha256: `"4f93027f782279e1074a5dd575996f018da1af7021c3e8e45e7e2e21f2f9de45"`
    - path: `"lifecycle.json"`
    - sha256: `"3ac67c25dd41fb959db37176ad3cb682b6ba749c05d8c93cdb02184a7dea3017"`
  - defects: `[]`

## Selection

- cases: `[]`
- include_deprecated: `false`
- checks: `8`
- excluded: `[]`

## Declarations

- path: `"/data/run/known-defects.json"`
- schema: `urn:opentlv:probe:schema:known-defects:1`
- sha256: `"d0621cd2253cbd6675e4e5b5904f562406f5d8ac13561da29e3278c6924e805f"`
- declarations:
  - declaration 0:
    - finding: `"EX-1"`
    - implementation:
      - name: `"stub-implementation"`
      - version: `"0"`
      - revision: `not recorded`
    - check_id: `"demo.flat.000003/find-last"`
    - digest: `"sha256:baad7ead4b76c367940e9f33a8694fa02461f6e70b1d7b8198940a34f7b09c36"`
    - observation: `{"elements": [{"tag": "01", "value": ""}], "outcome": "accept"}`
    - review:
      - status: `reviewed`
      - reviewers: `["run-reviewer"]`
      - date: `"2026-12-16"`
    - required: `true`
  - declaration 1:
    - finding: `"EX-2"`
    - implementation:
      - name: `"stub-implementation"`
      - version: `"0"`
      - revision: `not recorded`
    - check_id: `"demo.flat.000004/find-last"`
    - digest: `"sha256:15e626659373fda4bfd79509b943c277afdc242ade26bacd7a3d706e904b65c3"`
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
  - offered: `[1]`
  - selected: `1`
  - handshake: `{"adapter": {"name": "stub-adapter", "version": "0"}, "implementation": {"name": "stub-implementation", "version": "0"}, "limits": {"complete": false, "known": [{"description": "Values up to 255 octets", "id": "value-length"}]}, "standards": [{"capabilities": [], "configurations": true, "ref": "urn:opentlv:corpus:standard:demo:2", "requests": [{"operation": "find", "strictness": "strict", "view": "first"}, {"operation": "find", "strictness": "strict", "view": "last"}], "rules": ["flat"]}], "type": "handshake", "version": 1}`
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
  - known: `2`
  - unresolved: `0`
- declarations:
  - declaration 0: `outcome matched, cause null (the declaration is not stale)`
  - declaration 1: `outcome matched, cause null (the declaration is not stale)`

### Groups

| ref | rules | operation | strictness | view | selected | attempted | judged | pass | fail | unsupported | not_applicable | error | undeclared_limit | support_conflict | known | unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `"urn:opentlv:corpus:standard:demo:1"` | `"flat"` | `"decode"` | `"strict"` | `"sequence"` | `2` | `0` | `0` | `0` | `0` | `2` | `0` | `0` | `0` | `0` | `0` | `0` |
| `"urn:opentlv:corpus:standard:demo:2"` | `"flat"` | `"find"` | `"strict"` | `"any"` | `2` | `0` | `0` | `0` | `0` | `2` | `0` | `0` | `0` | `0` | `0` | `0` |
| `"urn:opentlv:corpus:standard:demo:2"` | `"flat"` | `"find"` | `"strict"` | `"first"` | `2` | `2` | `2` | `2` | `0` | `0` | `0` | `0` | `0` | `0` | `0` | `0` |
| `"urn:opentlv:corpus:standard:demo:2"` | `"flat"` | `"find"` | `"strict"` | `"last"` | `2` | `2` | `2` | `0` | `2` | `0` | `0` | `0` | `0` | `0` | `2` | `0` |

### Not_judged

| ref | rules | operation | strictness | view |
| --- | --- | --- | --- | --- |
| `"urn:opentlv:corpus:standard:demo:1"` | `"flat"` | `"decode"` | `"strict"` | `"sequence"` |
| `"urn:opentlv:corpus:standard:demo:2"` | `"flat"` | `"find"` | `"strict"` | `"any"` |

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
| `"demo.flat.000004/find-last"` | `completed` | `fail` | `null` | `known` | `1` |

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

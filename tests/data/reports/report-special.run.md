# Probe report

Derived from a saved report, which remains the evidence for every value.

## Source

- schema: `urn:opentlv:probe:schema:report:1`
- size: `7134 bytes`
- sha256: `"1e61c79c1ea9b414a5a47b13624af5c505e4295d90f52a421fd732785ed3ee3f"`

## CI result

- result: `failure`
- exit_code: `1`
- reasons:
  - `no-judged-checks`:
    - `/implementations/0/checks`
- known findings: `not recorded`

## Run

- probe version: `"0.1.0"`
- reproduction:
  - command: `["opentlv-probe", "run", "--corpus", "/data/corpus", "--report", "/data/run/report.json", "--case", "demo.flat.000008", "--case", "demo.flat.000009", "--case", "demo.flat.000010", "--", "python3", "-I", "stub_adapter.py", "scripted", "handshake=/data/run/handshake.json", "responses=/data/run/responses.json", "record=/data/run/stdin.jsonl", "after=0", "--note=\u0060\u0060\u0060 \u007c <!-- \u0060x\u0060 -->"]`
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

- cases: `["demo.flat.000008", "demo.flat.000009", "demo.flat.000010"]`
- include_deprecated: `false`
- checks: `2`
- excluded:
  - `"demo.flat.000010"`: `deprecated, "a \u007c b \\\u007c c \u0060\u007c d \u007c\u0060"`

## Declarations: not recorded

## Session 0

- adapter:
  - name: `"stub-adapter"`
  - version: `"0"`
  - revision: `not recorded`
- implementation:
  - name: `"<img src=x onerror=alert(1)> [link](https://example.com/) ![image](https://example.com/x.png)"`
  - version: `"0"`
  - revision: `"\u0060 **bold** _em_ ~~no~~ \u0060\u0060 \u007c cell \u007c &lt; \\\u0060 \\\u007c"`
- command:
  - program: `"python3"`
  - arguments: `["-I", "stub_adapter.py", "scripted", "handshake=/data/run/handshake.json", "responses=/data/run/responses.json", "record=/data/run/stdin.jsonl", "after=0", "--note=\u0060\u0060\u0060 \u007c <!-- \u0060x\u0060 -->"]`
  - environment: `inherited`
  - working_directory: `null (the working directory of Probe)`
- protocol:
  - offered: `[1]`
  - selected: `1`
  - handshake: `{"adapter": {"name": "stub-adapter", "version": "0"}, "implementation": {"name": "<img src=x onerror=alert(1)> [link](https://example.com/) ![image](https://example.com/x.png)", "revision": "\u0060 **bold** _em_ ~~no~~ \u0060\u0060 \u007c cell \u007c &lt; \\\u0060 \\\u007c", "version": "0"}, "limits": {"complete": false, "known": [{"description": "Values up to 255 octets", "id": "value-length"}]}, "standards": [{"capabilities": [], "configurations": {"properties": {"mode": {"const": "plain"}}}, "ref": "urn:opentlv:corpus:standard:demo:1", "requests": [{"operation": "decode", "strictness": "strict", "view": "sequence"}, {"operation": "decode", "strictness": "strict", "view": "first"}], "rules": ["flat"]}], "type": "handshake", "version": 1}`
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
  - attempted: `0`
  - judged: `0`
  - pass: `0`
  - fail: `0`
  - unsupported: `1`
  - not_applicable: `1`
  - error: `0`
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
| `"demo.flat.000008/decode"` | `not-applicable` | `not-applicable` | `null` | `null` |
| `"demo.flat.000009/decode"` | `unsupported` | `unsupported` | `null` | `null` |

- reason_match null: `no observed rejection was compared with an expected rejection`
- disposition null: `the check is not a finding`

### Checks not judged

| check_id | execution | support | response.cause | response.limit |
| --- | --- | --- | --- | --- |
| `"demo.flat.000008/decode"` | `not-applicable` | `not-applicable` | `not recorded` | `not recorded` |
| `"demo.flat.000009/decode"` | `unsupported` | `unsupported` | `not recorded` | `not recorded` |

## Diagnostics (never affect a result)

- session 0:
  - detail: `""`
  - stderr:
    - size: `129`
    - truncated: `false`
    - text: `"# heading\r\n- item\n\n\u007c a \u007c b \u007c\n\u007c --- \u007c --- \u007c\n\u0060\u0060\u0060html\n<script>alert(1)</script>\n@user #1 https://example.com/\u202e\u200b\u2028\u0007\u001b[2J ž 😀\n"`

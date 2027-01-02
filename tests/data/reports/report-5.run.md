# Probe report

Derived from a saved report, which remains the evidence for every value.

## Source

- schema: `urn:opentlv:probe:schema:report:7`
- size: `22437 bytes`
- sha256: `"ccc428560bf53bb371f3a5f141c32734d9c661b7794bd37cb7cf1a43010b6ac9"`

## CI result

- result: `failure`
- exit_code: `1`
- reasons:
  - `session-failed`:
    - `/implementations/0/stop/reason`
    - `/implementations/0/plan_groups/1/sessions/0/status`
    - `/implementations/0/plan_groups/2/stop/reason`
    - `/implementations/0/plan_groups/2/sessions/0/status`
  - `execution-error`:
    - `/implementations/0/checks/1/verdict`
    - `/implementations/0/checks/2/verdict`
    - `/implementations/0/checks/4/verdict`
- known findings:
  - `/implementations/0/checks/0`: `"demo.flat.000001/decode", verdict fail, disposition known, declaration 0`

## Run

- probe version: `"0.1.0"`
- reproduction:
  - command: `["opentlv-probe", "run-plan", "plan.json", "--corpus", "../opentlv-corpus", "--report", "report.json", "--known-defects", "known.json", "--restart-budget", "1", "--", "python", "plan_adapter.py", "directory"]`
  - python: `"3.14.4"`
  - platform: `"linux"`
  - dependencies: `{"jsonschema": "4.26.0"}`
- corpus:
  - path: `"../opentlv-corpus"`
  - root: `"/work/opentlv-corpus"`
  - collection: `conformance`
  - conformance_evidence: `true`
  - usable: `true`
  - snapshot: `{"commit": null, "release": null, "sha256": "24387c1153fc249ecdc985ca68b05821018a7914706ff62bffa2a87e1f7c7e28"}`
  - files:
    - path: `"demo/cases/demo.flat.000001.json"`
    - sha256: `"7a924b82676b9592715e472f44d0540cb64d73cc5590f638fcc978bb4929f3d2"`
    - path: `"demo/cases/demo.flat.000002.json"`
    - sha256: `"1a2a1e68535f1a5654452556ad9d9f39991946b76941db4891c789d11beac1a8"`
    - path: `"demo/cases/demo.flat.000003.json"`
    - sha256: `"d315f08cae3b0f31f9e880ca0c35f232d359a931e506528508b320c19667fe2b"`
    - path: `"demo/cases/demo.flat.000004.json"`
    - sha256: `"d8196a236608a168da5de1a073c01fda06ef80b36ec3ea6b115ad11bae968851"`
    - path: `"demo/cases/demo.flat.000005.json"`
    - sha256: `"437efaf756979bc30e5cdbd3e466517608666d5ad1242c68e7333e730ab6e3b6"`
    - path: `"demo/cases/demo.flat.000006.json"`
    - sha256: `"f61fb9f3de558f2ab12e7ec46a5d87eb41b33ac89e73ec998f2d6fda73af2b56"`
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
    - sha256: `"c70acfc4c99975268f16896d445deab2e3bbc77b30928a42890d371bc8cb9ba9"`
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

## Plan

- path: `"plan.json"`
- sha256: `"0b5fd6b0126176ecc13e207883a3a5a45ab434a745c9158d4dc2cc3ee1bc0c73"`
- schema: `urn:opentlv:probe:schema:execution-plan:1`
- digest: `"sha256:841a741d24900a4e00111fe8e54cbafddbaf7debc5d07bc7a1d4b99eda9154e5"`
- selection:
  - cases: `[]`
  - include_deprecated: `false`
  - requests: `[]`
  - formats: `[]`
  - rules: `[]`
  - tags: `[]`
  - required_capabilities: `[]`
- groups:
  - group 0: `["demo.flat.000001/decode", "demo.flat.000004/decode"]`
  - group 1: `["demo.flat.000002/decode", "demo.flat.000006/decode"]`
  - group 2: `["demo.flat.000003/decode"]`
  - group 3: `["demo.flat.000005/decode"]`

## Selection

- requests: `[]`
- cases: `[]`
- include_deprecated: `false`
- checks: `6`
- excluded: `[]`

## Declarations

- path: `"known.json"`
- schema: `urn:opentlv:probe:schema:known-defects:2`
- sha256: `"b9f73ecc3cb64bc7678202cada77af65598ea0f73b09140b3898f4c39480c47b"`
- declarations:
  - declaration 0:
    - finding: `"finding-1"`
    - implementation:
      - name: `"stub-implementation"`
      - version: `"0"`
      - revision: `not recorded`
    - check_id: `"demo.flat.000001/decode"`
    - digest: `"sha256:2c70df70be5313a1444ad42580dae8a1f9f9224ae8f349664261649eaf0b5177"`
    - observation: `{"outcome": "reject"}`
    - review:
      - status: `reviewed`
      - reviewers: `["reviewer"]`
      - date: `"2026-12-15"`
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
  - program: `"python"`
  - arguments: `["plan_adapter.py", "directory"]`
  - environment: `inherited`
  - working_directory: `null (the working directory of Probe)`
- isolation:
  - mode: `none`
  - restart_budget: `1`
- workers: `1`
- stop reason: `group-failed`
- protocol:
  - offered: `[2]`
  - selected: `2`
  - handshake: `{"adapter": {"name": "stub-adapter", "version": "0"}, "implementation": {"name": "stub-implementation", "version": "0"}, "limits": {"complete": false, "known": [{"description": "Values up to 255 octets", "id": "value-length"}]}, "standards": [{"capabilities": [], "configurations": true, "ref": "urn:opentlv:corpus:standard:demo", "request": {"operation": "decode", "strictness": "strict", "view": "sequence"}, "rules": "flat"}], "type": "handshake", "version": 2}`
- containment: `process-group`
- controls:
  - handshake_timeout_ms: `30000`
  - response_timeout_ms: `30000`
  - exit_timeout_ms: `10000`
  - record_limit: `4194304`
  - stderr_limit: `65536`
  - cpu_time: `null (no limit was requested)`
  - memory: `null (no limit was requested)`
- plan_groups:
  - group 0:
    - stop reason: `finished`
    - interruption: `null (the group was not interrupted)`
    - restarts_used: `0`
    - limits:
      - cpu_time: `null (no limit was requested)`
      - memory: `null (no limit was requested)`
    - sessions:
      - session 0:
        - status: `completed`
        - start: `initial`
        - handshake: `reference`
        - changed_handshake: `null (the handshake is not changed)`
        - requests: `2`
        - exit_status: `0`
        - terminated: `false`
        - cleanup: `confirmed`
        - limit_events: `[]`
  - group 1:
    - stop reason: `finished`
    - interruption: `null (the group was not interrupted)`
    - restarts_used: `0`
    - limits:
      - cpu_time: `null (no limit was requested)`
      - memory: `null (no limit was requested)`
    - sessions:
      - session 0:
        - status: `terminated`
        - start: `initial`
        - handshake: `equal`
        - changed_handshake: `null (the handshake is not changed)`
        - requests: `1`
        - exit_status: `70`
        - terminated: `false`
        - cleanup: `confirmed`
        - limit_events: `[]`
  - group 2:
    - stop reason: `handshake-changed`
    - interruption: `null (the group was not interrupted)`
    - restarts_used: `0`
    - limits:
      - cpu_time: `null (no limit was requested)`
      - memory: `null (no limit was requested)`
    - sessions:
      - session 0:
        - status: `handshake-failed`
        - start: `initial`
        - handshake: `changed`
        - changed_handshake: `{"adapter": {"name": "stub-adapter", "version": "1"}, "implementation": {"name": "stub-implementation", "version": "0"}, "limits": {"complete": false, "known": [{"description": "Values up to 255 octets", "id": "value-length"}]}, "standards": [{"capabilities": [], "configurations": true, "ref": "urn:opentlv:corpus:standard:demo", "request": {"operation": "decode", "strictness": "strict", "view": "sequence"}, "rules": "flat"}], "type": "handshake", "version": 2}`
        - requests: `0`
        - exit_status: `null (Probe terminated the adapter)`
        - terminated: `true`
        - cleanup: `confirmed`
        - limit_events: `[]`
  - group 3: `null (the group was not started)`
- counts:
  - selected: `6`
  - attempted: `3`
  - not_run: `2`
  - judged: `2`
  - pass: `1`
  - fail: `1`
  - unsupported: `0`
  - not_applicable: `1`
  - error: `3`
  - undeclared_limit: `0`
  - support_conflict: `0`
  - known: `1`
  - unresolved: `0`
- declarations:
  - declaration 0: `outcome matched, cause null (the declaration is not stale)`

### Groups

| ref | rules | operation | strictness | view | selected | attempted | not_run | judged | pass | fail | unsupported | not_applicable | error | undeclared_limit | support_conflict | known | unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `"urn:opentlv:corpus:standard:demo"` | `"flat"` | `"decode"` | `"strict"` | `"sequence"` | `6` | `3` | `2` | `2` | `1` | `1` | `0` | `1` | `3` | `0` | `0` | `1` | `0` |

- not_judged: `[]`

### Checks

| check_id | execution | verdict | plan_group | session | reason_match | disposition | declaration |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `"demo.flat.000001/decode"` | `completed` | `fail` | `0` | `0` | `null` | `known` | `0` |
| `"demo.flat.000002/decode"` | `crashed` | `error` | `1` | `0` | `null` | `null` | `null` |
| `"demo.flat.000003/decode"` | `not-run` | `error` | `2` | `null` | `null` | `null` | `null` |
| `"demo.flat.000004/decode"` | `completed` | `pass` | `0` | `0` | `null` | `null` | `null` |
| `"demo.flat.000005/decode"` | `not-run` | `error` | `3` | `null` | `null` | `null` | `null` |
| `"demo.flat.000006/decode"` | `not-applicable` | `not-applicable` | `1` | `null` | `null` | `null` | `null` |

- session null: `no request was sent`
- reason_match null: `no observed rejection was compared with an expected rejection`
- disposition null: `the check is not a finding`
- declaration null: `no declaration is in scope`

### Checks not judged

| check_id | execution | support | response.cause | response.limit |
| --- | --- | --- | --- | --- |
| `"demo.flat.000002/decode"` | `crashed` | `applicable` | `not recorded` | `not recorded` |
| `"demo.flat.000003/decode"` | `not-run` | `null` | `not recorded` | `not recorded` |
| `"demo.flat.000005/decode"` | `not-run` | `null` | `not recorded` | `not recorded` |
| `"demo.flat.000006/decode"` | `not-applicable` | `not-applicable` | `not recorded` | `not recorded` |

- support null: `the check was not run`

## Diagnostics (never affect a result)

- execution 0:
  - stop detail: `"group 2 stopped with handshake-changed: the handshake differs from the one of the first session"`
  - group 0:
    - stop detail: `""`
    - session 0:
      - detail: `""`
      - stderr:
        - size: `0`
        - truncated: `false`
        - text: `""`
  - group 1:
    - stop detail: `""`
    - session 0:
      - detail: `"request 1 ended in crashed: the adapter closed standard output and exited with status 70"`
      - stderr:
        - size: `20`
        - truncated: `false`
        - text: `"invented diagnostic\n"`
  - group 2:
    - stop detail: `"the handshake differs from the one of the first session"`
    - session 0:
      - detail: `"the handshake differs from the one of the first session"`
      - stderr:
        - size: `0`
        - truncated: `false`
        - text: `""`

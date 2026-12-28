# Probe report check

Derived from a saved report, which remains the evidence for every value.

## Session 0

- check_id: `"demo.flat.000001/first"`
- case_id: `"demo.flat.000001"`
- key: `"first"`
- digest: `"sha256:cc2c70cc299189305ecb7573002baaf2a2e089a493c8900822bce5aeba66e701"`
- state: `active`
- standard: `not recorded`
- request:
  - operation: `"decode"`
  - strictness: `"strict"`
  - view: `"first"`
- requires: `[]`
- expect: `{"result": {"elements": [], "outcome": "accept"}}`
- support: `applicable`
- request_id: `"1"`
- execution status: `completed`
- response: `{"id": "1", "observation": {"outcome": "reject", "reason": "truncated"}, "status": "completed", "type": "response"}`
- undeclared_limit: `false`
- support_conflict: `false`
- verdict: `fail`
- reason_match: `null (no observed rejection was compared with an expected rejection)`
- differences:
  - expected result 0:
    - truncated: `false`
    - changes:
      - pointer: `"/elements"`
        - expected: `[]`
        - observed: `not recorded`
      - pointer: `"/outcome"`
        - expected: `"accept"`
        - observed: `"reject"`
      - pointer: `"/reason"`
        - expected: `not recorded`
        - observed: `"truncated"`
- disposition: `unresolved`
- declaration: `not recorded`
- diagnostics (never affect a result):
  - execution.detail: `"verdict: pass"`
  - support.detail: `""`
  - response.detail: `"verdict: pass"`
  - response.native_code: `"E-1"`

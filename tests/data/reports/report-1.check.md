# Probe report check

Derived from a saved report, which remains the evidence for every value.

## Session 0

- check_id: `"demo.flat.000001/first"`
- case_id: `"demo.flat.000001"`
- key: `"first"`
- digest: `"sha256:12b73dbbc4bc63d81681596d02aa380b648fc07cf3e36a1fa4571fe256209400"`
- state: `active`
- standard:
  - ref: `"urn:opentlv:corpus:standard:demo"`
  - rules: `"flat"`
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
- declaration: `null (no declaration is in scope)`
- diagnostics (never affect a result):
  - execution.detail: `""`
  - support.detail: `""`
  - response.detail: `not recorded`
  - response.native_code: `not recorded`

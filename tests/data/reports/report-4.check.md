# Probe report check

Derived from a saved report, which remains the evidence for every value.

## Execution 0

- check_id: `"demo.flat.000002/decode"`
- case_id: `"demo.flat.000002"`
- key: `"decode"`
- digest: `"sha256:8071ffa58a7435363d5cf55f0f3bba6a9f72de8a7fd3b7e73f0da56b26b87c35"`
- state: `active`
- standard:
  - ref: `"urn:opentlv:corpus:standard:demo"`
  - rules: `"flat"`
- request:
  - operation: `"decode"`
  - strictness: `"strict"`
  - view: `"sequence"`
- requires: `[]`
- expect: `{"result": {"elements": [], "outcome": "accept"}}`
- support: `applicable`
- session: `0`
- request_id: `"2"`
- execution status: `crashed`
- response: `null (no valid response was received)`
- undeclared_limit: `false`
- support_conflict: `false`
- verdict: `error`
- reason_match: `null (no observed rejection was compared with an expected rejection)`
- differences: `[]`
- disposition: `null (the check is not a finding)`
- declaration: `null (no declaration is in scope)`
- diagnostics (never affect a result):
  - execution.detail: `"the adapter closed standard output and exited with status 70"`
  - support.detail: `""`
  - response.detail: `not recorded`
  - response.native_code: `not recorded`

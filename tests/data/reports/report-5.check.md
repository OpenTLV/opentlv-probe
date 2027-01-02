# Probe report check

Derived from a saved report, which remains the evidence for every value.

## Execution 0

- check_id: `"demo.flat.000002/decode"`
- case_id: `"demo.flat.000002"`
- key: `"decode"`
- digest: `"sha256:c4657cd07482e8e404c92616c5e826a056f60b7af12e19f6c77b394ff6dc82a7"`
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
- plan_group: `1`
- session: `0`
- request_id: `"1"`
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

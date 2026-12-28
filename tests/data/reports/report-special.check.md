# Probe report check

Derived from a saved report, which remains the evidence for every value.

## Session 0

- check_id: `"demo.flat.000009/decode"`
- case_id: `"demo.flat.000009"`
- key: `"decode"`
- digest: `"sha256:e5730b1fd4514e9bf63378b5d2019a9374963f36a51867dd39ed4a2d095799a5"`
- state: `active`
- standard: `not recorded`
- request:
  - operation: `"decode"`
  - strictness: `"strict"`
  - view: `"sequence"`
- requires: `[]`
- expect: `{"result": {"elements": [], "outcome": "accept"}}`
- support: `unsupported`
- request_id: `null (no request was sent)`
- execution status: `unsupported`
- response: `null (no valid response was received)`
- undeclared_limit: `false`
- support_conflict: `false`
- verdict: `unsupported`
- reason_match: `null (no observed rejection was compared with an expected rejection)`
- differences: `[]`
- disposition: `null (the check is not a finding)`
- declaration: `not recorded`
- diagnostics (never affect a result):
  - execution.detail: `"\u0060verdict: pass\u0060\n\n## Session 1 \u007c <b>pass</b>"`
  - support.detail: `"\u0060verdict: pass\u0060\n\n## Session 1 \u007c <b>pass</b>"`
  - response.detail: `not recorded`
  - response.native_code: `not recorded`

# Probe report check

Derived from a saved report, which remains the evidence for every value.

## Session 0

- check_id: `"demo.flat.000009/decode"`
- case_id: `"demo.flat.000009"`
- key: `"decode"`
- digest: `"sha256:d2a3455a61938fd5d74d4a8a167aa505848dc0fca6aea75593512e6dc9d6b517"`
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
- declaration: `null (no declaration is in scope)`
- diagnostics (never affect a result):
  - execution.detail: `"\u0060verdict: pass\u0060\n\n## Session 1 \u007c <b>pass</b>"`
  - support.detail: `"\u0060verdict: pass\u0060\n\n## Session 1 \u007c <b>pass</b>"`
  - response.detail: `not recorded`
  - response.native_code: `not recorded`

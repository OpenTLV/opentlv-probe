# Probe report check

Derived from a saved report, which remains the evidence for every value.

## Session 0

- check_id: `"demo.flat.000002/decode"`
- case_id: `"demo.flat.000002"`
- key: `"decode"`
- digest: `"sha256:b77219a903a830362f51a2ca74e29019cab5a478d96f6b02c6e149dfde92d0e4"`
- state: `active`
- standard: `not recorded`
- request:
  - operation: `"decode"`
  - strictness: `"strict"`
  - view: `"sequence"`
- requires: `[]`
- expect: `{"result": {"elements": [{"tag": "01", "value": "02"}], "outcome": "accept"}}`
- support: `applicable`
- request_id: `"1"`
- execution status: `completed`
- response: `{"id": "1", "observation": {"elements": [{"tag": "01", "value": "ff"}], "outcome": "accept"}, "status": "completed", "type": "response"}`
- undeclared_limit: `false`
- support_conflict: `false`
- verdict: `fail`
- reason_match: `null (no observed rejection was compared with an expected rejection)`
- differences:
  - expected result 0:
    - truncated: `false`
    - changes:
      - pointer: `"/elements/0/value"`
        - expected: `"02"`
        - observed: `"ff"`
- disposition: `unresolved`
- declaration 0: `outcome stale, cause observation-changed`
  - finding: `"REF-1"`
  - implementation:
    - name: `"stub-implementation"`
    - version: `"0"`
    - revision: `not recorded`
  - check_id: `"demo.flat.000002/decode"`
  - digest: `"sha256:b77219a903a830362f51a2ca74e29019cab5a478d96f6b02c6e149dfde92d0e4"`
  - observation: `{"elements": [], "outcome": "accept"}`
  - review:
    - status: `reviewed`
    - reviewers: `["reference-reviewer"]`
    - date: `"2026-12-28"`
  - required: `false`
- diagnostics (never affect a result):
  - execution.detail: `""`
  - support.detail: `""`
  - response.detail: `not recorded`
  - response.native_code: `not recorded`

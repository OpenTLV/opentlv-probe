# Probe report check

Derived from a saved report, which remains the evidence for every value.

## Session 0

- check_id: `"demo.flat.000003/find-last"`
- case_id: `"demo.flat.000003"`
- key: `"find-last"`
- digest: `"sha256:baad7ead4b76c367940e9f33a8694fa02461f6e70b1d7b8198940a34f7b09c36"`
- state: `active`
- standard:
  - ref: `"urn:opentlv:corpus:standard:demo:2"`
  - rules: `"flat"`
- request:
  - operation: `"find"`
  - strictness: `"strict"`
  - view: `"last"`
- requires: `[]`
- expect: `{"result": {"elements": [], "outcome": "accept"}}`
- support: `applicable`
- request_id: `"2"`
- execution status: `completed`
- response: `{"id": "2", "observation": {"elements": [{"tag": "01", "value": ""}], "outcome": "accept"}, "status": "completed", "type": "response"}`
- undeclared_limit: `false`
- support_conflict: `false`
- verdict: `fail`
- reason_match: `null (no observed rejection was compared with an expected rejection)`
- differences:
  - expected result 0:
    - truncated: `false`
    - changes:
      - pointer: `"/elements/0"`
        - expected: `not recorded`
        - observed: `{"tag": "01", "value": ""}`
- disposition: `known`
- declaration 0: `outcome matched, cause null (the declaration is not stale)`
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
- diagnostics (never affect a result):
  - execution.detail: `""`
  - support.detail: `""`
  - response.detail: `not recorded`
  - response.native_code: `not recorded`

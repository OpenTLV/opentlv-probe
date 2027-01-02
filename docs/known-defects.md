<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Known-defect declarations

This document specifies version 2 of the known-defect declaration contract:
the JSON document that lists reviewed, known defects of implementations, the
rules that make a document valid, and how Probe matches its declarations
against the results of a test execution. With this document, the
[JSON Schema](#published-files), and the [examples](#examples), a producer
such as TestLab can write and check declarations without reading Probe
source code.

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Overview](#overview)
- [Status](#status)
- [Published files](#published-files)
- [Document](#document)
- [Declarations](#declarations)
- [Valid documents](#valid-documents)
- [Matching](#matching)
- [Findings and the CI result](#findings-and-the-ci-result)
- [Matching examples](#matching-examples)
- [Responsibilities](#responsibilities)
- [Versioning and compatibility](#versioning-and-compatibility)
- [Examples](#examples)

## Overview

A failed check is a finding. Some findings are known defects of an
implementation that a reviewer has confirmed and recorded. A known-defect
declaration lets a test execution tolerate exactly such a finding in its CI
result, so that a known defect does not hide a new one. It never changes
the evidence:

- The verdict of the check stays `fail`, and the observation, the
  differences, and the reason match stay as Probe evaluated them.
- A declaration matches one exact implementation, one check at one
  definition digest, and one exact observation. Anything else is a new or
  changed finding.
- Only a reviewed declaration tolerates a finding. Execution errors,
  unsupported checks, and zero judged checks are never tolerated.

The contract is generic. It depends on no domain, no particular Corpus release, no
issue tracker, and no hosting service. A finding reference is an opaque
string, and Probe never resolves it or contacts anything. Probe reads
declarations offline, and nothing in a declaration is sent to an adapter.

## Status

The schema, the examples, the reading and validation of a document,
matching, the CI policy, the command-line option, and the report version
that records the declarations are implemented. The experimental Python
API provides:

- `read_known_defects` reads a document and returns the declarations, or
  raises `InvalidKnownDefects` with a stable `code`. `load_known_defects`
  also keeps the schema identity and the SHA-256 of the raw bytes.
- `match_known_defects` evaluates each check of one adapter session against
  its case in the snapshot and decides the
  [outcome](#outcome-of-a-declaration) of each declaration, as a
  `DeclarationMatch` with its `DeclarationOutcome` and, for a stale
  declaration, its `StaleCause` ([#31]).
- `assess` evaluates every session, matches the declarations, gives each
  finding its disposition, and decides the CI result with the reasons of
  [Findings and the CI result](#findings-and-the-ci-result) ([#31]).

`opentlv-probe run --known-defects FILE` reads a document, refuses an
invalid one before it starts the adapter, applies the declarations, and
writes report version 5 with the declarations, per-check dispositions and request
groups. Isolation uses report version 6, and `run-plan`, which has the same option,
version 7.

The installed command line is verified in CI with synthetic mismatches and
their declarations, for each outcome of the CI policy; see the
[handoff](phase-2.md#known-defect-policy-with-synthetic-mismatches) ([#33]).

## Published files

| File | Content |
| --- | --- |
| [`known-defects-2.schema.json`][schema] | The document, `urn:opentlv:probe:schema:known-defects:2` |
| [`examples/2/valid/`][valid examples] | Valid documents |
| [`examples/2/invalid/`][invalid examples] | Documents that the contract refuses, one rule each |

The schema uses JSON Schema Draft 2020-12, refers only within itself, and
is part of the Probe package together with the examples. Every object that
it defines is closed, except an accepted observation, whose members belong
to the domain. The tests read every example in CI.

## Document

A document is one JSON object:

```json
{
  "schema": "urn:opentlv:probe:schema:known-defects:2",
  "declarations": [
    {
      "finding": "EX-2026-001",
      "implementation": {"name": "example-library", "version": "2.4.1", "revision": "0123456789abcdef0123456789abcdef01234567"},
      "check_id": "example.case.000001/decode",
      "digest": "sha256:d9b1d4f77ae609c1ceea8e298c9ebc2818bb70b788bd15b83cfb82269d33febe",
      "descriptor": ["urn:opentlv:corpus:standard:fixed", "flat", "decode", "strict", "sequence"],
      "snapshot_sha256": "2e30ad1ce2bd0596019718ac2a226f7b674182c43242f9c25e91e9e0e2cdae5f",
      "observation": {"outcome": "accept", "elements": [{"tag": "1234", "value": "aa"}, {"tag": "1234", "value": "bbcc"}]},
      "review": {"status": "reviewed", "reviewers": ["example-reviewer"], "date": "2026-12-15"},
      "required": true
    }
  ]
}
```

| Member | Content |
| --- | --- |
| `schema` | `urn:opentlv:probe:schema:known-defects:2` |
| `declarations` | The declarations, possibly none, in any order |

The document is strict JSON with the rules of the Corpus
[representation]: UTF-8 without a byte order mark, unique member names,
integers only within -(2^53 - 1) through 2^53 - 1 and without `-0`, no
fractions or exponents, and strings of Unicode scalar values. These rules
give every observation exactly one canonical form.

## Declarations

Each declaration records one known defect of one implementation in one
check:

| Member | Content |
| --- | --- |
| `finding` | The opaque [finding reference](#finding-reference) |
| `implementation` | The exact [implementation identity](#implementation-identity): `name`, `version`, and optional `revision` |
| `check_id` | The check, as the report records it: the case ID and the assertion key |
| `digest` | The definition digest of the case when the defect was observed, `sha256:` and 64 lowercase hexadecimal digits |
| `descriptor` | Format URN, rule set, operation, strictness and view, in that order |
| `snapshot_sha256` | The content pin of the reviewed snapshot |
| `observation` | The exact [observation](#observation) of the defect |
| `review` | The [review](#review) of the declaration |
| `required` | Whether the defect [must be reproduced](#required-declarations) |

### Implementation identity

`implementation` has the form of the `implementation` member of the
[adapter protocol] handshake: `name` and `version`, and `revision` when the
version alone does not identify the build. Each is one line of 1 to 128
characters. The identity is compared member by member, by exact string
equality:

- Case, whitespace, and Unicode normalization are significant. Probe
  does not trim or normalize anything.
- `version` is a label, not a range. `2.4.1`, `v2.4.1`, and `2.4.*` are
  three different versions, and none of them matches another.
- A declaration with a `revision` matches only an implementation with the
  same `revision`. A declaration without a `revision` matches only an
  implementation whose handshake declares none.

The adapter identity is not part of the match. A change of the adapter
that changes the observation makes the declaration stale, as any other
change of the observation does.

### Check and definition digest

`check_id` names one assertion of one case. `digest` is the definition
digest of that case, as the Corpus defines it and the report records it.
A declaration applies only to the definition that it names: when a
revision of the case changes its digest, every declaration of its checks is
stale until a reviewer confirms the defect against the new definition and
records the new digest.

### Observation

`observation` is the observation of the defect, exactly as an adapter
reports a completed observation in a response:

- An acceptance has `outcome` `accept` and the logical result in the
  canonical representation of the domain, such as `elements` for a Fixed
  decode. Probe does not interpret these members.
- A rejection has `outcome` `reject` and, when the implementation reports
  one, the `reason`. It has no other member.

Probe compares an observation with a declaration by the canonical JSON of
RFC 8785, as it compares observations with expectations: the order of
members carries no meaning, the order of array items does, and `true`
never equals `1`. A rejection with a reason and a rejection without one
are different observations, and so are rejections with different reasons.
Diagnostics, such as `detail`, `native_code`, and standard error, are not
part of the observation and never affect a match.

Only a completed observation can be declared. A crash, a timeout, a
protocol error, an unsupported check, and a check that is not applicable
have no observation, so no declaration can match them.

### Finding reference

`finding` is an opaque reference to the finding that the declaration
records, such as the ID of an entry in a findings registry. It is 1 to 64
ASCII letters, digits, `.`, `_`, `:`, and `-`, starting with a letter or
digit, so it cannot be a URL or a path. Probe copies it into the report
and compares it only for equality. It never interprets, resolves, or
fetches it. Several declarations may share a finding, for example the
same defect in several checks or in several versions of an implementation.

### Review

`review` records whether a reviewer confirmed the declaration:

| `status` | Members | Effect |
| --- | --- | --- |
| `reviewed` | `reviewers`, the opaque identities of one or more distinct reviewers, each one line of 1 to 128 characters; `date`, the date of the review, such as `2026-12-15` | A match tolerates the finding |
| `proposed` | None | A match is reported, but the finding stays unresolved |

A review covers every member of its declaration. A producer must record a
new review when it changes the implementation, the check, the digest, or
the observation of a declaration. Probe checks only that a reviewed
declaration records its reviewers and date; it does not verify who the
reviewers are or whether their review was independent.

### Required declarations

`required` states whether a test execution in scope must reproduce the
declared observation:

- `true`: a [stale](#matching) declaration or missing evidence fails the
  CI result. A required declaration keeps the declarations accurate,
  because a fixed or changed defect cannot go unnoticed.
- `false`: a stale declaration or missing evidence is reported, but it does
  not affect the CI result.

A failure caused by a required declaration is not a conformance
regression. The verdicts stay as Probe evaluated them: when a declared
defect is fixed, its check passes. The failure means that the declarations
no longer describe the implementation, and their producer must update or
remove them, or record why the evidence is missing.

Only a reviewed declaration can be required. `required` has no default:
every declaration states it.

## Valid documents

A document is valid when all of these rules hold:

1. **Strict JSON.** It is a strict JSON object, as [Document](#document)
   defines.
2. **Version.** `schema` is an identity that Probe reads. This revision of
   Probe reads only `urn:opentlv:probe:schema:known-defects:2`.
3. **Schema.** It is valid against the schema of that identity, with
   formats, such as the review date, checked.
4. **One declaration for each implementation and check.** No two
   declarations have the same implementation identity and check ID:
   - A **duplicate** is a declaration whose canonical JSON equals that of an
     earlier one, whatever the order of its members.
   - A **conflict** is any other declaration of the same implementation and
     check ID, even when it differs only in its finding, digest,
     observation, review, or `required`. At most one of two such
     declarations could ever match, and Probe would have to guess which
     review applies, so the contract refuses both.

   Declarations of different implementations never conflict, including an
   implementation with a `revision` and the same one without it.

Probe refuses an invalid document as a whole and uses none of its
declarations. `InvalidKnownDefects.code` names the first rule that fails:

| Code | Rule |
| --- | --- |
| `json.encoding`, `json.syntax`, `json.duplicate-member`, `json.number`, `json.string` | Strict JSON |
| `known-defects.unsupported` | `schema` is missing or not an identity that Probe reads |
| `known-defects.invalid` | The document is invalid against its schema, or is not a JSON object |
| `known-defects.duplicate` | A declaration repeats an earlier one |
| `known-defects.conflict` | Two different declarations have the same implementation and check ID |

When a document is given on the command line, Probe refuses an invalid one
before it starts an adapter: that is command-line misuse, exit code 2, and
Probe writes no report.

## Matching

Probe matches declarations for each adapter session, after it has
evaluated every check of the session. A declaration never changes which
checks are selected, which requests are sent, or how a check is evaluated.

### Scope

A declaration is in the scope of a session when both hold:

- Its `implementation` equals the implementation identity of the session's
  valid handshake.
- Its `check_id` is a check of the session's selection.

Every other declaration is out of scope: it names another implementation,
or a check that the selection does not contain, such as a check left out by
`--case`, a deprecated case without `--include-deprecated`, an invalid
case, or a check of another collection. An out-of-scope declaration is
never stale, and it has no effect on the CI result. Without a valid
handshake, no declaration is in scope; the session failure is already a
failure of the CI result.

### Outcome of a declaration

Probe decides each declaration in scope from its check, in this order:

| Outcome | Condition |
| --- | --- |
| `stale`, cause `digest-changed` | `digest` differs from the verified current definition digest of the check |
| `stale`, cause `binding-changed` | The definition digest matches, but the snapshot content hash or full request descriptor differs |
| `missing-evidence` | The check is not judged: its verdict is `unsupported`, `not-applicable`, or `error` |
| `stale`, cause `passed` | The verdict is `pass`: the declared defect is no longer observed |
| `matched` | The verdict is `fail`, and the canonical observation equals the declared one |
| `stale`, cause `observation-changed` | The verdict is `fail` with another observation |

A declaration out of scope has the outcome `out-of-scope`. Because no two
declarations share an implementation and a check ID, at most one
declaration is in scope for each check of a session.

## Findings and the CI result

The disposition of a finding, that is, of a failed check, follows from the
declaration in scope for its check:

| Disposition | When |
| --- | --- |
| `known` | A reviewed declaration has the outcome `matched` |
| `unresolved` | Otherwise: no declaration in scope, a proposed declaration that matches, or a stale one |

A check that does not fail has no disposition. A known finding keeps its
verdict `fail` and is counted as a fail and as judged.

The CI result keeps its rules, its precedence, and its exit codes, as the
[report] defines them, with two more conditions of failure:

| Reason | Condition |
| --- | --- |
| `stale-declaration` | A required declaration is `stale` |
| `missing-evidence` | A required declaration has the outcome `missing-evidence` |

In the order of the reasons, both follow `no-judged-checks` and precede
`unresolved-mismatch`.

- A known finding is not an unresolved mismatch. A test execution whose
  failed checks are all known, without any other condition, succeeds with
  exit code 0.
- A new finding, and a changed observation of a declared one, is an
  unresolved mismatch: exit code 3, unless a failure takes precedence.
- A stale required declaration and missing evidence for a required
  declaration are failures: exit code 1. They report outdated
  declarations, not a conformance regression; the report keeps every
  verdict, including the `pass` of a fixed defect. A changed observation of
  a required declaration is both a failure and an unresolved mismatch, and
  the failure takes precedence.
- A declaration that is not required, a proposed declaration, and an
  out-of-scope declaration never cause a failure on their own.
- Corpus defects, failed sessions, execution errors, support conflicts, and
  zero judged checks remain failures. No declaration tolerates them.
- Exit code 2 remains command-line misuse, including an invalid
  declaration document.

The report records the declarations that were read, the outcome of each
declaration, and the disposition of each finding. See [report declarations][] for the recorded evidence.

## Matching examples

These examples use the valid example [`reviewed.json`][reviewed example]
with a session of `example-library` `2.4.1`, revision
`0123456789abcdef0123456789abcdef01234567`, on the Corpus example
collection, whose cases the [adapter protocol] transcripts also use.
Declaration A declares a required defect of `example.case.000001/decode`,
an acceptance that drops the empty first element, and declaration B
declares a defect of `example.case.000003/decode` that is not required.
Declaration C declares the defect of A for version `2.4.0` without a
revision, so it is out of scope in each example except the last. In each
example, the checks that it does not name pass.

| Session and observation | Outcome | Finding | CI result |
| --- | --- | --- | --- |
| `example.case.000001/decode` observes the declared acceptance | A `matched` | `known` | Success, exit 0 |
| The same acceptance with its members in another order | A `matched` | `known` | Success, exit 0 |
| `example.case.000001/decode` observes the expected result | A `stale`, `passed` | None | Failure, exit 1 |
| `example.case.000001/decode` observes another acceptance or a rejection | A `stale`, `observation-changed` | `unresolved` | Failure, exit 1, also listing the unresolved mismatch |
| `example.case.000001/decode` is unsupported, or times out | A `missing-evidence` | None | Failure, exit 1 |
| The case of `example.case.000001` has a revised definition digest | A `stale`, `digest-changed` | `unresolved` if it fails | Failure, exit 1 |
| `example.case.000003/decode` observes the expected rejection, with any reason | B `stale`, `passed` | None | Not affected by B |
| The handshake declares `2.4.1` without a revision, and `example.case.000001/decode` fails | A, B, and C `out-of-scope` | `unresolved` | Mismatch, exit 3 |
| The selection names only `example.case.000002` with `--case` | A, B, and C `out-of-scope` | Not affected | Not affected |
| The handshake declares `2.4.0` without a revision, and `example.case.000001/decode` observes the declared acceptance | C `matched`; A and B `out-of-scope` | `known` | Success, exit 0 |

A rejection that is expected passes whatever its reason, as the [report]
defines the verdict, so a wrong reason is never a finding and needs no
declaration. With [`proposed.json`][proposed example], a session of
`2.4.1` with the revision above that observes the declared acceptance of
`example.case.000002/decode` matches the proposed declaration, but its
finding stays `unresolved`, and the CI result is a mismatch, exit 3.

## Responsibilities

| Party | Owns |
| --- | --- |
| Producer of declarations, such as TestLab | Triage, the confirmation that a finding is a defect of the implementation, the review, the finding reference and the registry behind it, the decision whether a declaration is required, and the removal of stale declarations |
| Probe | Reading and validating documents, matching declarations exactly, keeping verdicts and observations unchanged, reporting each outcome, and the CI result |
| Corpus | Expectations, check IDs, and definition digests. A declaration never changes an expectation |

A declaration states that an observation is a known defect; it is never a
reason to change an expectation, and a defect in a Corpus case is a Corpus
defect, not a known defect of an implementation. A document is public
evidence when it is published: a producer must not declare a finding whose
publication its security policy does not yet permit.

## Versioning and compatibility

- **Versions.** The contract version is a positive integer, part of the
  schema identity `urn:opentlv:probe:schema:known-defects:<version>`, which
  resolves to `known-defects-<version>.schema.json`.
- **Incompatible changes.** Because the objects are closed, any change to
  the members, their values, or the matching rules of a version, including
  a new optional member, needs a new contract version. A consumer must
  check `schema` and refuse an identity that it does not read.
- **Published schema.** Probe first shipped declaration version 1 in
  `v0.1.0-rc.1`. A producer can pin the declaration schema to that tag.

## Examples

The examples use the fictitious `example-library`, the Corpus example
cases, and their published definition digests. Their snapshot hash binds
them to the test fixture that contains those cases.

| Example | Shows |
| --- | --- |
| [`valid/reviewed.json`][reviewed example] | Reviewed declarations: a required acceptance defect, a rejection case accepted by a defect that is not required, and the first defect for another version without a revision, with a shared finding |
| [`valid/proposed.json`][proposed example] | A proposed declaration, which is not required |
| [`valid/empty.json`][valid examples] | A document without declarations |

Each invalid example breaks one rule:

| Example | Code | Rule |
| --- | --- | --- |
| `unsupported-version.json` | `known-defects.unsupported` | Version 1 is unsupported |
| `duplicate.json` | `known-defects.duplicate` | A declaration is repeated with its members in another order |
| `conflict-observation.json` | `known-defects.conflict` | Two observations for one implementation and check |
| `conflict-finding.json` | `known-defects.conflict` | Two findings for one implementation and check |
| `conflict-digest.json` | `known-defects.conflict` | An old and a new digest of one check |
| `missing-review.json` | `known-defects.invalid` | Every declaration records its review |
| `proposed-required.json` | `known-defects.invalid` | A proposed declaration cannot be required |
| `reviewed-without-reviewers.json` | `known-defects.invalid` | A reviewed declaration names its reviewers |
| `missing-version.json` | `known-defects.invalid` | The implementation identity has a version |
| `check-without-key.json` | `known-defects.invalid` | A check ID has an assertion key |
| `digest-uppercase.json` | `known-defects.invalid` | A digest has lowercase hexadecimal digits |
| `execution-error.json` | `known-defects.invalid` | An execution error is not an observation |
| `rejection-with-result.json` | `known-defects.invalid` | A rejection has no partial result |
| `finding-url.json` | `known-defects.invalid` | A finding reference is opaque, not a URL |
| `wildcard-member.json` | `known-defects.invalid` | No member widens a match |

[#31]: https://github.com/OpenTLV/opentlv-probe/issues/31
[#33]: https://github.com/OpenTLV/opentlv-probe/issues/33
[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119
[adapter protocol]: adapter-protocol.md
[report]: report.md
[report declarations]: report.md#known-defect-declarations
[representation]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/test-case-contract.md#representation
[schema]: ../src/opentlv_probe/declarations/schemas/known-defects-2.schema.json
[valid examples]: ../src/opentlv_probe/declarations/examples/2/valid/
[invalid examples]: ../src/opentlv_probe/declarations/examples/2/invalid/
[reviewed example]: ../src/opentlv_probe/declarations/examples/2/valid/reviewed.json
[proposed example]: ../src/opentlv_probe/declarations/examples/2/valid/proposed.json

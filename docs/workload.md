<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Measured workloads

This document specifies version 1 of the workload identity: what a performance
or energy measurement ran, in a form that two measurements can compare ([#93]).
The [energy evidence](energy-evidence.md) and the
[performance evidence](performance-evidence.md) use the same identity.

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Status](#status)
- [Document](#document)
- [Definition](#definition)
- [Measured region](#measured-region)
- [Digest](#digest)
- [Valid workloads](#valid-workloads)
- [Equal workloads](#equal-workloads)
- [Shared use](#shared-use)
- [Versioning](#versioning)
- [Examples](#examples)

## Status

The schema and the examples are published with the package. The function
`read_workload` of the module `opentlv_probe.workload` checks the
[rules](#valid-workloads) ([#94]). The command `opentlv-probe energy` reads the
workload in each [profile](energy-evidence.md#comparing-energy), and the module
`opentlv_probe.performance` the one in each
[measurement](performance-evidence.md#reading-measurements), as does the command
`opentlv-probe performance`. No conformance
report depends on it.

| File | Content |
| --- | --- |
| [`workload-1.schema.json`][schema] | `urn:opentlv:probe:schema:workload:1` |
| [`examples/workload-1/`][examples] | Valid workloads, and refused changes to them |

## Document

A workload is strict JSON with the rules of the Corpus [representation], as a
[known-defect document](known-defects.md#document) is. Every object is closed
except `configuration`, and every member is required. `null` states that
something does not exist.

| Member | Content |
| --- | --- |
| `schema` | `urn:opentlv:probe:schema:workload:1` |
| `name` | A name for people. It has no effect on the identity |
| `digest` | The [identity](#digest) |
| `definition` | The [definition](#definition) |

## Definition

The definition is fixed before anything is measured. It names no
implementation, language, build, platform, or tool.

| Member | Content |
| --- | --- |
| `operation.standard`, `operation.request` | `standard` and `request` as in the [adapter protocol]. `standard` is `null` for an operation without a Corpus standard |
| `operation.semantics` | One line of text that says what one operation does and which result it makes available, for example whether values are copied |
| `outcome` | `accept` or `reject`, the outcome of every operation. Accepted and rejected messages are never in one workload |
| `inputs` | The ordered input mix, 1 to 10,000 inputs. An input that occurs several times is listed several times |
| `warm_up` | How often the whole mix is processed directly before the measured region, possibly 0 |
| `repetitions` | How often the whole mix is processed in the measured region |
| `operations` | The number of inputs times `repetitions` |
| `bytes` | The bytes of all inputs times `repetitions` |
| `region` | The [measured region](#measured-region) |

One operation is one call of the library operation with one input. A call for
each element is part of the operation that its message belongs to.

Each input has:

| Member | Content |
| --- | --- |
| `sha256`, `bytes` | The SHA-256 and the length of the encoded message: what a decoder reads, or what an encoder must produce |
| `configuration` | `normative.configuration` of the case, or `null` when the operation has none |
| `check` | The `check_id` and definition `digest` of the Corpus check, or `null` for an input that is not from the Corpus |

Version 1 describes single-threaded work: one thread executes the measured
region.

## Measured region

The region has every operation of all repetitions. These are always outside it:
process start, builds, adapter transport and JSON, the warm-up, the check that
results are correct, and the output of the measurement.

Four members state whether the region also has other work that cannot always be
separated:

| Member | Work |
| --- | --- |
| `loop` | The loop over the mix and its repetitions |
| `setup` | Creating the reader, writer, or context that an operation uses |
| `result_read` | Reading the result, when the operation does not already do so |
| `release` | Releasing what an operation or its setup allocated |

A collector must show that every operation has the stated `outcome` and the
correct result, but outside the region.

## Digest

`digest` is `sha256:` and the lowercase hexadecimal SHA-256 of the UTF-8
canonical JSON (RFC 8785) of the object with exactly the members `schema` and
`definition` of the document. The Corpus defines its definition digest in the
same way.

The order of the inputs is significant, since caches and branch predictors
depend on it. The order of members and the white space are not.

## Valid workloads

A reader checks these rules in this order. The first that fails gives the code.

| Code | Rule |
| --- | --- |
| `json.*` | The document is strict JSON, with the codes of [known defects](known-defects.md#valid-documents) |
| `workload.unsupported` | `schema` is an identity that the reader knows |
| `workload.invalid` | The document is valid against the schema |
| `workload.count` | `operations` and `bytes` agree with the inputs and `repetitions` |
| `workload.digest` | `digest` agrees with the definition |

A diagnostic has the code, the RFC 6901 JSON Pointer of the contradiction, and a
message. The code and the pointer are stable, and the message is not. A schema
can refuse several values. The pointer then names one of them.

Probe reads at most 16 MiB and refuses a larger document with `workload.size`.
This is a limit of the reader, not of the contract.

A workload without operations is refused, so no value per operation is ever
divided by zero.

## Equal workloads

Two measurements have the same workload exactly when their digests are equal.
Results for different digests must not be compared, ranked, or scaled to each
other. In particular:

- When two runs passed different checks, their mixes differ. Both must be
  measured again with the shared selection. Totals of whole runs are never
  scaled.
- A changed case definition gives another workload, as in the
  [report comparison](report-comparison.md#matching-checks).
- Another warm-up, number of repetitions, or region is another workload, also
  when the values per operation look alike.

## Shared use

The identity says what was measured, and the artifact that has it says how.
Each artifact:

- must have the whole workload document, not only its digest, so that it can be
  checked alone;
- must state the implementation, build, platform, and tools itself;
- should list the checks that were left out of the mix, when the mix comes from
  a Corpus selection. They are not part of the identity;
- must not add members to the workload or change their meaning.

Time and memory are measured without Callgrind, but with the same workload. A
difference in time can thus be read next to the event counts or the energy
estimate for the same work.

## Versioning

Any change of members, values, or the digest needs a new version with its own
schema identity. The identity is covered by the digest, so workloads of
different versions are never equal.

## Examples

`valid/` has a mix of accepted and one of rejected Corpus example messages, and
a mix of invented messages. `invalid.json` lists refused documents. Each entry
has a `rule`, the `base` in `valid/`, a `patch` with operations of [RFC 6902],
and the expected `code` and `pointer`.

[#93]: https://github.com/OpenTLV/opentlv-probe/issues/93
[#94]: https://github.com/OpenTLV/opentlv-probe/issues/94
[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119
[RFC 6902]: https://www.rfc-editor.org/rfc/rfc6902
[adapter protocol]: adapter-protocol.md
[representation]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/test-case-contract.md#representation
[schema]: ../src/opentlv_probe/companion/schemas/workload-1.schema.json
[examples]: ../src/opentlv_probe/companion/examples/workload-1/

<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Adapter protocol

This document specifies version 2 of the protocol between Probe and an
adapter. An adapter is a separate program that runs one implementation
under test, such as a TLV library, and reports what it observes. With this
document, the [JSON Schemas](#published-files), and the
[example transcripts](#example-transcripts), an adapter can be written in
any language without reading Probe source code.

Probe runs adapter sessions as this document specifies, through the
`opentlv-probe run` command and the experimental Python API; see
[Probe's execution controls](#probes-execution-controls). The [report]
records the results and the effective controls.

The key words "must", "must not", "should", and "may" are to be
interpreted as described in [RFC 2119].

## Contents

- [Overview](#overview)
- [Published files](#published-files)
- [Process and streams](#process-and-streams)
- [Probe's execution controls](#probes-execution-controls)
- [Records](#records)
- [Session](#session)
- [Hello](#hello)
- [Handshake](#handshake)
- [Requests](#requests)
- [Responses](#responses)
- [How Probe uses the declaration](#how-probe-uses-the-declaration)
- [Failures](#failures)
- [Versioning and compatibility](#versioning-and-compatibility)
- [Example transcripts](#example-transcripts)
- [Adapter checklist](#adapter-checklist)

## Overview

Probe starts the adapter as a child process and exchanges JSON Lines
records with it: Probe writes to the adapter's standard input, and the
adapter writes to its standard output.

```text
Probe                                     Adapter
  | -- hello (supported versions) -------->  |
  | <------ handshake (version, support) --  |
  | -- request (id, subject, request) ---->  |
  | <------------------ response (id) -----  |
  |    ... one request at a time ...         |
  | -- end of input ----------------------->  |
  |                                  exit 0  |
```

The adapter receives only the subject of a Corpus case and the request of
one assertion. It never receives the expectation, the case ID, or the check
ID, and it reports an observation, never a verdict. Probe compares the
observation with the expectation, as the Corpus [consumer contract]
defines.

## Published files

The files of version 2 are part of the Probe package, so an installed Probe
validates with the same schemas that are published here.

| File | Content |
| --- | --- |
| [`adapter-hello-2.schema.json`][hello schema] | The hello record, `urn:opentlv:probe:schema:adapter-hello:2` |
| [`adapter-handshake-2.schema.json`][handshake schema] | The handshake record, `urn:opentlv:probe:schema:adapter-handshake:2` |
| [`adapter-request-2.schema.json`][request schema] | The request record, `urn:opentlv:probe:schema:adapter-request:2` |
| [`adapter-response-2.schema.json`][response schema] | The response record, `urn:opentlv:probe:schema:adapter-response:2` |
| [`transcripts/2/`][transcripts] | Example sessions, as the bytes on standard input and standard output |

The schemas use JSON Schema Draft 2020-12 and refer only within themselves.
A schema identity has the form
`urn:opentlv:probe:schema:<name>:<version>` and resolves to
`<name>-<version>.schema.json`. The tests validate every record of every
transcript against these schemas in CI.

## Process and streams

- **Start.** Probe starts the adapter directly, without a shell, with the
  program, arguments, environment, and working directory of the test
  execution configuration. They are the same for every request. Probe
  passes no case data through arguments, environment variables, or files.
- **Standard input.** Probe writes records. The adapter must read them as
  they arrive and must not wait for the end of input before it answers.
- **Standard output** is reserved for protocol records. The adapter must
  write nothing else to it: no banner, log line, prompt, or blank line. It
  must route the output of the implementation and its libraries away from
  standard output, and flush standard output after each record.
- **Standard error** is for free-form diagnostics in any encoding. Probe
  never parses it, and nothing written to it affects a result. Probe keeps
  a bounded amount of it for the report and discards the rest.
- **Bounds.** Probe reads both output streams concurrently, so a full
  standard error never blocks standard output, and it bounds each stream
  separately. A record on standard output that exceeds Probe's bound is a
  protocol error. Standard error beyond its bound is discarded and marked
  truncated; that is never an error. The bound values are execution
  controls, which the report records.
- **Timeouts.** Probe limits the time for the handshake, for each response,
  and for the exit after the end of input. The values are execution
  controls, which the report records. On a timeout or a protocol error,
  Probe terminates the adapter and all its descendant processes.
- **Isolation.** The adapter must not read the Corpus or any other source
  of expectations. Each request must be independent: an observation must
  not depend on earlier requests, because Probe may run requests in any
  order and in more than one adapter process.

## Probe's execution controls

This section describes how the current Probe implements the rules above.
The values are defaults of the Python API, `ExecutionControls`, and they
are not part of the protocol: a test execution configuration may change
them, and an adapter must not depend on them.

| Control | Default | Meaning |
| --- | --- | --- |
| Handshake timeout | 30 s | From the start of the adapter to its complete handshake |
| Response timeout | 30 s | From sending a request to its complete response |
| Exit timeout | 10 s | From the end of input to the exit of the adapter and the end of its standard output |
| Record limit | 4 MiB | The bytes of one line of standard output, without its line feed |
| Standard error limit | 64 KiB | The last bytes of standard error that Probe keeps |

- **Concurrency.** Probe writes standard input and reads standard output
  and standard error in separate threads, so an adapter that writes much
  to standard error, or reads its input late, never blocks Probe. Probe
  stops buffering a line of standard output at the record limit and
  reports a protocol error without waiting for its line feed.
- **Process tree.** On Windows, the adapter starts suspended, joins a job
  object that does not permit breakaway, and only then runs, so every
  descendant belongs to the job. On Linux and macOS, the adapter leads a
  new session and process group. When the session ends, Probe kills every
  process left in the job or the process group, also after a successful
  session. On Linux and macOS, a descendant that leaves the process group,
  for example by calling `setsid`, escapes this cleanup, so an adapter
  must not detach its descendants.
- **Exit.** An adapter that exits while one of its descendants keeps
  standard output open is treated as having closed standard output once
  the output it wrote has been read.
- **Environment.** The adapter receives the environment of the test
  execution configuration, or Probe's environment when the configuration
  gives none, and the working directory of the configuration or Probe's.

On request, Probe runs each check in a session of its own, continues in a new
session after a failure, or limits the CPU time and memory of each session, as
[adapter isolation](adapter-isolation.md) specifies. This version of the protocol
applies to each session, and the adapter does not learn about these settings.

## Records

A record is one JSON object on one line:

- **Encoding.** UTF-8 without a byte order mark. A record contains no
  unescaped line feed or carriage return.
- **Termination.** Each record ends with a line feed (U+000A). The adapter
  may write a carriage return immediately before the line feed, as text
  mode streams do on Windows; Probe ignores it. Probe writes line feeds
  only.
- **Strict JSON.** Member names are unique within each object. A number is
  an integer without a fraction, an exponent, or a minus sign on zero,
  within -(2^53 - 1) through 2^53 - 1. Strings contain only Unicode scalar
  values. These are the rules of the Corpus [representation]; values that
  can exceed this range, such as tags and lengths, are strings.
- **Layout.** Whitespace between tokens and the order of members carry no
  meaning. An adapter must parse JSON and must not match the text of a
  record.
- **Closed objects.** Every object that the protocol defines is closed: a
  member that the schema does not define makes the record invalid. The
  domain members inside `configuration`, `input`, and an accepted
  observation are defined by the Corpus domain contract, not by the
  protocol.
- **Type.** The `type` member names the record: `hello`, `handshake`,
  `request`, or `response`.

## Session

A session is the life of one adapter process:

1. Probe starts the adapter and writes a [hello](#hello) record.
2. The adapter selects a protocol version and writes exactly one
   [handshake](#handshake) record.
3. Probe writes one [request](#requests) record at a time, and the adapter
   writes exactly one [response](#responses) record for it. Probe writes
   the next request only after it has read the response.
4. Probe closes the adapter's standard input. The adapter writes nothing
   more to standard output and exits with status 0.

A session may have no requests, for example when the declaration supports
none of the selected checks. Probe may run the requests of one test
execution in more than one session. Each session begins with its own
handshake.

## Hello

The first record on standard input:

```json
{"type": "hello", "versions": [2]}
```

`versions` lists the protocol versions that Probe supports. The adapter
must select the highest version in the list that it supports. If it
supports none of them, it must write nothing to standard output, describe
the problem on standard error, and exit with a nonzero status.

The hello record is the same in every protocol version, so that adapters
and Probe releases of different versions can always negotiate.

## Handshake

The first record on standard output. It selects the version and declares
the adapter, the implementation, its support, and its known limits:

```json
{
  "type": "handshake",
  "version": 2,
  "adapter": {"name": "example-adapter", "version": "1.0.0"},
  "implementation": {"name": "example-library", "version": "2.4.1", "revision": "0123456789abcdef0123456789abcdef01234567"},
  "standards": [
    {
      "ref": "urn:opentlv:corpus:standard:fixed",
      "rules": "flat",
      "request": {"operation": "decode", "strictness": "strict", "view": "sequence"},
      "configurations": true,
      "capabilities": []
    }
  ],
  "limits": {"complete": true, "known": []}
}
```

The example is formatted for reading; on the wire it is one line.

| Member | Content |
| --- | --- |
| `version` | The selected protocol version, `2` |
| `adapter` | `name` and `version` of the adapter, and optionally `revision`, an exact source revision such as a commit |
| `implementation` | `name`, `version`, and optionally `revision` of the implementation under test |
| `standards` | One entry per distinct format, rule set and request descriptor |
| `limits` | The known implementation limits |

Each element of `standards` declares the support for one request. The [asymmetric width example] declares separate configuration schemas for decoding and encoding.

| Member | Content |
| --- | --- |
| `ref` | The format, as `normative.standard.ref` of a case names it |
| `rules` | One registered rule set |
| `request` | One request with `operation`, `strictness`, and `view` |
| `configurations` | A JSON Schema that every supported format configuration satisfies; `true` supports every configuration |
| `capabilities` | The Corpus capability IDs of the format that the implementation has, possibly empty |

- **Configurations.** `configurations` is a JSON Schema Draft 2020-12
  schema, an object or a boolean, which Probe applies to
  `normative.configuration` without knowing the domain. Its references
  must stay within itself, and Probe does not check formats. For example,
  an adapter for Fixed TLV that supports only widths 1, 2, 4, and 8
  declares
  `{"properties": {"tag": {"properties": {"width": {"enum": [1, 2, 4, 8]}}}, "length": {"properties": {"width": {"enum": [1, 2, 4, 8]}}}}}`.
- **Capabilities** are the Corpus capabilities that an assertion can
  `require`. Declare only capabilities that the format registers and that
  the implementation has. An implementation limit is never a capability.
  Fixed TLV registers none, so its list is empty.
- **Limits** describe inputs that the implementation cannot process,
  although the format permits them, such as a maximum value length. They
  are separate from capabilities and from rejections. `known` lists each
  limit with a distinct `id`, with the grammar of an assertion key, and a
  one-line `description`. `complete` states whether the list is complete:
  `true` with an empty list means that the implementation has no known
  limits, and `false` means that the adapter's information is incomplete
  or missing.

## Requests

Each request asks for one observation:

```json
{
  "type": "request",
  "id": "1",
  "standard": {"ref": "urn:opentlv:corpus:standard:fixed", "rules": "flat"},
  "configuration": {"tag": {"width": 1, "byte_order": "big-endian"}, "length": {"width": 8, "byte_order": "big-endian"}},
  "input": {"octets": "10ffffffffffffffff00"},
  "request": {"operation": "decode", "strictness": "strict", "view": "sequence"}
}
```

Besides `type` and `id`, a request has exactly the four members that the
Corpus consumer contract permits, copied unchanged from the case:

| Member | Source in the case |
| --- | --- |
| `standard` | `normative.standard` |
| `configuration` | `normative.configuration` |
| `input` | `normative.input` |
| `request` | The `request` of the assertion |

The adapter never receives `expect` or any part of it, the case ID, the
assertion key, the check ID, `clauses`, `requires`, or anything in
`informative`.

`id` correlates the response with the request. It is 1 to 64 ASCII
letters, digits, `.`, `_`, and `-`, starting with a letter or digit.
Probe assigns it, it is unique within the session, and it reveals nothing
about the case. The adapter must treat it as opaque and return it
unchanged.

The meaning of `configuration`, `input`, and `request` is defined by the
domain contract of the format, such as the Fixed TLV contract for
`urn:opentlv:corpus:standard:fixed`.

## Responses

The adapter answers each request with one response whose `id` is the
request's `id`. `status` selects its form.

### Completed

The implementation was executed, and `observation` holds its outcome:

```json
{"type": "response", "id": "1", "status": "completed", "observation": {"outcome": "accept", "elements": [{"tag": "0102030405060708", "value": "ff"}]}}
{"type": "response", "id": "2", "status": "completed", "observation": {"outcome": "reject", "reason": "truncated.value"}, "native_code": "E_TRUNCATED"}
```

- **Accept.** `outcome` is `accept`, and the other members are the logical
  result in the canonical representation of the domain, exactly as the
  domain contract defines an accepted result. For a Fixed decode, that is
  `elements`. Probe compares it with the expected result by structural
  JSON equality, so a result in any other representation does not match.
- **Reject.** `outcome` is `reject`, and `reason` is the Corpus reason ID
  that the implementation reports, if it reports one. Omit `reason` when
  the implementation gives no reason that maps to a Corpus reason. A
  rejection carries no partial result.

Report a rejection only when the implementation rejects the input as
invalid under the request. An input that exceeds an implementation limit is
[unsupported](#unsupported), not rejected. A failure that is neither, such
as an internal error, is not an observation: the adapter must not report
it as a rejection. It describes the failure on standard error and exits
with a nonzero status, which Probe reports as a crash.

### Unsupported

The implementation cannot perform the request. The check is unsupported:
it is neither a pass nor a fail.

```json
{"type": "response", "id": "3", "status": "unsupported", "cause": "limit", "limit": "value-length", "detail": "declared value length exceeds 65535 octets"}
```

| `cause` | Meaning |
| --- | --- |
| `standard` | The format or rule set cannot be performed |
| `configuration` | The format configuration cannot be performed |
| `request` | The request cannot be performed |
| `limit` | The input exceeds an implementation limit |

With `cause` `limit`, `limit` names the declared limit that the input
exceeds. Omit `limit` when the limit is not one of the declared limits;
naming an undeclared ID is a protocol error. Probe marks a check whose
limit is not declared `undeclared-limit`. With the other causes, the
adapter contradicts its own declaration, because Probe sends only requests
that the declaration supports; Probe reports the conflict.

### Bad request

The adapter cannot interpret the request record, for example because the
configuration has a member that the adapter does not know:

```json
{"type": "response", "id": "4", "status": "bad-request", "detail": "unknown configuration member tag.signed"}
```

A bad request is an execution error, never unsupported, and the session
continues.

### Diagnostics

Every response may carry these members. They are recorded in the report,
but they never affect a status, a verdict, or a reason match:

| Member | Content |
| --- | --- |
| `detail` | A one-line message of 1 to 1024 characters |
| `native_code` | The implementation's own status or error code, 1 to 128 characters |

A response never carries a verdict, an expected result, or a comparison.

## How Probe uses the declaration

Before execution, Probe decides each selected check from the handshake
alone, without domain-specific logic:

1. The check is unsupported when its `normative.standard.ref` is not
   declared, or its `rules`, its `request`, or its `configuration` is not
   supported by the declaration of that format.
2. Otherwise, the check is not applicable when the assertion `requires` a
   capability that the declaration does not list.
3. Otherwise, the check is applicable, and Probe sends its request.

Probe sends a request only for an applicable check, and only for checks
whose results it reports. A declared capability that the format does not
register has no effect. Probe reports the declaration, including the
limits, so that a reviewer can compare it with the results.

## Failures

Probe validates every record that the adapter writes: it must be a strict
JSON record that is valid against the schema of its type in the selected
version and that comes at the right point of the session. These failures
are execution errors. None of them is a rejection or an unsupported check,
and none of them is a pass:

| Failure | Probe's handling |
| --- | --- |
| The adapter cannot be started | The session fails; its checks are not run |
| The adapter writes no handshake, an invalid handshake, a version that hello did not offer, or exits before the handshake | The session fails; its checks are not run |
| The handshake has repeated standard refs or limit IDs, or an invalid or external `configurations` schema | The session fails; its checks are not run |
| A line on standard output is not a valid record, is too long, or is a record that the session does not expect, such as a response with another `id` or one that names an undeclared `limit` | `protocol-error` for the outstanding request; Probe terminates the session |
| No response within the timeout | `timeout`; Probe terminates the session |
| The adapter stops reading standard input before the end of input, so that Probe cannot write a request, but neither exits nor answers | `protocol-error` for that request; Probe terminates the session. Before the handshake, the session fails |
| The adapter exits or closes standard output while a request is outstanding | `crashed` |
| The adapter does not exit, or exits with a nonzero status, after the end of input | Reported as a failure of the session; responses already received are kept |

Requests that Probe did not send in a terminated session are not run in
that session. The [report] defines how each status is recorded and how it
affects the exit code.

## Versioning and compatibility

- **Versions.** The protocol version is a positive integer. A version
  defines the hello record, its own handshake, request, and response
  schemas, and the rules of this document. The schemas of version 2 have
  the identities listed in [published files](#published-files).
- **Negotiation.** Probe offers every version it supports in hello, and the
  adapter selects one. A Probe release may support several versions. The
  changelog lists each version that Probe adds or removes.
- **Incompatible changes.** Because objects are closed, any change to the
  members or meaning of a record, including a new optional member, needs a
  new protocol version. A published version is not changed once a Probe
  release supports it.
- **Toolchain pin.** Use the [tested Probe revision](release-scoped-upgrade.md)
  to obtain protocol 2 schemas, transcripts and the asymmetric-width example.
- **Domains.** The members of `configuration`, `input`, and an accepted
  observation belong to the Corpus format that `standard.ref` names. A new
  domain or format needs no new protocol version, and a new protocol
  version does not change any format.

## Example transcripts

Each example is a pair of files with the exact bytes of one session:
`<name>.stdin.jsonl` holds what Probe writes, and `<name>.stdout.jsonl`
holds what the adapter writes. Probe closes standard input after its last
record. An adapter can replay a transcript by reading the first file and
comparing its standard output with the second.

| Transcript | Shows |
| --- | --- |
| [`decode`][decode transcript] | An adapter that supports every configuration of Fixed TLV and has no known limits; two acceptances and a rejection with a reason and diagnostics |
| [`limits`][limits transcript] | An adapter that restricts the configurations with a schema and declares an incomplete list of limits; an acceptance, a declared limit, and an undeclared limit |

The subjects in the transcripts are those of the Corpus example cases, so
the observations of the `decode` transcript match their expected results.
The adapters and libraries that the transcripts name are fictitious.

## Adapter checklist

- Read records from standard input line by line, and answer each request
  before reading the next.
- Select the highest common version from hello, or exit with a nonzero
  status when there is none.
- Write the handshake first, and declare only the support, capabilities,
  and limits that the implementation has.
- Keep standard output for records only, and flush it after each record.
  Send logs and library output to standard error.
- Return the request `id` unchanged.
- Report acceptances in the canonical representation of the domain, and
  rejections without a partial result.
- Report an implementation limit as unsupported, not as a rejection.
- Never report a verdict, and never read expectations.
- Exit with status 0 at the end of input.

[RFC 2119]: https://www.rfc-editor.org/rfc/rfc2119
[consumer contract]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/architecture.md#consumer-contract
[report]: report.md
[representation]: https://github.com/OpenTLV/opentlv-corpus/blob/main/docs/test-case-contract.md#representation
[hello schema]: ../src/opentlv_probe/protocol/schemas/adapter-hello-2.schema.json
[handshake schema]: ../src/opentlv_probe/protocol/schemas/adapter-handshake-2.schema.json
[request schema]: ../src/opentlv_probe/protocol/schemas/adapter-request-2.schema.json
[response schema]: ../src/opentlv_probe/protocol/schemas/adapter-response-2.schema.json
[transcripts]: ../src/opentlv_probe/protocol/transcripts/2/
[decode transcript]: ../src/opentlv_probe/protocol/transcripts/2/decode.stdin.jsonl
[limits transcript]: ../src/opentlv_probe/protocol/transcripts/2/limits.stdin.jsonl

[asymmetric width example]: ../src/opentlv_probe/protocol/examples/asymmetric-widths.json

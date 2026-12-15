<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Described Probe in the README as the planned generic Corpus test runner, with its responsibilities, Python 3.11+ baseline, command-line interface, experimental and unstable Python API, test execution steps, and exit codes, and stated that none of it is implemented yet. (#17)
- Recorded the development readiness of the repository in the governance record, with the clean-checkout and hosted check evidence, the signatures and merge parents of every commit on `main`, the deferred release prerequisites, the Workspace integration status, and the design decisions outside the bootstrap. (#10)
- Recorded the active `main` ruleset in the governance record, with its verified configuration, effective rules, required check sources, and the negative enforcement tests deliberately left untested. (#9)
- Recorded the dependency and code security settings in the governance record from dated settings screenshots, including CodeQL default setup for the GitHub Actions workflows, which replaces the earlier CodeQL deferral. (#8)

### Added

- Pinned the 18 reviewed Fixed conformance checks, verified the installed CLI against a scripted adapter, and documented the Corpus, adapter protocol and report schema pins for TestLab. (#20)
- Added the `opentlv-probe run` command and generic evaluation to the experimental Python API: `run` runs the selected checks in one adapter session with configurable handshake, response, and exit timeouts, evaluates each observation by structural equality of the canonical JSON and permitted alternatives, reports the reason match of rejections as exact, ancestor, mismatch, or unavailable separately from the verdict, records differences as JSON Pointer changes, and writes a JSON report, also for failed executions and unusable collections but never one that is invalid against its schema, that keeps execution status, conformance verdict, reason match, finding disposition, and CI result separate and records check IDs, definition digests, expectations, responses with diagnostic-only `native_code`, undeclared limits, support conflicts, versions, effective controls, reproduction information, and selected, attempted, and judged counts per implementation; published version 1 of the report schema, `urn:opentlv:probe:schema:report:1`, and its specification in `docs/report.md`; the exit code is 0 for a successful judged execution, 1 for a failed execution or insufficient evidence, including zero judged checks, Corpus defects, and support conflicts, 2 for misuse, and 3 for an unresolved mismatch, with failure taking precedence; added evaluation, report, and stub adapter tests that inject only wrong observations. (#21)
- Added bounded adapter execution to the experimental Python API: `execute` starts an adapter without a shell and runs one session of protocol version 1, with a handshake that populates the support declaration, per-edition capabilities and configuration schemas in the support decision, opaque request IDs and requests limited to the subject, refusal of checks that do not match an assertion of their loaded case or belong to an invalid case, strict validation and correlation of every record, a protocol error when standard input cannot be written, concurrent bounded reading of standard output and standard error, timeouts for the handshake, each response, and the exit, cleanup of the whole process tree through a job object on Windows and a process group on Linux and macOS, and a session result with the effective controls and detailed statuses that separate protocol errors, crashes, timeouts, harness errors, and checks that were not run; added a Probe-owned stub adapter and tests for each failure path, stream pressure, and descendant cleanup. (#18)
- Specified version 1 of the JSON Lines adapter protocol in `docs/adapter-protocol.md`, with version negotiation, a handshake that declares adapter and implementation identity, supported editions, rule sets, requests, configurations, capabilities, and known implementation limits, requests limited to the four permitted subject and request members with opaque correlation IDs, completed, unsupported, and bad-request responses with diagnostic-only `native_code`, stream, failure, and compatibility rules; published its hello, handshake, request, and response JSON Schemas and two example transcripts in the package, and added tests that validate every transcript record and session in CI. (#19)
- Added the installable `opentlv-probe` Python package with the `select` command and an experimental Python API, which load one collection of a pinned Corpus snapshot offline, read only regular files below the snapshot root and refuse every symbolic link or junction inside it, reject invalid schemas, registry entries, lifecycle logs, and cases as Corpus defects, verify definition digests with an independent RFC 8785 implementation, project the lifecycle log, select active cases by default and deprecated cases only on request, never select invalid cases, and decide generic support and applicability; added `jsonschema` as the runtime dependency, the hash-locked `requirements-test.txt`, unit tests against the Corpus v0.1.0 digest vectors and lifecycle examples, and a test step in the `quality` job. (#22)
- Documented the repository governance record with the verified repository settings, commit signatures, hosted checks, and remaining limitations. (#3)
- Added the `quality` and `workflow-analyzers` CI workflows, which run the local checks and check every workflow with actionlint and zizmor, and monthly Dependabot version updates. (#7)
- Added pinned contributor tools and pre-commit checks for repository hygiene, executable files, whitespace and line endings, JSON, TOML, YAML, Markdown, and REUSE licensing metadata. (#6)
- Added editor, line ending, and ignore rules for every platform. (#5)
- Documented the repository scope and status, development, licensing, and continuous integration. (#4)

[Unreleased]: https://github.com/OpenTLV/opentlv-probe/commits/main

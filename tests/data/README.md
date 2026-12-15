<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Test data

## Pinned Corpus snapshot

`corpus-0.1.0/` holds the files of the [OpenTLV Corpus] release `v0.1.0`
that the tests load as a snapshot. The tag points to commit
`30fff6a44aaa0060433bd59714fa09b3007d597d`. Each file is an unmodified copy
of the file at the same path in that release:

| Path | Contents |
| --- | --- |
| `registry.json` | The registry |
| `lifecycle.json` | The conformance lifecycle log, without events |
| `schemas/` | The case, Fixed edition 1 payload, registry, and lifecycle log schemas |
| `examples/cases/` | The three example cases |
| `examples/lifecycle.json` | The example lifecycle log, with a correction and a deprecation |

The release has no conformance cases, so its conformance collection is
empty. The example collection carries the published
[digest vectors] and lifecycle bindings that the tests verify. Example cases
are never conformance evidence. The other files of the release, such as the
documentation and the contributor checks, are not needed and not copied.

The files are copied with their copyright and license, MIT, as
`REUSE.toml` records.

### Changing the pin

1. Choose a Corpus release tag and resolve its commit:
   `git ls-remote https://github.com/OpenTLV/opentlv-corpus refs/tags/<tag>^{}`.
2. Replace the directory with a directory named after the release, copying
   each file unchanged from that commit, for example with
   `git show <tag>:<path>`. Copy every file in the table above, and the
   case files of every domain directory once conformance cases exist.
3. Update the paths in `REUSE.toml`, the `SNAPSHOT` path in
   `tests/helpers.py`, and this file.
4. Compare the digest vectors and lifecycle examples of the release's
   universal test case contract with the expected values in the tests, and
   update them only from the published contract.
5. Run the tests and the other local checks, and record the result in the
   pull request.

## Synthetic data

Tests that need data the release does not contain, such as invalid
documents, lifecycle events, or a second domain, edit a temporary copy of
the snapshot. Lifecycle tests use the published digests of the example
cases. Only tests of lifecycle mechanics on synthetic cases compute a
digest with Probe; tests of the digest itself compare with published
values.

[OpenTLV Corpus]: https://github.com/OpenTLV/opentlv-corpus
[digest vectors]: https://github.com/OpenTLV/opentlv-corpus/blob/v0.1.0/docs/test-case-contract.md#digest-vectors

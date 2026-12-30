<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Upgrade to the release-scoped Corpus

Use Corpus v0.3.0 (`563737252b6b2753160b0e2ddfb1acd3bb0eef62`) with the Probe
revision that contains this guide. Its conformance collection has 1,969 active cases and
2,457 checks:

| Format | Cases | Checks | Requests |
| --- | ---: | ---: | ---: |
| Fixed TLV | 1,173 | 1,596 | 14 |
| BER-TLV | 796 | 861 | 10 |

The workflow tests compare the count of each request with these totals. With a scripted
adapter, they replay all 14 Fixed TLV requests on the example collection, and run all 861
BER-TLV checks.

## Choose a toolchain

These pairs were tested together:

| Corpus | Layout and content | Probe |
| --- | --- | --- |
| v0.3.0, `563737252b6b2753160b0e2ddfb1acd3bb0eef62` | Release-scoped, Fixed TLV and BER-TLV | The revision that contains this guide |
| `44a0a7e36f51ed8c184e5421658b55aca58b0a82` | Release-scoped, Fixed TLV only | `b5349febe0e3ea05a9d6ae0d383b33e5fb4ef1f4` |
| `cdae3e72d27352200f5e15d0036792328e6eb1a9` | Numbered, all 14 Fixed TLV requests | `4aa412a7dbb5371dc606980f51f619b266b8b82b` |
| v0.2.0, `ec448c7021138d6cb1159bcf07990ad88a4dead6` | Numbered, for published runs | v0.1.0, `e216e60f4790777e44b1ae5d013dd9c90da312bf` |

The Fixed TLV cases and their digests are the same in v0.3.0 and `44a0a7e`, but the
snapshot digest and the registry differ. Reports of these two revisions therefore cannot
be compared with each other, and a known-defect declaration for the older snapshot is
`stale` until it is reviewed again.

To stay on an older pair, keep the adapter, declaration file and report with that run.
To move, produce new evidence with the following steps.

1. Check out the Corpus release named above. Keep both collections, the registry,
   lifecycle logs and all files in `schemas/` together. Probe rejects a mixed layout
   before starting an adapter, including a numbered identity in an unselected case.
2. Select protocol 2. Declare the format URN, one rule set and one complete request
   for each configuration schema and capability list. Test a read width that writing
   does not support. See the [machine-readable example](../src/opentlv_probe/protocol/examples/asymmetric-widths.json).
3. Select by full descriptor. For example, append
   `--request urn:opentlv:corpus:standard:fixed flat lookup strict last` to
   `select` or `run`. Repeat the option to select a union. Issue #53 should
   use these descriptors for its selection groups.
4. Save a fresh report and inspect its group counts. The manifest covers every case
   file in both collections, both logs, registry and schemas. Each hash uses the raw
   bytes. Archives can verify the same content without Git metadata.
5. Review each known defect against the new observation. In declaration version 2
   record the check ID, definition digest, five-part `descriptor` and
   `snapshot_sha256` from the reviewed run. The Corpus migration events provide
   digest pairs for review. Probe never rewrites a declaration.
6. Run `check`, `preflight`, then `replay` with the original input bytes and supplied
   adapter command. Use `compare --baseline ... --candidate ...` on version 5 reports.
   Comparison requires matching registry and schema hashes. A changed definition
   stays visible as a separate entry. An unjudged check cannot establish agreement.

The Corpus [migration table](https://github.com/OpenTLV/opentlv-corpus/blob/v0.3.0/docs/migration-0.3.0.md#requests-and-expected-counts)
gives the expected counts for every Fixed TLV request, and its
[coverage audit](https://github.com/OpenTLV/opentlv-corpus/blob/v0.3.0/docs/ber-coverage-audit.md) those for BER-TLV. To verify the pair from an installed
Probe checkout, set `OPENTLV_CORPUS` to the pinned directory and run
`python -m unittest discover -s tests -p test_release_contract.py -v`.

<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Upgrade to the release-scoped Corpus

Use Corpus commit `44a0a7e36f51ed8c184e5421658b55aca58b0a82` with Probe
commit `4e5bf82a6d51334c2607b95ed1d46e794321b775`. The pinned conformance inventory has 1,173 active cases and
1,596 checks. The workflow tests verify the 14 request counts independently
and replay all 14 requests using the example collection and a scripted adapter.

## Choose a toolchain

For published runs on the numbered layout, keep Probe v0.1.0
(`e216e60f4790777e44b1ae5d013dd9c90da312bf`) and Corpus v0.2.0
(`ec448c7021138d6cb1159bcf07990ad88a4dead6`). For all 14 numbered requests,
use Corpus `cdae3e72d27352200f5e15d0036792328e6eb1a9` with Probe
`4aa412a7dbb5371dc606980f51f619b266b8b82b`. Keep the adapter, declaration
file and report with that run. To move, produce new evidence with the following steps.

1. Check out the full Corpus commit named above. Keep both collections, the registry,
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

The Corpus [migration table](https://github.com/OpenTLV/opentlv-corpus/blob/44a0a7e36f51ed8c184e5421658b55aca58b0a82/docs/migration-0.3.0.md#requests-and-expected-counts)
gives the expected counts for every request. To verify the pair from an installed
Probe checkout, set `OPENTLV_CORPUS` to the pinned directory and run
`python -m unittest discover -s tests -p test_release_contract.py -v`.

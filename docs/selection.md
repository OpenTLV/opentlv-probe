<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Selecting checks

`opentlv-probe select` lists the checks of a selection, and `opentlv-probe run` runs
them. `opentlv-probe plan` records them in an [execution plan](execution-plan.md). All
three commands and the [Python API](#python-api) use the same policy. Without a
filter, they select every check of every active case.

For example, this lists the BER-TLV checks that have the tag `nested` or `constructed`:

```sh
opentlv-probe select --corpus path/to/opentlv-corpus --format urn:opentlv:corpus:standard:ber --tag nested --tag constructed
```

## Filters

| Option | `SelectionPolicy` | Applies to | Matches | Known values |
| --- | --- | --- | --- | --- |
| `--case ID` | `case_ids` | Case | The case ID | Cases of the collection |
| `--format FORMAT_URN` | `formats` | Case | `normative.standard.ref` | Formats in `registry.json` |
| `--rules RULES` | `rules` | Case | `normative.standard.rules` | Rule sets of any format in `registry.json` |
| `--tag TAG` | `tags` | Case | One of `informative.tags` | Tags of the usable cases of the collection |
| `--request FORMAT_URN RULES OPERATION STRICTNESS VIEW` | `requests` | Check | All five parts together | Not checked |
| `--required-capability CAPABILITY` | `required_capabilities` | Check | One of the check's `requires` | Capabilities in `registry.json` |

- **Repeated values are alternatives.** `--tag a --tag b` selects cases with `a`, `b`,
  or both.
- **Different filters must all match.** `--format F --tag a` selects cases of `F` that
  have `a`.
- **Case or check.** A filter for cases keeps or drops all checks of a case. A filter for
  checks can keep some checks of a case and drop others.
- **Missing metadata.** A case without tags matches no `--tag`, and a check without
  `requires` matches no `--required-capability`.
- **Order.** The checks are always in ascending order of their ID. The order and
  repetition of options have no effect.

A required capability is what the Corpus requires for a check. It says nothing about
the adapter: Probe still decides from the handshake whether a check is unsupported or
not applicable, and reports it as such. Corpus v0.3.0 registers no capabilities, so
every `--required-capability` is unknown there.

Tags are informative. The definition digest of a case does not cover them, so they can
change between Corpus revisions without a changed digest. The snapshot digest covers
them.

## Lifecycle and unusable cases

No filter overrides these rules:

- Deprecated cases need `--include-deprecated`, also when a filter matches them.
- Invalid cases and unusable cases are never selected.

Standard error and the report list the excluded cases that the filters for cases
match. The metadata of an unusable case cannot be trusted, so only `--case` leaves such
a case out of the list. Filters for checks do not change the list.

## Invalid, unknown, and empty

| Input | `select` | `run` | Python API |
| --- | --- | --- | --- |
| A value with an invalid form | Exit code 2 | Exit code 2, no adapter, no report | `SelectionPolicy` raises `ValueError` |
| An unknown value, also beside a known one | Exit code 2 | Exit code 2, no adapter, no report | `Selection.unknown` has the case IDs, and `Selection.unknown_filters` the others as pairs of name and value |
| Known values that select no check | Exit code 1 | Exit code 1 with the reason `no-judged-checks` | `Selection.checks` is empty |

A `--request` that no check has is not unknown. It selects nothing.

## Reports

The [report](report.md#document) has no member for these filters. When one is used,
`selection` records what it selected:

- `selection.cases` has the matching cases that have a selected check or are excluded.
- `selection.requests` has the `--request` values, or with `--required-capability` the
  requests of the selected checks.

The report then equals that of a run with these `--case` and `--request` options, apart
from the recorded command line, which keeps the filters. [Replay](replay.md) and
[comparison](report-comparison.md) use it like any other report. There are two limits:

- **Same request, other capabilities.** When a recorded case has another check with a
  recorded request but without the capability, the record selects more checks than the run
  had. A full replay is then refused with a changed selection. Name a check with
  `--check` instead.
- **Nothing matched.** When no case is selected or excluded, `selection.cases` and
  `selection.requests` have only the values of `--case` and `--request`, and
  `selection.checks` is 0.

## Python API

```python
from opentlv_probe import SelectionPolicy, load_snapshot, select

snapshot = load_snapshot("path/to/opentlv-corpus")
policy = SelectionPolicy.of(
    formats=["urn:opentlv:corpus:standard:ber"],
    tags=["nested", "constructed"],
)
selection = select(snapshot, policy)
```

Check `selection.unknown` and `selection.unknown_filters` before a run. `select` does
not raise an error for them.

<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Compare saved reports

This guide shows how to compare saved [reports](report.md) of several
implementations, versions, and platforms with `opentlv-probe compare`, how to
read the result, and how [TestLab](#use-in-testlab) can use it. The
[report comparison](report-comparison.md) specification defines every rule.

The examples use saved reports in `tests/data/comparisons/workflows/`. Alpha,
Beta, and Gamma are invented implementations. Probe's stub adapter gave their
observations, so they describe no real library. The test
`tests/test_comparison_guide.py` runs every example and compares its exit code
and output with this guide.

## Before you start

[Install Probe](development.md#run-the-tests) and run the commands from the
Probe checkout. A comparison only reads the reports: it needs no Corpus, no
adapter, and no network.

| Report | Implementation | Platform | What it shows |
| --- | --- | --- | --- |
| `alpha-1-linux.json` | Alpha 1.0 | `linux` | 5 judged checks, one of them a finding |
| `alpha-1-windows.json` | Alpha 1.0 | `win32` | The same evidence on another platform |
| `alpha-1-known.json` | Alpha 1.0 | `linux` | The same evidence with a declaration for the finding |
| `alpha-2-linux.json` | Alpha 2.0 | `linux` | A fix, a new finding, a less specific reason, and lost support |
| `beta-macos.json` | Beta 5 | `darwin` | Another implementation, in a report of version 1 |
| `beta-revised.json` | Beta 5 | `darwin` | 3 cases of a Corpus with a changed definition |
| `gamma-linux.json` | Gamma 1 | `linux` | Declared support, but no judged check |

The checks are those of the cases `demo.flat.000002` to `000005`, `000007`, and
`000009`. No run supports the configuration of the last one.

## Choose the mode

- Use `--peers` when no report is the reference, for example for several
  implementations or platforms. The order of the reports has no effect.
- Use `--baseline` and `--candidate` when you ask what changed, for example
  between two releases. Only this mode reports regressions and improvements.

Always read the number of shared judged checks before the result. All
agreement is only about these checks.

## Two platforms

```sh
opentlv-probe compare --peers tests/data/comparisons/workflows/alpha-1-linux.json tests/data/comparisons/workflows/alpha-1-windows.json --json platforms.json --markdown platforms.md
```

Exit code 0. Standard error has the coverage and the result:

```text
coverage: 5 shared judged checks; selected in each run: 6, 6
comparison: equal; reasons: none
```

`equal` is not a pass. Both runs have the same finding, `demo.flat.000003/decode`,
with the shared verdict `all-fail`. One check of the 6 was judged by neither run.

## Two implementations

```sh
opentlv-probe compare --peers tests/data/comparisons/workflows/alpha-1-linux.json tests/data/comparisons/workflows/beta-macos.json --json implementations.json --markdown implementations.md
```

Exit code 0.

```text
coverage: 5 shared judged checks; selected in each run: 6, 6
comparison: different; reasons: observation-differs, reason-match-differs
```

Every verdict is the same, but three checks need a closer look:

| Check | Alpha 1.0 | Beta 5 | Meaning |
| --- | --- | --- | --- |
| `demo.flat.000003/decode` | Accepts, `fail` | Accepts the same, `fail` | `all-fail`, `identical`. They agree, and neither conforms |
| `demo.flat.000004/decode` | `truncated.value`, `exact` | `truncated`, `ancestor` | `all-pass`, `reason-only`. Both reject correctly, and Beta reports a less specific reason |
| `demo.flat.000007/decode` | Rejects, `pass` | Accepts, `pass` | `all-pass`, `different`. The Corpus permits both results |

The runs also differ in their platform. The comparison cannot tell whether the
implementation or the platform causes a difference. To find out, compare runs in
which only one of them differs.

## Two versions

```sh
opentlv-probe compare --baseline tests/data/comparisons/workflows/alpha-1-linux.json --candidate tests/data/comparisons/workflows/alpha-2-linux.json --json versions.json --markdown versions.md
```

Exit code 0.

```text
coverage: 4 shared judged checks; selected in each run: 6, 6
comparison: different; reasons: support-differs, verdict-differs, observation-differs, reason-match-differs
```

| Check | Change | Explanation |
| --- | --- | --- |
| `demo.flat.000002/decode` | `regression` | `pass` became `fail` |
| `demo.flat.000003/decode` | `improvement` | `fail` became `pass` |
| `demo.flat.000004/decode` | `unchanged`, `less-specific` | It still passes, with an ancestor of the expected reason |
| `demo.flat.000005/decode` | `support-lost` | `pass` became `unsupported`. This is not a regression, and the check is no longer shared |
| `demo.flat.000007/decode` | `unchanged` | The same observation |
| `demo.flat.000009/decode` | `not-judged` | Unsupported in both runs |

`ci-differs` is not among the reasons, because each run has one unresolved
finding. Equal CI results do not mean equal evidence.

## A change of policy

The known-defect declarations of the second run are the only difference:

```sh
opentlv-probe compare --baseline tests/data/comparisons/workflows/alpha-1-linux.json --candidate tests/data/comparisons/workflows/alpha-1-known.json --json policy.json --markdown policy.md
```

Exit code 0.

```text
coverage: 5 shared judged checks; selected in each run: 6, 6
comparison: different; reasons: disposition-differs, ci-differs
```

The finding changed to `now-known`, and the CI result from `mismatch` to
`success`. Its verdict is still `fail`, so there is no improvement.

## A changed definition and fewer cases

```sh
opentlv-probe compare --peers tests/data/comparisons/workflows/beta-macos.json tests/data/comparisons/workflows/beta-revised.json --json overlap.json --markdown overlap.md
```

Exit code 0. The first number belongs to `beta-revised.json`, because Probe
sorts peers itself:

```text
coverage: 1 shared judged check; selected in each run: 3, 6
comparison: different; reasons: definition-changed, check-missing, ci-differs
```

- `demo.flat.000002/decode` has another definition in each run, so it gives two
  entries. They are not compared, although both runs passed.
- Five checks are missing from one of the runs. Their entries say why.
- The only shared judged check does not differ. The CI results do, because each
  is about all checks of its own run, also those that are not shared.

## No shared check

Gamma declares support for the edition, but reports a limit for every request:

```sh
opentlv-probe compare --peers tests/data/comparisons/workflows/alpha-1-linux.json tests/data/comparisons/workflows/gamma-linux.json --json nothing.json --markdown nothing.md
```

Exit code 0.

```text
coverage: 0 shared judged checks; selected in each run: 6, 6
comparison: no-evidence; reasons: no-shared-judged-checks, support-differs, ci-differs
```

`no-evidence` is neither agreement nor disagreement. Declared support is never
counted as a pass.

## Three or more reports

```sh
opentlv-probe compare --peers tests/data/comparisons/workflows/beta-macos.json tests/data/comparisons/workflows/alpha-2-linux.json tests/data/comparisons/workflows/alpha-1-linux.json --json three.json --markdown three.md
```

Exit code 0.

```text
coverage: 4 shared judged checks; selected in each run: 6, 6, 6
comparison: different; reasons: support-differs, verdict-differs, observation-differs, reason-match-differs
```

Each `groups` member lists the runs that made the same observation. For
`demo.flat.000003/decode`, Alpha 1.0 and Beta are one group and both fail, and
Alpha 2.0 is alone and passes. The larger group is not right because it is
larger: only the Corpus expectation decides the verdict.

A check that one run did not judge is not shared by any of them. For more shared
checks, compare fewer reports.

## Reports that cannot be compared

No output is written for these reports, and the exit code is 1.

A report with a duplicate check contradicts itself:

```sh
opentlv-probe compare --peers tests/data/comparisons/workflows/beta-macos.json tests/data/comparisons/workflows/refused-duplicate.json --json refused-duplicate.json
```

Exit code 1. Standard error locates each contradiction, among them
`report.identity: /implementations/0/checks/1/check_id`.

The CI result of a report with several sessions belongs to none of them alone:

```sh
opentlv-probe compare --peers tests/data/comparisons/workflows/beta-macos.json tests/data/comparisons/workflows/refused-sessions.json --json refused-sessions.json
```

Exit code 1, with `the report has 2 sessions`.

Example cases are not conformance evidence, so they are not compared with it:

```sh
opentlv-probe compare --peers tests/data/comparisons/workflows/beta-macos.json tests/data/comparisons/workflows/refused-example.json --json refused-example.json
```

Exit code 1, with `the report has the collection example`.

## Read the artifact in a program

Programs must read the JSON artifact and not the Markdown summary. This example
lists the changes between the two versions and follows the location of each
check back to its source report:

```python
import json
from pathlib import Path

comparison = json.loads(Path("versions.json").read_bytes())
reports = [json.loads(Path(run["report"]["path"]).read_bytes()) for run in comparison["runs"]]
print(f"{comparison['totals']['shared_judged']} of {comparison['totals']['entries']} checks are shared and judged")
for entry in comparison["entries"]:
    change = entry["change"]["change"]
    if change in ("unchanged", "not-judged"):
        continue
    verdicts = []
    for report, run in zip(reports, entry["runs"]):
        if run["state"] != "present":
            verdicts.append(run["state"])
            continue
        source = report
        for part in run["pointer"].split("/")[1:]:
            source = source[int(part)] if isinstance(source, list) else source[part]
        assert (source["check_id"], source["digest"]) == (entry["check_id"], entry["digest"])
        verdicts.append(source["verdict"])
    print(f"{change}: {entry['check_id']}: {' -> '.join(verdicts)}")
```

It prints:

```text
4 of 6 checks are shared and judged
regression: demo.flat.000002/decode: pass -> fail
improvement: demo.flat.000003/decode: fail -> pass
support-lost: demo.flat.000005/decode: pass -> unsupported
```

The recorded path is the one given to `compare`. For reports from other people,
check the `sha256` of the run, and treat every text as
[untrusted data](report-reader.md#text-from-the-report).

## Use in TestLab

[OpenTLV TestLab] runs concrete libraries through Probe and keeps their reports.
It can compare them without an evaluator of its own:

| Probe | TestLab |
| --- | --- |
| Matching, coverage, compared values, and changes | Adapters, pins, runs, and the retained reports |
| The comparison artifact and its Markdown summary | Which reports are compared, and in which mode |
| | The interpretation, the triage of findings, and any CI gate |

1. Run each adapter with `opentlv-probe run` as before, on the same Corpus pin
   and with the same selection. Keep every report unmodified, also of a run that
   failed.
2. Name the reports by implementation, version, and platform, and compare them
   from one fixed directory with relative paths. The artifact records the paths
   as given, so other paths give other bytes.
3. Compare one difference at a time:

   ```sh
   # One implementation on two platforms
   opentlv-probe compare --peers reports/first-1.0-linux.json reports/first-1.0-windows.json --json platforms.json --markdown platforms.md
   # Two implementations on one platform
   opentlv-probe compare --peers reports/first-1.0-linux.json reports/second-3.1-linux.json --json implementations.json --markdown implementations.md
   # Two releases of one implementation
   opentlv-probe compare --baseline reports/first-1.0-linux.json --candidate reports/first-1.1-linux.json --json releases.json --markdown releases.md
   ```

4. Keep the artifact together with the source reports. It records their
   SHA-256, so a reader can verify the inputs and repeat the comparison.
5. Publish an interpretation with the number of shared judged checks and the
   `selected` count of each run. Take a difference to the triage only from the
   source report. A comparison is not a finding.

The Probe that compares can be newer than the one that made the reports. It
accepts report versions 1 to 3, so reports of Probe v0.1.0 can be compared
without running an adapter again. `compare` itself is not part of v0.1.0.

The names under `reports/` are placeholders, so no test runs these three
commands.

### Continuous integration

The exit code of `compare` never depends on the result, so a step that runs it
fails only when the comparison cannot be made. Keep the exit code of `run` as the
conformance gate. A gate on a comparison is a policy of TestLab: it must read
the artifact, and should treat `no-evidence`, `incomplete`, and `incomparable`
entries as missing evidence, never as agreement.

## Limitations

- The examples are synthetic. They verify the comparison and say nothing about
  a real implementation or platform.
- A report records neither the architecture nor the compiler or the build of an
  implementation, so a comparison cannot name the cause of a difference. See
  [platforms](report-comparison.md#platforms).
- Shared judged checks can be a small and biased part of each run. Two runs
  that agree on them can differ everywhere else.
- A new Corpus revision can change digests. Checks with a changed definition
  are excluded, not mapped to each other. Run both sides on one Corpus pin for
  a full comparison.
- One run does not show whether a result is stable. Use a
  [replay](replay-guide.md) to repeat it.
- There are no equivalence rules for a domain, so observations that differ only
  in their form are `different`.

### Downstream follow-ups

These steps belong to TestLab and are not part of Probe:

- pin a Probe release that has `compare`;
- replace its own joins of reports by check ID and digest with the artifact;
- decide which comparisons its CI makes and retains, and whether any of them is
  a gate;
- publish the interpretation of comparisons between concrete libraries.

[OpenTLV TestLab]: https://github.com/OpenTLV/opentlv-testlab

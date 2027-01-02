<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Developing OpenTLV Probe

This guide takes a contributor from a clean checkout to passing local
checks and a ready pull request. It applies only to OpenTLV/opentlv-probe.
The shared [contribution guidelines] define branch names, commit messages,
pull requests, labels, and changelog entries for every OpenTLV repository.

Probe is a Python package in `src/opentlv_probe/`, tested with `unittest`
from the standard library. Two separate hash-locked environments serve
development: the contributor tools that check the repository's files, and
Probe itself with its runtime dependencies for the tests. The contributor
tools are not dependencies of Probe.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/opentlv_probe/` | The Probe package: command-line interface, snapshot boundary, loader, digest, lifecycle projection, selection, [execution plans](execution-plan.md), support decisions, adapter protocol records, bounded adapter execution in one or more sessions, [parallel groups of a plan](execution-plan.md#run-a-plan), evaluation, known-defect declarations and their matching, the CI policy, reports, the offline report reader with its views, the verification of recorded evidence, the replay of a recorded run, the comparison of saved reports, the reader of [Callgrind profiles](energy-evidence.md#reading-profiles) with the [estimate and comparison of energy](energy-evidence.md#comparing-energy), and the reader of [time and memory measurements](performance-evidence.md#reading-measurements) with their [comparison](performance-evidence.md#comparing-measurements) |
| `src/opentlv_probe/protocol/` | The JSON Schemas and example transcripts of the [adapter protocol](adapter-protocol.md) |
| `src/opentlv_probe/report/` | The JSON Schemas of the [report](report.md) versions |
| `src/opentlv_probe/execution_plan/` | The JSON Schema of the [execution plan](execution-plan.md) |
| `src/opentlv_probe/comparison/` | The JSON Schemas of the [report comparison](report-comparison.md#comparison-artifact), the [energy comparison](energy-evidence.md#energy-comparison-artifact), and the [performance comparison](performance-evidence.md#performance-comparison-artifact) |
| `src/opentlv_probe/declarations/` | The JSON Schema and examples of the [known-defect declaration contract](known-defects.md) |
| `src/opentlv_probe/companion/` | The JSON Schemas and examples of the [measured workload](workload.md), of the [Callgrind profile and energy calibration](energy-evidence.md), and of the [performance measurement](performance-evidence.md) |
| `tests/` | Tests and Probe-owned stub responses for the external Corpus snapshot |
| `scripts/` | The release asset tool, which builds, verifies, and attaches the release assets; see [releasing](releasing.md) |
| `pyproject.toml` | Package metadata, the runtime dependency, and the command entry point |
| `docs/` | The adapter protocol, [adapter isolation, continuation, and resource limits](adapter-isolation.md), [selection](selection.md), [execution plan](execution-plan.md), report, offline report reader, replay, report comparison, known-defect declaration, [workload](workload.md), [energy evidence](energy-evidence.md), and [performance evidence](performance-evidence.md) specifications, the replay, comparison, [energy](energy-guide.md), and [performance](performance-guide.md) guides, the execution boundary, contributor and release documentation, and the governance record |
| `LICENSES/` | License texts referenced by the SPDX metadata |
| `.github/` | Workflows, including Full CI and the Release workflow, and Dependabot configuration |

## Prerequisites

- [Git](https://git-scm.com/).
- CPython 3.11, 3.12, 3.13, or 3.14 with `pip` and `venv`. CI uses
  CPython 3.11, the oldest release that Probe and every pinned tool
  support. CPython 3.15 is not supported yet: `pyjson5` 2.0.1, a dependency
  of PyMarkdown, publishes no wheels for it, so the lock does not install.
- Network access to GitHub to clone, and to PyPI to install the pinned
  contributor tools and Probe's locked dependencies. The checks and the
  tests themselves run offline.

On Windows, the `python` command can be an alias that opens the Microsoft
Store. Use the `py` launcher described in [Using Python on Windows] if
`python --version` does not print a version. On Debian and Ubuntu, install
the `python3-venv` package, or the package for the specific version, such
as `python3.11-venv`.

## Set up a clean checkout

Clone the repository and check the interpreter:

```sh
git clone https://github.com/OpenTLV/opentlv-probe.git
cd opentlv-probe
python --version
```

Create a virtual environment in `.venv/`, which Git ignores, and activate
it:

| Shell | Commands |
| --- | --- |
| Linux and macOS | `python -m venv .venv` then `. .venv/bin/activate` |
| Windows PowerShell | `python -m venv .venv` then `.venv\Scripts\Activate.ps1` |
| Windows Command Prompt | `python -m venv .venv` then `.venv\Scripts\activate.bat` |
| Git Bash on Windows | `python -m venv .venv` then `. .venv/Scripts/activate` |

If PowerShell refuses to run the activation script, allow local scripts for
the current session with
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned`. See
[about Execution Policies].

With the environment active, install the hash-locked tools, verify their
dependencies, and install the Git hook:

```sh
python -m pip install --require-hashes --only-binary=:all: -r requirements-dev.txt
python -m pip check
pre-commit install
```

The install changes nothing outside `.venv/`. `pre-commit install` adds a
hook to `.git/hooks/` that runs the checks on every commit. The hook runs
the tools from the active environment, so activate it before committing,
including from an editor.

## Run the local checks

Run every check on the whole repository:

```sh
pre-commit run --all-files
```

A clean checkout passes every check. Hooks for file types that the
repository does not contain, such as executable scripts, report
`(no files to check)`.

- pre-commit selects files that Git tracks. Stage new files with `git add`
  before a full run so that they are checked. The `reuse` check is the
  exception and also checks untracked files that Git does not ignore.
- A hook that fixes a file, such as JSON formatting or a missing final
  newline, fails the run. Review the change, stage it, and run the checks
  again.
- To run one check, pass its hook ID, for example
  `pre-commit run yamllint --all-files`.

Before opening a pull request, also run `git diff --check origin/main` to
find whitespace errors that the change introduces. On a pull request, the
`Quality` workflow runs the same checks; see
[continuous integration](ci.md). Record the checks you ran locally and their
results in the pull request, separately from the CI results.

### Checks

| Hook | Files | Behavior on failure |
| --- | --- | --- |
| `check-added-large-files` | All | Rejects files larger than 1 MiB |
| `check-case-conflict` | All | Rejects paths that differ only in case |
| `check-merge-conflict` | Text | Rejects conflict marker lines, such as a line of seven `=` signs |
| `check-symlinks` | Symbolic links | Rejects links whose target does not exist |
| `detect-private-key` | Text | Rejects files that contain a private key |
| `check-executables-have-shebangs` | Executable text | Rejects executable files without a `#!` line |
| `check-shebang-scripts-are-executable` | Text | Rejects files with a `#!` line that are not executable |
| `fix-byte-order-marker` | Text | Removes a UTF-8 byte order mark |
| `trailing-whitespace` | Text | Removes trailing whitespace |
| `end-of-file-fixer` | Text | Ends the file with exactly one newline |
| `mixed-line-ending` | Text | Rejects files that mix line ending styles |
| `check-json` | `*.json`, `.pymarkdown` | Rejects invalid JSON and objects with duplicate keys |
| `pretty-format-json` | `*.json`, `.pymarkdown` | Rewrites the file with two-space indentation, keeping the key order and non-ASCII characters |
| `check-toml` | TOML | Rejects invalid TOML |
| `yamllint` | YAML | Rejects syntax errors and style warnings |
| `pymarkdown` | Markdown | Rejects Markdown style violations |
| `reuse` | Whole repository | Rejects files without copyright or license information, invalid license identifiers, and missing or unused license texts. See [licensing metadata](licensing.md) |

### Configuration choices

- Markdown line length (`MD013`) is disabled. Changelog entries are single
  physical lines, and tables contain long links.
- Duplicate headings (`MD024`) are checked within each parent section.
  Changelog versions can use the same Keep a Changelog category headings.
- YAML files do not need a `---` document start marker, lines may have up to
  120 characters, and `on` is allowed as a mapping key for GitHub Actions
  workflows.
- REUSE is installed with its `charset-normalizer` extra. Without the
  system libmagic library, REUSE falls back to `charset-normalizer` for
  encoding detection, so the check needs no system packages on any
  platform.
- No spelling checker is configured. Add one only with a reviewed word list
  when the documentation grows enough to need it.

## Run the tests

The tests need the [reviewed Corpus checkout](release-scoped-upgrade.md)
and Probe installed with its runtime dependencies. Install them
into a second virtual environment, `.venv-test/`, which Git ignores, so that
they never mix with the contributor tools. With Linux and macOS paths:

```sh
python -m venv .venv-test
. .venv-test/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements-test.txt
python -m pip install --no-deps --no-build-isolation .
python -m pip check
python -m unittest discover --start-directory tests
```

On Windows, activate the environment as shown in
[set up a clean checkout](#set-up-a-clean-checkout), with `.venv-test` in
place of `.venv`.

- `requirements-test.txt` pins the build backend, `flit-core`, and every
  runtime dependency with hashes. `--no-build-isolation` builds Probe with
  that locked backend, and `--no-deps` installs nothing outside the lock.
- The installation is a regular, non-editable one. Reinstall Probe with
  the same `pip install` command after changing the source.
- The tests run offline. They read the pinned data from the external Corpus
  checkout. The [test data inventory](../tests/data/README.md) names the
  paths and describes pin updates. Tests that need other data edit a temporary copy.
- Run a single module from the repository root with, for example,
  `python -m unittest discover --start-directory tests --pattern test_canonical.py`.

The `quality` job runs the tests against the wheel of the verified
[release assets](releasing.md#asset-contract) instead of `pip install .`;
see [continuous integration](ci.md#quality). To do the same locally, from a
clean checkout with `.venv-test` active:

```sh
python -B scripts/release_assets.py build --output build/release-assets
python -B scripts/release_assets.py verify --dir build/release-assets --sha "$(git rev-parse HEAD)"
python -m pip install --force-reinstall --no-deps --no-index build/release-assets/*.whl
```

`build` refuses a checkout with uncommitted or untracked files and an output
directory that is not empty. `test_release_assets.py` needs Git, and the
locked `flit-core` of `requirements-test.txt` in the running environment.

### What the tests cover

| Module | Covers |
| --- | --- |
| `test_strictjson.py` | Step 1 of the definition digest: encoding, duplicate members, numbers, strings, and syntax |
| `test_canonical.py` | The digest vectors and canonical form published by the Corpus contract, and the RFC 8785 rules that Corpus documents use |
| `test_snapshot.py` | Schema, registry, and collection validation, Corpus defects, unsupported case schemas, and a synthetic second domain |
| `test_boundary.py` | The snapshot boundary: symbolic links and Windows junctions to files and directories inside and outside the snapshot, entries that are not regular files, and paths that are not plain |
| `test_lifecycle.py` | Projection of the example lifecycle log, revision and deprecation digests, tampering, transitions, replacements, and the phase boundary |
| `test_selection.py` | Default, deprecated, and explicit selection, the exclusion of invalid, defective, and unsupported cases, and the [metadata filters](selection.md) on Fixed TLV and BER-TLV cases with synthetic tags and capabilities: combinations, unknown and invalid values, empty selections, the same result from the commands and the Python API, and the recorded selection |
| `test_parallel.py` | [Running a plan](execution-plan.md#run-a-plan) with the instrumented stub `plan_adapter.py`: the bound on adapters that live at the same time, order within groups and of the results, refused plans, changed handshakes, failures of groups, workers, and cleanup, limits and timeouts in each group, and cancellation, each with a comparison of the results with the requests that the adapters received |
| `test_plan_report.py` | The [report of a plan](report.md#execution-of-a-plan) and `run-plan` with the same stub: equal reports of serial and parallel runs, the results of a run without a plan, the CI precedence over all groups, each rule of the reader for plans and groups, exit codes, Ctrl+C, refused plans, misuse, and every example of the [plan workflow](execution-plan.md#the-whole-workflow) |
| `test_plan.py` | [Execution plans](execution-plan.md) on synthetic cases: digests calculated without Probe code, equal bytes for equal inputs, every filter in a round trip, groups, each rule of a saved plan, changed tags, definitions, lifecycle, and collections, forged plans with a valid digest, and both commands without a process or connection |
| `test_support.py` | Unsupported and not applicable decisions from a support declaration, including configuration schemas and the capabilities of each request |
| `test_protocol.py` | The installed adapter protocol schemas, every record and the session order of each example transcript, and the request and response forms that the schemas permit and refuse |
| `test_adapter.py` | Reading adapter records: strict JSON lines, handshake validation and declarations, response correlation and limits, and requests that carry only the subject |
| `test_session.py` | Generic adapter sessions with the stub adapter and literal subjects, without a snapshot, check, or expectation: generic modules that import no conformance names, request order and contents, failures that keep earlier outcomes, subjects that Probe cannot send, and plans that are empty, reject the handshake, or fail, with the cleanup of descendant processes |
| `test_resources.py` | [Limits of CPU time and memory](adapter-isolation.md#resource-limits) with the stub adapter: values out of range, limits that a platform or an inherited hard limit makes unavailable, required and best-effort limits, limits that cannot be applied to the process, limit events during the handshake, a request, and the exit, crashes, timeouts, and signals that are no limit event, the scope of each platform, and the confirmed cleanup of the process tree, with a surviving process and one that nobody reaps |
| `test_execution.py` | Adapter sessions with the stub adapter `stub_adapter.py`: refused checks of invalid cases and checks that do not match their case, correlation without oracle leakage, support decisions from the handshake, protocol errors, contaminated standard output, standard input closed early, crashes, timeouts, exit failures, stream bounds under pressure, and the cleanup of descendant processes |
| `test_isolation.py` | [Executions in more than one session](adapter-isolation.md) with the stub adapter: every row and JSON example of the specification, the same single session by default, one session for each check, continuation after each kind of failure, the restart budget, changed handshakes, unconfirmed cleanup, limits, known defects, and the accounting for every check; the rules of the offline reader for the sessions of a saved report, with single changed records; and the refusal of version 4 by `preflight` and `replay` |
| `test_isolation_cli.py` | The [options](adapter-isolation.md#options) for sessions and limits through the installed console script, the command in process, and the Python API: isolation, continuation, and both, each kind of failure, the cleanup of every process tree, a reached limit, limits that a platform does not have, known defects that hide no failure, counts compared with the requests that the adapter received, the unchanged default, misuse that starts no adapter, and the Python example of the specification |
| `test_evaluation.py` | Structural comparison, permitted alternatives, reason matching, differences, verdicts without an observation, and diagnostics that never affect a result, with injected observations against unchanged expectations |
| `test_known_defects.py` | The installed known-defect declaration schema, every valid and invalid example, strict reading, the schema identity and hash of a loaded document, exact identities, canonical observations, duplicates and conflicts, and the review and member forms that the schema permits and refuses |
| `test_policy.py` | Known-defect matching and the CI policy on the Corpus example collection with the published example declarations: each matching example of the contract, exact identities, rejection reasons, diagnostics, unchanged evidence, conflicting declarations, scope, and failure precedence |
| `test_report.py` | Report schemas, execution evidence, declaration outcomes and CI decisions for single-session and isolated runs |
| `test_report_groups.py` | Group totals, unsupported requests, known findings and execution errors across two synthetic formats |
| `test_release_contract.py` | Complete Corpus inventory, asymmetric configuration support, explicit layout rejection, replay and comparison |
| `test_run.py` | The `run` command with the stub adapter: each exit code, reports of success and failure, observations from the published `decode` transcript, injected wrong observations, limits and support conflicts, zero judged checks, and misuse without a report; `--known-defects` with exact reviewed declarations, changed observations, fixed defects, missing evidence, execution errors, declarations outside the selection, and invalid documents refused before the adapter starts |
| `test_phase1.py` | Installed console script, all 18 default conformance checks, scripted observations, request contents, report schema and reproduction command |
| `test_known_defect_cli.py` | The known-defect policy through the installed console script on the 18 default conformance checks, with synthetic mismatches and their declarations: exact reviewed and proposed declarations, fixed defects, changed observations, a changed definition digest, missing evidence, `bad-request` responses, crashes, and timeouts, each without and with the declarations, with the same requests and evidence, exit codes and reasons, and reports valid against the installed schemas |
| `test_reference_runs.py` | The [reference runs](execution-boundary.md#reference-runs) of the execution boundary through the installed console script: adapter input, whole normalized reports of both versions, and exit codes 0 to 3 compared with a baseline, the same comparison through the Python API, and checks that `execute` refuses before it starts an adapter |
| `test_reader.py` | The offline report reader without a Corpus or an adapter: every report of the reference runs, each stage, single changed records for the consistency rules of the report versions, the locations and order of the diagnostics, and the escaping of untrusted text |
| `test_inspect.py` | The `validate` and `inspect` commands on saved reports of every version: whole text and Markdown views compared with expected files, in processes that refuse network access, child processes, and writing; unchanged report files, exit codes separate from the recorded CI result, absent information, untrusted text that never becomes markup, misuse, and output that cannot be written |
| `test_provenance.py` | The preflight of a [replay](replay.md) on reports of the reference runs, with changed copies of the snapshot, the known-defect document, and the reports: `missing`, `changed`, and `unavailable` evidence, invalidated and deprecated checks, identity drift between the source report and real stub sessions, exit codes, and recorded commands and paths that are never used, in a process that refuses child processes, network access, and writing |
| `test_replay.py` | The `replay` command and its record on reports of the reference runs: full replay of every report version and focused replay of one of several assertions, with unchanged source reports; changed observations, reasons, support, and diagnostics; known mismatches that keep their verdict; identity drift, repeated and new failures, snapshot files that change during the run, refused replays that start no adapter, recorded commands that are never used, misuse, and records that the schema refuses; reports written by v0.1.0 and built by the Python API, evidence that a report or snapshot does not have, shell text in recorded and supplied commands, and an adapter whose answers depend on earlier requests |
| `test_replay_guide.py` | Every command and the Python example of the [replay guide](replay-guide.md), run in order through the installed console script on the pinned Corpus checkout, with the exit codes that the guide states, the versions of the reports, and the replay records |
| `test_compare.py` | The [comparison](report-comparison.md) of saved reports of every version and its artifact, on reports of stub runs and valid changed copies: every example of the specification, peers in any order, exchanged baseline and candidate, coverage that agrees with the source reports, changed and conflicting definitions, each reason for a missing check, support, reasons, and dispositions, refused inputs, the same bytes from a process that refuses network access, child processes, and writing, and artifacts that contradict the schema or their own records |
| `test_compare_cli.py` | The [`compare` command](report-comparison.md#command): JSON and Markdown compared with expected files for saved reports, in processes that refuse network access, child processes, and writing; a Markdown summary that agrees with the artifact for every kind of difference and gap, untrusted text that never becomes markup, no direction between peers, exit codes separate from the result, reports that cannot be compared, misuse, and output that cannot be written |
| `test_comparison_guide.py` | Every command and the Python example of the [comparison guide](comparison-guide.md), run through the installed console script on saved reports of invented implementations, versions, and platforms, with the exit codes and output that the guide states, the reviewed findings of each check, peers in reverse order, and refused reports; saved reports that equal new runs of the stub adapter |
| `test_companion.py` | The installed schemas and examples of the [workload](workload.md), the Callgrind profile, the energy calibration, and the [performance measurement](performance-evidence.md): every valid example and every refused change with its code and location, the conditions of the [minimum standard](energy-evidence.md#minimum-standard), the reasons and values of each compatibility example, and the members that the workload identity covers. The rules that a schema cannot express are in `companion_rules.py`, which is not part of the package |
| `test_callgrind.py` | The [reader of workloads and Callgrind profiles](energy-evidence.md#reading-profiles) on the published examples and changed copies, without Valgrind: every rule compared with `companion_rules.py`, text that is no strict JSON, limits and untrusted text, Callgrind output that disagrees with its profile, exact counts per operation, zero and unavailable counts, each reason against a comparison, the same result in a process that refuses network access, child processes, and writing, and the Python example of the specification |
| `test_energy.py` | The [reader of energy calibrations and the estimate](energy-evidence.md#estimating-energy) on the published examples and changed copies, with invented readings: every rule and random calibrations compared with `companion_rules.py`, events that are not usable, each condition of the minimum standard at its threshold, the 4 J per million operations of the specification with their interval, the comparison with the `Ir` baseline on holdout samples, each reason for counts without an energy, the same result in a process that refuses network access, child processes, and writing, and the Python example of the specification |
| `test_energy_compare.py` | The [energy comparison](energy-evidence.md#comparing-energy) on the published examples and changed copies: rounding, supported estimates, counts without an energy, every reason for a refusal, results compared with `companion_rules.py`, intervals that touch, artifacts that contradict the schema, a Markdown summary with every value of the artifact, untrusted text, and the outputs, exit codes, and misuse of the `energy` command |
| `test_energy_guide.py` | Every command and the Python example of the [energy guide](energy-guide.md), run through the installed console script on synthetic evidence for a Fixed decode, with the stated exit codes and output, the expected JSON and Markdown, and the same bytes from a process that refuses network access, child processes, and writing; saved evidence that `energy_workflows.py` makes again, with messages that equal the pinned Corpus |
| `test_performance.py` | The [reader of time and memory measurements](performance-evidence.md#reading-measurements) on the published examples and changed copies: every refused example, the counters of a sample in every combination compared with `companion_rules.py`, text that is no strict JSON, invalid times and denominators, limits and untrusted text, exact values per operation, peaks that do not depend on the operations, zero and missing counters, values that trace to their raw samples, the same result in a process that refuses network access, child processes, and writing, and the Python example of the specification |
| `test_performance_compare.py` | The [performance comparison](performance-evidence.md#comparing-measurements) on the published examples with other invented samples: every compatibility example and random conditions compared with `companion_rules.py`, the coverage of the central range calculated from the binomial distribution, random samples compared with a separate transcription of the policy, too few and touching samples, zero and missing baselines, incomplete counters, sides that do not belong together, artifacts that contradict the schema, a Markdown summary with every value of the artifact, untrusted text, and the expected files, exit codes, and misuse of the `performance` command, also in a process that refuses network access, child processes, and writing |
| `test_performance_guide.py` | Every command and the Python examples of the [performance guide](performance-guide.md), run through the installed console script on synthetic measurements of a Fixed decode, with the stated exit codes and output, the expected JSON and Markdown, and the same bytes from a process that refuses network access, child processes, and writing; a clear difference, noisy, incomplete, and incompatible evidence, accepted and rejected messages, results recalculated from the raw output, and the workload digest shared with the [energy guide](energy-guide.md); saved evidence that `performance_workflows.py` makes again, with messages and a snapshot digest that equal the pinned Corpus |
| `test_readme.py` | Every Probe command of the [README](../README.md), run in order through the installed console script on the pinned Corpus checkout, with the exit codes and output that the README states, the Corpus release that it names, and the relative links and anchors of the README |
| `test_cli.py` | The `select` command, its output and exit codes, the module entry point, and that no Corpus contributor tool runs |
| `test_release_assets.py` | The [release asset tool](releasing.md#asset-contract) on a minimal committed copy of the package: release and package versions, reproducible builds, refusal of dirty checkouts, the exact asset and checksum contract against the candidate, and attaching assets to a Release through a simulated GitHub CLI |

The symbolic link tests are skipped where the account cannot create
symbolic links, such as Windows without the privilege or Developer Mode, and
the junction tests run only on Windows. CI runs the symbolic link tests on
Linux.

The execution tests start `stub_adapter.py` as a real child process with
the base interpreter of the running Python, so each test takes up to about
a second, and each test that reaches a CPU time limit a little longer. They
verify process tree cleanup with job objects on Windows and with process groups on
Linux and macOS, and resource limits on Windows and Linux; CI covers only Linux.

Expected digests always come from the published Corpus contract. A test
never compares a digest with one that Probe computed, except to build a
well-formed lifecycle log for a synthetic case.

## File conventions

`.editorconfig` and `.gitattributes` define the format of every text file:

- UTF-8 without a byte order mark, LF line endings, and a final newline.
- No trailing whitespace, and two-space indentation by default.
- Git stores text files with LF and checks them out with LF on every
  platform, whatever the local `core.autocrlf` setting. Files that Git
  detects as binary are stored unchanged.

An editor with [EditorConfig](https://editorconfig.org/) support applies
these settings. After changing `.gitattributes`, run
`git add --renormalize .` and confirm that it stages no unexpected changes.

Executable files must start with a `#!` line, and files with a `#!` line
must be executable. Git records the executable bit, but Windows file systems
do not, so set it in the index:

```sh
git update-index --chmod=+x <path>
```

The repository has no executable files yet.

`.gitignore` excludes the local virtual environment, `.env` files, tool
caches, and `build/`, which holds local scratch output such as task build
directories and test logs. Add an ignore entry only for output that a tool
of this repository generates, and never to hide a file that belongs in the
repository. Personal editor and operating system files belong in a global
excludes file (`core.excludesFile`).

## Pinned tools

`requirements-dev.in` lists the direct contributor tools with exact versions.
`requirements-dev.txt` is generated from it and pins every direct and
transitive package to an exact version with SHA-256 hashes of its released
wheels. Do not edit `requirements-dev.txt` by hand.

| Tool | Version | Checks |
| --- | --- | --- |
| [pre-commit] | 4.7.0 | Runs the hooks in `.pre-commit-config.yaml` |
| [pre-commit-hooks] | 6.0.0 | File size, path case conflicts, merge conflict markers, broken symbolic links, private keys, executable files and shebangs, byte order marks, whitespace, final newlines, line endings, JSON syntax and formatting, and TOML syntax |
| [yamllint] | 1.38.0 | YAML syntax and style, configured in `.yamllint.yaml` |
| [pymarkdownlnt] | 0.9.43 | Markdown style, configured in `.pymarkdown` |
| [REUSE] | 6.3.0 | SPDX copyright and license metadata, configured in file headers and `REUSE.toml` |

`requirements-test.in` pins the build backend and the direct runtime
dependency of Probe, and `requirements-test.txt` is generated from it in the
same way. `pyproject.toml` declares the ranges that a user installation
accepts; the test lock fixes the versions that the tests run against.

| Package | Version | Role |
| --- | --- | --- |
| [flit-core] | 4.2.0 | Build backend. `pyproject.toml` accepts `>=4,<5` |
| [jsonschema] | 4.26.0 | JSON Schema Draft 2020-12 validation at run time. `pyproject.toml` accepts `>=4.18`, the first release that resolves references through `referencing`, which Probe uses to refuse references outside a schema |

The test lock also pins the dependencies of jsonschema: `attrs`,
`jsonschema-specifications`, `referencing`, `rpds-py`, and, on Python
before 3.13, `typing-extensions`.

The locks contain only wheels and have no platform-specific entries; only
`typing-extensions` carries a Python version marker. A lock records the
hashes of every published wheel, so a platform is supported when each
locked package has a compatible wheel for it. Use a new virtual environment
when validating a pin change: pip does not remove packages that are already
installed, so they could hide a missing requirement.

## Updating the pins

The lock is generated with [uv], pinned with hashes in
`requirements-lock.txt` and generated from `requirements-lock.in`. Install
it into a separate environment that is not used for the checks:

```sh
python -m venv .cache/lock-generator
. .cache/lock-generator/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements-lock.txt
```

Change the exact version in `requirements-dev.in`, then regenerate the lock:

```sh
uv --no-config pip compile --universal --python-version 3.11 --generate-hashes --only-binary=:all: --upgrade-package <name> --output-file requirements-dev.txt requirements-dev.in
```

Without `--upgrade-package`, the generator keeps existing pins where
possible. Use `--upgrade` instead to refresh every transitive package. Run
the generator without package index environment overrides, so it uses the
default PyPI index. To update uv itself, change `requirements-lock.in` and
run the same command with `requirements-lock.in` and
`requirements-lock.txt`. To update the build backend or a runtime
dependency, change `requirements-test.in` and run the same command with
`requirements-test.in` and `requirements-test.txt`. If the new version
falls outside the range in `pyproject.toml`, change the range in the same
pull request.

Before submitting an update:

1. Review the release notes of every changed package and any added
   dependency. Hashes prove that the downloaded files match the reviewed
   ones; they do not prove that a package is trustworthy. A new runtime
   dependency also needs the license review in
   [licensing metadata](licensing.md#dependencies).
2. Update the versions in the [pinned tools](#pinned-tools) tables.
3. Install the new lock into a new virtual environment, then run
   `python -m pip check` and `pre-commit run --all-files`. For the test
   lock, [run the tests](#run-the-tests) instead of the hooks.
4. Regenerate the lock a second time without `--upgrade` options and
   confirm that the file does not change.

New releases of a pinned package version can add files with new hashes.
Regenerate the lock if an install reports a missing hash for a supported
platform.

## Dependabot updates

`.github/dependabot.yml` schedules Dependabot version updates for two
ecosystems:

| Ecosystem | Files | Schedule | Pull request |
| --- | --- | --- | --- |
| GitHub Actions | Action pins in `.github/workflows` | Monthly, releases at least seven days old | One `github-actions` group |
| pip | `requirements-dev.in`, `requirements-dev.txt`, `requirements-lock.in`, `requirements-lock.txt`, `requirements-test.in`, `requirements-test.txt`, and `requirements-actions.txt` | Monthly, releases at least seven days old | One `python-tools` group |

Dependabot security updates are a repository setting, not part of this file.
The actionlint release in the workflow analyzers is not covered; update it
as described in [updating the analyzers](ci.md#updating-the-analyzers).

A Dependabot pull request is a proposal. Dependabot regenerates or edits the
hash-locked files with its own tools, so its result can differ from the
output of the pinned generator. Review it like a manual update before
merging:

1. Review the release notes of every changed package and any added
   dependency.
2. If a `.txt` lock changed but its `.in` file did not, set the new exact
   version in the `.in` file.
3. Regenerate each changed lock with the pinned generator, as described in
   [updating the pins](#updating-the-pins), without `--upgrade` options. If
   the result differs from the pull request, commit the regenerated file to
   the pull request branch.
4. For `requirements-actions.txt`, confirm that the file lists exactly the
   wheel hashes of the release.
5. For an action update, verify that the release tag resolves to the pinned
   commit and update the [action pins](ci.md#action-pins) table.
6. Update the [pinned tools](#pinned-tools) tables, install the new lock
   into a new virtual environment, and run `python -m pip check` and
   `pre-commit run --all-files`, or the [tests](#run-the-tests) for the test
   lock.

Commits pushed to a Dependabot branch must be signed, like every commit
merged to `main`. Never merge a pull request whose lock differs from the
output of the pinned generator. The `quality` job installs every lock with
`--require-hashes`, but it does not compare a lock with the generator
output.

## Make a change

1. Create a branch from the current `main` as described in the
   [contribution guidelines].
2. Follow the [file conventions](#file-conventions).
3. Give each new file an SPDX header, or list it in `REUSE.toml` if it
   cannot carry one. See [licensing metadata](licensing.md).
4. Add notable changes to the `Unreleased` section of the
   [changelog](../CHANGELOG.md). Write each entry as a single line, prepend
   it to its category, and end it with the issue number, for example `(#1)`.
5. Run the [local checks](#run-the-local-checks), sign your commits, and
   open a pull request that follows the shared template. Pull requests are
   merged with a regular merge commit, as defined by the organization
   [governance baseline].

## Limitations

- The Python interpreter, pip, and `venv` come from the contributor's
  system and are outside the lock.
- No check compares a lock with the output of the pinned generator. The
  reviewer regenerates the lock, as described in
  [Dependabot updates](#dependabot-updates).
- A tool installed globally takes effect only if it appears before the
  virtual environment on `PATH`. Activate the environment so that the locked
  tools are used.
- CI runs the tests only with CPython 3.11 on Ubuntu. Other supported
  Python versions and platforms are tested locally only.
- No type checker or Python linter is configured yet. The package declares
  its types with annotations and `py.typed`, but no check verifies them.

[contribution guidelines]: https://github.com/OpenTLV/.github/blob/main/CONTRIBUTING.md
[governance baseline]: https://github.com/OpenTLV/.github/blob/main/docs/governance.md
[Using Python on Windows]: https://docs.python.org/3/using/windows.html
[about Execution Policies]: https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_execution_policies
[pre-commit]: https://pre-commit.com/
[pre-commit-hooks]: https://github.com/pre-commit/pre-commit-hooks
[yamllint]: https://yamllint.readthedocs.io/
[pymarkdownlnt]: https://pymarkdown.readthedocs.io/
[REUSE]: https://reuse.software/
[uv]: https://docs.astral.sh/uv/
[flit-core]: https://flit.pypa.io/
[jsonschema]: https://python-jsonschema.readthedocs.io/

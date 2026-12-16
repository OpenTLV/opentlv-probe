<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Continuous integration

This document describes the GitHub Actions workflows of OpenTLV Probe, what
each one checks, how their security is restricted, and how to reproduce
them locally.

## Workflows

| Workflow | File | Triggers | Job (check name) | Checks |
| --- | --- | --- | --- | --- |
| Quality | `.github/workflows/quality.yml` | Pull requests targeting `main`, pushes to `main`, manual dispatch | `quality` | Installs the hash-locked contributor tools, runs `pip check`, and runs every pre-commit hook on all files; then installs Probe with its hash-locked runtime dependencies in a separate environment and runs the tests |
| Workflow analyzers | `.github/workflows/workflow-analyzers.yml` | Pull requests targeting `main`, pushes to `main`, manual dispatch | `workflow-analyzers` | Checks every workflow with actionlint, and every workflow and the Dependabot configuration with zizmor |

Both jobs run on GitHub-hosted Ubuntu 24.04 x86-64 runners with CPython
3.11, the oldest release that Probe and the contributor tools support. The push runs check
the merged commit on `main`.

### Quality

The `quality` job runs the same checks as the
[local checks](development.md#run-the-local-checks):

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements-dev.txt
python -m pip check
pre-commit run --all-files --show-diff-on-failure
```

It then [runs the tests](development.md#run-the-tests) in a second
environment that contains only Probe and its locked dependencies:

```sh
python -m venv .venv-test
. .venv-test/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements-test.txt
python -m pip install --no-deps --no-build-isolation .
python -m pip check
opentlv-probe --version
python -m unittest discover --start-directory tests --verbose
```

The install builds Probe from the checked-out commit with the locked build
backend, so `opentlv-probe --version` shows that a clean installation
provides the command. The tests run offline against the pinned Corpus
snapshot. The job checks out the reviewed Corpus commit in `build/corpus`
and passes that directory to the suite through `OPENTLV_CORPUS`. They run in the required `quality` job, so no
ruleset change is needed for them. The last two quality steps run the [pinned
stub execution](phase-2.md) and the [known-defect execution with synthetic
mismatches](phase-2.md#known-defect-policy-with-synthetic-mismatches), and
write both full JSON reports to the job log. The second step expects exit 0,
so it fails if the declarations no longer tolerate exactly the synthetic
findings.

Every hook is a `language: system` hook that runs a tool from the lock, so
the job downloads only the locked wheels from PyPI. A hook that modifies a
file fails the job, and `--show-diff-on-failure` prints the change it would
make.

### Workflow analyzers

The `workflow-analyzers` job checks every `.yml` and `.yaml` file in
`.github/workflows` with two pinned analyzers, and `.github/dependabot.yml`
with zizmor:

| Tool | Version | Installation | Checks |
| --- | --- | --- | --- |
| [actionlint] | 1.7.12 | Release archive for Linux x86-64, verified against a SHA-256 hash in the workflow | Workflow syntax, expressions and their types, action inputs, job dependencies, and untrusted input in `run` scripts |
| [zizmor] | 1.33.1 | Wheel from `requirements-actions.txt`, installed with `--require-hashes` | Security issues such as template injection, credential persistence, excessive permissions, unpinned actions, and dangerous triggers in workflows; a missing or short update cooldown in the Dependabot configuration |

The job runs:

```sh
actionlint -shellcheck= -pyflakes=
zizmor --offline --strict-collection --collect=workflows,dependabot .
```

- **actionlint.** The optional ShellCheck and Pyflakes integrations are
  disabled, so the result does not depend on tools preinstalled on the
  runner. The archive is downloaded from a fixed release URL, and the job
  fails before running it if its hash differs.
- **zizmor offline.** Pull requests and manual runs use offline mode, so a
  pull request run makes no GitHub API calls and needs no token.
  `--strict-collection` fails the run when a workflow cannot be parsed.
- **zizmor online.** Pushes to `main` run zizmor without `--offline`, with
  the job's read-only `GITHUB_TOKEN`. This adds the audits that query
  GitHub, such as `impostor-commit` and `ref-version-mismatch`, which reject
  a pinned commit outside the action's repository or a version comment that
  does not match the pinned commit.
- **Thresholds.** Both tools fail on any finding at their default settings.
  No option, configuration file, or `continue-on-error` weakens them, and
  there are no suppressions.

Fix a finding instead of suppressing it. If an exception is unavoidable,
use an inline `# zizmor: ignore[<rule>]` comment on the affected line, never
a configuration file or a whole-rule ignore. Record the rationale next to
the comment and in this document.

#### Running the analyzers locally

Install zizmor into the activated contributor virtual environment, then run
it from the repository root:

```sh
python -m pip install --require-hashes --only-binary=:all: -r requirements-actions.txt
zizmor --offline --strict-collection --collect=workflows,dependabot .
```

For actionlint, download the archive for your platform from the
[actionlint release], compare its SHA-256 hash with
`actionlint_1.7.12_checksums.txt` from that release, and run
`actionlint -shellcheck= -pyflakes=` from the repository root. On Linux
x86-64, the commands of the `Install actionlint` and
`Check workflow correctness` steps do this. The `.cache/` directory is
ignored by Git.

#### Updating the analyzers

- **actionlint.** Review the release notes. Update the version in the
  archive URL and the SHA-256 hash in the workflow together, taking the hash
  from the release's checksums file. Never install with a mutable installer
  script or trust only a checksum downloaded in the same CI run.
- **zizmor.** Review the release notes. Update the version and replace every
  hash in `requirements-actions.txt` with the wheel hashes that the
  [PyPI JSON API] reports for the new release. Dependabot proposes zizmor
  updates; review them as described in
  [Dependabot updates](development.md#dependabot-updates).

## Check names

The job names `quality` and `workflow-analyzers` are the check names that
GitHub reports. Keep them stable: renaming a job changes the check name and
breaks any ruleset that requires it. Before renaming a required job, change
the ruleset in the same pull request, or the pull request cannot merge.

The organization [governance baseline] protects `main` with a ruleset that
requires project-specific checks from the expected GitHub App. The
[`main` ruleset](governance.md#ruleset) of this repository requires
`quality` and `workflow-analyzers`, each bound to the GitHub Actions app
that reports them. Take the names and the app from
successful pull request runs, not from the workflow files. A required check
from another app or a renamed job does not satisfy the rule, so pull
requests stay blocked.

CodeQL default setup also reports code scanning checks on pull requests. It
is configured in the repository settings rather than in a workflow file, and
it is not a required check; see the [governance record](governance.md#actions-and-dependency-security).

## Failure propagation

- Every `run` step uses `bash` with `-e` and `-o pipefail`, set through
  `defaults.run.shell`, so the first failing command ends the step with its
  exit status.
- No step uses `continue-on-error`, and no command masks an exit status.
- pre-commit exits with a non-zero status when any hook fails or modifies a
  file.
- `sha256sum --check --strict` fails when the actionlint archive does not
  match the pinned hash. actionlint fails when it reports an error or cannot
  parse a workflow, and zizmor when it reports a finding or, with
  `--strict-collection`, cannot collect a workflow.

## Security controls

| Control | Setting |
| --- | --- |
| Token permissions | `contents: read` at the workflow level; no job requests more |
| Checkout credentials | `persist-credentials: false`, so later steps cannot use the token |
| Checked-out commit | `ref: ${{ github.sha }}`, the exact commit of the run |
| Action pins | Every action pinned to a full commit SHA, with the release tag in a comment; see [action pins](#action-pins) |
| Triggers | `pull_request` runs contributor code without secrets or write access, including from forks; `pull_request_target` and `workflow_run` are not used |
| Secrets | No workflow uses a secret. The online zizmor step uses only the read-only `GITHUB_TOKEN`, on pushes to `main` |
| Timeouts | Ten minutes per job |
| Concurrency | A new push to a pull request cancels its older runs. Pushes to `main` and manual runs keep their own runs |
| Runners and caches | GitHub-hosted ephemeral runners with no dependency cache |

Keep these controls when changing a workflow. Never expose secrets or a
token with write access to a job that runs pull request code.

### Action pins

| Action | Version | Commit |
| --- | --- | --- |
| `actions/checkout` | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `actions/setup-python` | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |

On 2026-12-14, `git ls-remote` showed that each release tag points to the
listed commit. To update an action, by hand or in a Dependabot pull request,
review its release notes, verify that the new tag resolves to the commit
you pin, then update the SHA and the version comment in every workflow and
this table together:

```sh
git ls-remote https://github.com/actions/checkout refs/tags/v7.0.1
```

## Limits

- CI runs only on Ubuntu 24.04 x86-64. The hygiene, JSON, TOML, YAML,
  Markdown, and REUSE checks do not depend on the platform; local runs on Windows and other
  systems are not repeated in CI.
- actionlint runs without ShellCheck and Pyflakes, so `run` scripts are not
  checked for shell or Python errors.
- A pull request runs the workflows from its own branch, so a change to a
  workflow can weaken the check that the same pull request reports. Review
  workflow changes in the pull request diff.
- No full CI, release workflow, or publication credentials exist yet; see
  [deferred release work](governance.md#deferred-release-work).
- The tests run only with CPython 3.11 on Ubuntu 24.04 x86-64. No job tests
  later Python versions or other platforms. In particular, adapter process
  tree cleanup with Windows job objects is tested only locally, and no
  check runs on macOS.

[actionlint]: https://github.com/rhysd/actionlint
[actionlint release]: https://github.com/rhysd/actionlint/releases/tag/v1.7.12
[zizmor]: https://docs.zizmor.sh/
[PyPI JSON API]: https://pypi.org/pypi/zizmor/json
[governance baseline]: https://github.com/OpenTLV/.github/blob/main/docs/governance.md

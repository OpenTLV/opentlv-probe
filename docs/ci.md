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
| Quality | `.github/workflows/quality.yml` | Pull requests targeting `main`, pushes to `main`, manual dispatch, calls from Full CI | `quality` | Installs the hash-locked contributor tools, runs `pip check`, and runs every pre-commit hook on all files; then builds and verifies the release assets, installs the wheel with the hash-locked runtime dependencies in a separate environment, and runs the tests |
| Workflow analyzers | `.github/workflows/workflow-analyzers.yml` | Pull requests targeting `main`, pushes to `main`, manual dispatch, calls from Full CI | `workflow-analyzers` | Checks every workflow with actionlint, and every workflow and the Dependabot configuration with zizmor |
| Full CI | `.github/workflows/full-ci.yml` | Manual dispatch, calls from the Release workflow | `full-ci`, after `quality` and `workflow-analyzers` | Runs both workflows above for one exact revision and records the evidence; see [Full CI](#full-ci) |
| Release | `.github/workflows/release.yml` | Manual dispatch on `main` | `candidate`, `release-gate`, `attest`, `publish` | Validates a release candidate with Full CI and publishes it; see [releasing](releasing.md#release-workflow) |

Every job runs on GitHub-hosted Ubuntu 24.04 x86-64 runners, with CPython
3.11, the oldest release that Probe and the contributor tools support, where
it needs Python. The push runs check the merged commit on `main`.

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

It then builds the [release assets](releasing.md#asset-contract) in a
second environment with the locked build backend and runtime dependencies,
checks them against the commit, installs the verified wheel, and
[runs the tests](development.md#run-the-tests) against that installation:

```sh
python -m venv .venv-test
. .venv-test/bin/activate
python -m pip install --require-hashes --only-binary=:all: -r requirements-test.txt
python -m pip check
python -B scripts/release_assets.py build --output build/release-assets
python -B scripts/release_assets.py verify --dir build/release-assets --sha "$(git rev-parse HEAD)"
python -m pip install --no-deps --no-index build/release-assets/*.whl
python -m pip check
opentlv-probe --version
python -m unittest discover --start-directory tests --verbose
```

The build fails on a dirty checkout, on two builds of the commit that
differ, and on a wheel built from the source distribution that differs from
the wheel. `verify` fails unless the assets contain exactly the files of the
commit. The wheel installs without a package index, so `pip check` and
`opentlv-probe --version` show that the published artifact, not the source
tree, provides a complete installation and the command. When Full CI calls
the workflow with a release version, the build also requires
`pyproject.toml` to declare its package version, and a last step uploads
the tested assets as the `release-assets` artifact for the Release
workflow. The tests run offline against the pinned Corpus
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
- **zizmor online.** Pushes to `main` and Full CI run zizmor without
  `--offline`, with the job's read-only `GITHUB_TOKEN`. This adds the audits that query
  GitHub, such as `impostor-commit` and `ref-version-mismatch`, which reject
  a pinned commit outside the action's repository or a version comment that
  does not match the pinned commit.
- **Thresholds.** Both tools fail on any finding at their default settings.
  No option, configuration file, or `continue-on-error` weakens them. The
  only suppressions are the ones listed in [suppressions](#suppressions).

#### Suppressions

Fix a finding instead of suppressing it. If an exception is unavoidable,
use an inline `# zizmor: ignore[<rule>]` comment on the affected line, never
a configuration file or a whole-rule ignore. Record the rationale next to
the comment and in this table.

| Location | Rule | Rationale |
| --- | --- | --- |
| The two `uses:` lines of `.github/workflows/full-ci.yml`, and the `uses:` line of the `full-ci` job in `.github/workflows/release.yml` | `self-repository` | zizmor asks for the `$/` syntax for a reusable workflow of the same repository, and actionlint 1.7.12 rejects that syntax. Both syntaxes load the called workflow from the caller's commit, so `./` runs the same code. Revisit the exception when updating actionlint |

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

## Full CI

Full CI validates one exact revision with every check of the repository
and records evidence that a release can use. It adds no check of its own:
it calls the `Quality` and `Workflow analyzers` workflows as reusable
workflows, so pull requests and release candidates run the same checks.

### Trigger and candidate

- **Manual dispatch.** In **Actions → Full CI → Run workflow**, select the
  branch. The candidate is the branch tip when the run starts. A later push
  to the branch does not change it.
- **Call.** The Release workflow calls `./.github/workflows/full-ci.yml`
  with its `release-version`. The candidate is the commit of the calling
  run, and the `candidate-sha` output of the call returns it.

The candidate is `github.sha` of the run. Every job checks out that commit
and fails if the checkout differs, so no job validates another revision.
Full CI does not run on pull requests or pushes, which run the same jobs as
the required checks.

### Jobs

| Order | Job | Runs | Validates |
| --- | --- | --- | --- |
| 1 | `quality / quality` | `quality.yml` with `release-version` | Every pre-commit hook on all files; the reproducible build and the contract of the release assets; the tests and both stub executions against the installed wheel. With a release version, the package version and the upload of the tested assets |
| 2 | `workflow-analyzers / workflow-analyzers` | `workflow-analyzers.yml` with `online: true`, only after `quality` passes | actionlint, and zizmor with the online audits |
| 3 | `full-ci` | After both, whatever their result | Fails unless both succeeded, then records the evidence |

The required quality gate runs first. A failure there skips the analyzers,
and a failed or skipped job makes `full-ci` fail. A cancelled run has no
successful `full-ci` job. Full CI only reads the candidate: its token is
read-only, the checkout keeps no credentials, and a hook that would change
a file fails the job instead.

### Evidence

After both jobs succeed, the `full-ci` job writes this table to the run
summary:

| Field | Value |
| --- | --- |
| Repository | `OpenTLV/opentlv-probe` |
| Candidate SHA | The full commit SHA that every job validated |
| Ref | The ref of the run, such as `refs/heads/main` |
| Main candidate | `yes` when the ref is `refs/heads/main`, otherwise `no` |
| Event | The event of the run; a call reports the caller's event |
| Workflow | The workflow of the run and its ref: Full CI when dispatched, the caller when called |
| Run | The run URL and attempt |
| Release version | The release version of the call, or `none` |
| `quality`, `workflow-analyzers` | `success` |

A run qualifies a candidate for release only when every condition holds.
Check them in the run record, not only in the summary:

1. The run belongs to this repository, and its workflow is Full CI or a
   workflow of this repository that calls Full CI.
2. Its head SHA is the candidate SHA, and its `full-ci` job concluded
   `success` in the attempt that you record.
3. Its ref is `refs/heads/main`.

A pull request run, a run of `Quality` or `Workflow analyzers` alone, a run
for another commit or branch, and a run without a successful `full-ci` job
do not qualify the candidate. A run on another branch is a preview only.
With the GitHub CLI, read the record with:

```sh
gh run view <run-id> --repo OpenTLV/opentlv-probe \
  --json url,attempt,event,headBranch,headSha,workflowName,conclusion,jobs
```

The [Release workflow](releasing.md#release-workflow) calls Full CI in its
own run for the commit it was dispatched on, and publishes only when the
call succeeded and its `candidate-sha` output equals that commit.

### Running Full CI locally

Run the [local checks](development.md#run-the-local-checks), the
[tests](development.md#run-the-tests), the asset build and verification of
the [quality job](#quality), and the analyzers as described in
[running the analyzers locally](#running-the-analyzers-locally). A local run
is not release evidence. Only a hosted run of the candidate qualifies it.

## Check names

The job names `quality` and `workflow-analyzers` are the check names that
GitHub reports for pull requests and pushes. When Full CI calls them, GitHub
prefixes the caller's job, as in `quality / quality`; those runs are not
required checks. Keep them stable: renaming a job changes the check name and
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
| Token permissions | `contents: read` at the workflow level. Only the Release `attest` job requests more: `id-token: write` and `attestations: write` for the provenance attestation. The Release `publish` job writes with a release App token, not the workflow token |
| Checkout credentials | `persist-credentials: false`, so later steps cannot use the token |
| Checked-out commit | `ref: ${{ github.sha }}`, the exact commit of the run, verified after the checkout |
| Action pins | Every action pinned to a full commit SHA, with the release tag in a comment; see [action pins](#action-pins) |
| Triggers | `pull_request` runs contributor code without secrets or write access, including from forks; `pull_request_target` and `workflow_run` are not used |
| Secrets | Only the `publish` job of the Release workflow uses secrets, from the `release` environment, which must be limited to `main`; see [publisher settings](releasing.md#publisher-settings). No other job and no pull request run can read them. The online zizmor step uses only the read-only `GITHUB_TOKEN`, on pushes to `main` and in Full CI |
| Reusable workflows | Full CI and the Release workflow call only workflows of this repository, which run from the same commit; they pass no secrets |
| External code | The Release workflow runs the release tools of OpenTLV/.github from a checkout pinned to a full commit SHA; see [update the release tools](releasing.md#update-the-release-tools) |
| Artifacts | Only a quality job called with a release version uploads an artifact, the tested `release-assets`. Every Release job that uses them checks the download digest and verifies them against the candidate first |
| Timeouts | Ten minutes per job; 20 minutes for `quality`, two for `full-ci`, five for `candidate`, `release-gate`, and `attest` |
| Concurrency | Each workflow names its own concurrency group, because a called workflow sees the caller's workflow name and run ID. A new push to a pull request cancels its older runs. Pushes to `main`, manual runs, Full CI, and Release runs keep their own runs. Release publication runs in the single `release-publication` group and is never cancelled |
| Runners and caches | GitHub-hosted ephemeral runners with no dependency cache |

Keep these controls when changing a workflow. Never expose secrets or a
token with write access to a job that runs pull request code.

### Action pins

| Action | Version | Commit |
| --- | --- | --- |
| `actions/checkout` | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `actions/setup-python` | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |
| `actions/upload-artifact` | v7.0.2 | `cf430e030ddbb5b0abf93d22962f4752f3646cd9` |
| `actions/download-artifact` | v8.0.2 | `9000827ccba6bdab643e8b6fd33ac0654aef8333` |
| `actions/attest` | v4.2.2 | `1e69f48acb82d1966a394da916b4c1698aa569d6` |
| `actions/create-github-app-token` | v3.5.0 | `acaece7d8da19e4b5d04e168913c70a76932682e` |

On 2026-12-14 for the first two actions, on 2026-12-21 for the next three,
and on 2027-01-02 for `actions/create-github-app-token`, `git ls-remote`
showed that each release tag points to the listed commit.
OpenTLV/opentlv-workspace pins the same artifact and attestation actions,
and OpenTLV/opentlv-corpus the same token action. To update an action, by
hand or in a Dependabot pull request, review its release notes, verify that
the new tag resolves to the commit you pin, then update the SHA and the
version comment in every workflow and this table together:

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
- The Full CI evidence is the run record and its summary. GitHub deletes
  run logs after the repository's retention period, so record the evidence
  of a release with the release.
- The Release workflow is not exercised by pull requests. Its guard is
  tested by dispatches with `publish` off, and its publication path by the
  first prerelease; see [rehearse without publishing](releasing.md#rehearse-without-publishing).
- The tests run only with CPython 3.11 on Ubuntu 24.04 x86-64. No job tests
  later Python versions or other platforms. In particular, adapter process
  tree cleanup with Windows job objects is tested only locally, and no
  check runs on macOS.

[actionlint]: https://github.com/rhysd/actionlint
[actionlint release]: https://github.com/rhysd/actionlint/releases/tag/v1.7.12
[zizmor]: https://docs.zizmor.sh/
[PyPI JSON API]: https://pypi.org/pypi/zizmor/json
[governance baseline]: https://github.com/OpenTLV/.github/blob/main/docs/governance.md

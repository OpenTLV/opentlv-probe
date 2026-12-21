<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Repository governance

This record describes how changes reach `main` in OpenTLV/opentlv-probe
and which GitHub settings maintainers have verified. It applies the
organization [governance baseline] and [adoption guide]. Dated entries are
evidence from the stated day, not a guarantee of current settings.

## Repository

On 2026-12-14, the [repository API] reported a public, non-archived
repository with `main` as the default branch, the description "Tools for
inspection, analysis, identification, and exploration of TLV-encoded
data.", and no topics. A clone reported the `sha1` object format. GitHub
detected the license as `MIT`.

## Community defaults

The repository inherits the organization's contribution, conduct, security,
and support policies, all five issue forms, and the pull request template.
There are no local overrides. Adding a local community file or any local
`.github/ISSUE_TEMPLATE` content replaces the inherited default, so record
such a change here.

On 2026-12-14, the [community profile] reported a health percentage of 100.
It linked the shared code of conduct, contribution guidelines, and pull
request template, and the local README and license.

| Issue form | Default in this repository |
| --- | --- |
| Bug report | `bug` label |
| Feature request | `enhancement` label |
| Task | `Task` organization issue type |
| Chore | `chore` label |
| Epic | `Epic` organization issue type |

On 2026-12-14, the maintainer reported that the issue chooser showed all
five inherited issue forms and the security reporting and support entries.
That check was made together with the other new OpenTLV repositories; no
screenshot of this repository's chooser was recorded. Issues #1 and #3
have the `Task` issue type. No issue in this repository uses the `Epic`
type yet.

On 2026-12-14, the [repository labels] included `bug`, `enhancement`,
`chore`, and `documentation`, which the shared forms and contribution
guidelines use. The remaining GitHub default labels are kept for triage.
The `dependencies` label did not exist. Dependabot creates it for its first
pull request unless a maintainer creates it earlier. The targets of the
security reporting and support links were not opened.

## Merging to main

Use a pull request with signed commits and resolve review conversations
before merging. The required checks must pass on a branch that is up to
date with `main`. Use a regular merge commit to preserve the branch history.
The [ruleset](#ruleset) enforces these rules.

On 2026-12-14, the maintainer reported these merge settings:

| Setting | Value |
| --- | --- |
| Merge commits | Allowed |
| Squash merging | Disabled |
| Rebase merging | Disabled |
| Auto-merge | Disabled |
| Automatically delete head branches | Enabled |

The unauthenticated [repository API] does not report merge settings, and no
screenshot of this repository's settings was recorded. Pull request #11 was
merged at 2026-12-14T12:34:28Z with the regular merge commit `69d202b`. Its
parents are `9596178` on `main` and `1e65ed0`, the branch commit, so the
branch history is preserved.

### Ruleset

Earlier on 2026-12-14, the [ruleset inventory including organization rules]
and the [effective rules for main] were empty, and the [branch API] reported
`main` as unprotected. The maintainer reported no classic branch protection
either.

After the `quality` and `workflow-analyzers` checks had passed on pull
requests #11 and #13 and on the pushes of their merges to `main`, the
maintainer approved and created the repository ruleset `main-protection`
([ruleset 29479025]) at 2026-12-14T13:19:54Z by importing a reviewed JSON
file. It follows the [governance baseline]. Its configuration, read from the
ruleset API on 2026-12-14:

| Rule | Setting |
| --- | --- |
| Enforcement | Active |
| Target | `refs/heads/main` only, with no exclusions |
| Bypass list | Empty |
| Signed commits | Required |
| Pull request | Required, with zero approving reviews under the solo-maintainer policy, and conversation resolution required. Code Owner review, last-push approval, and dismissal of stale reviews are disabled |
| Merge method | Merge commits only |
| Force pushes and deletion | Blocked |
| Linear history | Not required |
| Required status checks | `quality` and `workflow-analyzers`, each from the GitHub Actions app (integration ID `15368`), with the branch up to date with `main` |

Later on 2026-12-14, with `main` at
`17aae8b430fa349b1a50589858c13d5df1271259`, unauthenticated requests
returned the ruleset inventory, the effective rules, and the ruleset with
HTTP 200:

```sh
curl -s 'https://api.github.com/repos/OpenTLV/opentlv-probe/rulesets?includes_parents=true'
curl -s https://api.github.com/repos/OpenTLV/opentlv-probe/rules/branches/main
curl -s https://api.github.com/repos/OpenTLV/opentlv-probe/rulesets/29479025
```

The inventory listed only this ruleset, active and with the repository as
its source. Every effective rule for `main` comes from ruleset 29479025 and
matches the table above: deletion and non-fast-forward protection, signed
commits, pull requests with zero approvals, conversation resolution, and the
merge method `merge` only, and strict required checks `quality` and
`workflow-analyzers`, each bound to integration ID `15368`. No rule comes
from another source, and the configured and effective rules do not differ.
Both responses also report
`require_extra_approval_for_unattributed_changes: true` for pull requests.
The [branch API] reported `main` as protected.

An unauthenticated response does not include the bypass list. The
maintainer read it through the authenticated ruleset API on 2026-12-14: it
was empty, and the API reported that the maintainer cannot bypass the
ruleset.

The ruleset permits only merge commits, independently of the repository
merge settings above. The check names and app ID were taken from successful
runs, not from the workflow files: the [check runs of pull request #11] for
its head commit `1e65ed0`, the [check runs of pull request #13] for
`eeacbf2`, and the check runs of `main` for [`69d202b`][check runs of main]
and [`17aae8b`][check runs of main at 17aae8b]. The CodeQL checks
`Analyze (actions)`, from the GitHub Actions app, and `CodeQL`, from the
GitHub Advanced Security app, also ran but are not required. A required
check from another app or a renamed job does not satisfy the rule, so pull
requests stay blocked; see [check names](ci.md#check-names).

### Enforcement testing

Pull requests merged before 2026-12-14T13:19:54Z were not subject to the
ruleset. Pull request #14, which added this record for #9, is the first
merge under it and serves as the positive test: a pull request with signed
commits and passing required checks, merged with a regular merge commit.
Its merge commit `cebdd47` has the parents `17aae8b` on `main` and
`2bbbd15`, the branch commit, and GitHub verified both signatures; see
[commit signatures](#commit-signatures). The required checks passed on the
branch commit and on the merged commit; see
[hosted checks](#hosted-checks).

No negative enforcement test was performed. On 2026-12-14, the maintainer
decided not to attempt prohibited operations against `main`, such as a
direct push, a force push, deleting the branch, an unsigned commit, a merge
with a failing or missing required check, a merge from a stale branch, or a
merge method other than a merge commit.

The evidence therefore shows that the protection is configured as intended
and in effect for `main`. It does not independently show that GitHub
rejects the prohibited operations. A local Git check or a dry-run push is
not evidence of server-side enforcement. Any later enforcement test needs a
separate maintainer approval and an agreed scope, and runs on a disposable
ref or repository, never on `main`.

### Commit signatures

At 2026-12-14T13:48:35Z, with `main` at
`cebdd4792bc6bc96241b5be3867fc6084316b554`, the [commits API] reported
every commit on `main` as verified with reason `valid`:

| Commit | Change | Parents | Signature |
| --- | --- | --- | --- |
| `9596178` | Initial commit | None | PGP signature by GitHub |
| `1e65ed0` | Bootstrap commit of pull request #11 | `9596178` | SSH signature by the author |
| `69d202b` | Regular merge of pull request #11 | `9596178`, `1e65ed0` | PGP signature by GitHub |
| `3ed5a22` | Governance record commit of pull request #12 | `69d202b` | SSH signature by the author |
| `bb9307c` | Regular merge of pull request #12 | `69d202b`, `3ed5a22` | PGP signature by GitHub |
| `eeacbf2` | Security settings commit of pull request #13 | `bb9307c` | SSH signature by the author |
| `17aae8b` | Regular merge of pull request #13 | `bb9307c`, `eeacbf2` | PGP signature by GitHub |
| `2bbbd15` | Ruleset record commit of pull request #14 | `17aae8b` | SSH signature by the author |
| `cebdd47` | Regular merge of pull request #14, the first under the ruleset | `17aae8b`, `2bbbd15` | PGP signature by GitHub |

Every pull request was merged with a regular merge commit whose first
parent is the previous `main` and whose second parent is the branch commit,
so the history of each branch is preserved. No commit reached `main`
outside a pull request after the initial commit.

## Actions and dependency security

The Actions settings rest on the maintainer's report. The dependency and
code security settings rest on the maintainer's screenshots of
**Settings > Advanced Security**, the dependency graph, and the security
alert pages of this repository, taken on 2026-12-14 and summarized in #8.

| Control | Setting | Evidence |
| --- | --- | --- |
| Workflows | `Quality` and `Workflow analyzers`; see [continuous integration](ci.md) | Passed on pull request #11, [Quality run on the pull request] and [Workflow analyzers run on the pull request], and on the push of its merge to `main`, [Quality run on main] and [Workflow analyzers run on main], including the online zizmor audits |
| Allowed actions | Actions from OpenTLV and selected external actions only; no blanket allowance for actions created by GitHub or by Marketplace verified creators | Reported by the maintainer on 2026-12-14. The individual entries of the external action allowlist were not inspected |
| Action pinning | Full-length commit SHA required for every action | Reported by the maintainer on 2026-12-14 |
| Default `GITHUB_TOKEN` permissions | Read-only | Reported by the maintainer on 2026-12-14. Every workflow also sets `contents: read` |
| GitHub Actions creating or approving pull requests | Not allowed | Reported by the maintainer on 2026-12-14 |
| Fork pull request workflows | Approval required for all external contributors | Changed by the maintainer on 2026-12-14. That the setting persisted after saving has not been confirmed |
| Dependency graph | Enabled | Settings screenshot. For commit `69d202b`, the graph listed 43 entries: the direct and transitive pip dependencies and four GitHub Actions references, `actions/checkout` and `actions/setup-python` in each workflow, pinned to full commit SHAs. The [pip graph update run] on `main` succeeded the same day |
| Automatic dependency submission | Disabled | Settings screenshot. The requirements files and workflows are static manifests, so the dependency graph needs no submission |
| Dependabot alerts | Enabled; one auto-triage rule enabled | Settings screenshot. The alert page showed 0 open and 0 closed alerts. The contents of the auto-triage rule were not inspected |
| Dependabot security updates | Enabled; grouped security updates disabled | Settings screenshot |
| Dependabot malware alerts | Disabled | Settings screenshot |
| Dependabot version updates | Monthly for GitHub Actions and pip only; see [Dependabot updates](development.md#dependabot-updates) | Configured in `.github/dependabot.yml`, which covers every manifest in the repository. The Dependabot tab showed GitHub Actions job `1788898425` and pip job `1788898456` succeeding without affecting pull requests; see the [GitHub Actions update run] and [pip update run] |
| Secret scanning and push protection | Enabled through Secret Protection | Settings screenshot. The secret scanning page showed 0 open and 0 closed alerts |
| Private vulnerability reporting | Enabled | Settings screenshot; the [private vulnerability reporting] API also returned `enabled: true`. Opening the reporting form as a signed-in non-maintainer remains unverified |
| CodeQL code scanning | Default setup for GitHub Actions | Enabled with maintainer approval during the audit in #8, and confirmed by a settings screenshot. GitHub Actions is the only language (1/1), because the repository contains no other code. Default query suite, standard GitHub-hosted runner, scans on pushes and pull requests targeting `main` and protected branches, and a weekly scheduled scan. No advanced CodeQL workflow exists, so no analysis is duplicated |
| Copilot Autofix | Enabled | Settings screenshot |
| Code scanning failure thresholds | High or higher for security alerts; errors only for standard alerts | Settings screenshot |

The alert counts are point-in-time observations. They do not show that no
vulnerable dependency or exposed secret exists. CodeQL is not a required
status check, and the `main` ruleset does not require it at this stage.
When the repository gains Python code, confirm that default setup analyzes
it, because the automatic addition of new languages was not verified.

Changes made after 2026-12-14 were not verified. These settings require
authenticated access to inspect, and a missing API property does not show
that a feature is disabled. Follow the [secret protection procedure], the
[private reporting routes], and the [adoption guide] when checking them.
Change a setting only with maintainer approval, and record the date and the
result here.

## Releases

The [release process](releasing.md) publishes signed, immutable `v*` tags
of commits on `main`, GitHub Releases with the wheel, the source
distribution, and `SHA256SUMS`, and provenance attestations, through the
Release workflow only. Publication needs the
[publisher settings](releasing.md#publisher-settings). Each is a settings
or credentials change that a maintainer approves separately before it is
made, and records here with its date and evidence.

On 2026-12-21 at 08:06Z, before any release setting was configured,
unauthenticated requests to the [ruleset inventory including organization
rules], the [environments], the [tags], and the [releases] returned HTTP
200. The only ruleset was `main-protection` ([ruleset 29479025]), and the
repository had no environment, tag, or release. The [effective rules for
main] still came only from ruleset 29479025 and matched the
[ruleset](#ruleset) record: deletion and non-fast-forward protection,
pull requests, strict required checks `quality` and `workflow-analyzers`
from integration ID `15368`, and signed commits.

### Release implementation

Issue #35 added the following. None of it changes the `main` ruleset: the
jobs that pull requests report keep the names `quality` and
`workflow-analyzers`, and no bypass actor was added.

| Item | Implementation |
| --- | --- |
| Full CI | `.github/workflows/full-ci.yml`, which calls `quality` and `workflow-analyzers` with the online audits for one revision; see [Full CI](ci.md#full-ci) |
| Release workflow | `.github/workflows/release.yml`, the only workflow that creates release tags; see [release workflow](releasing.md#release-workflow) |
| Release content | The wheel, the source distribution, and `SHA256SUMS`, built reproducibly and verified against the candidate by `scripts/release_assets.py`; see [release contents](releasing.md#release-contents) |
| Provenance | A build provenance attestation of the wheel and the source distribution by the `attest` job |
| Changelog CLI and publisher | OpenTLV/.github at `63a5c506f72173c8e7aca02c5bd5596c59ad76d7`; see [update the release tools](releasing.md#update-the-release-tools) |

### Publisher configuration

| Setting | Status |
| --- | --- |
| Release App `opentlv-release` | On 2026-12-21 the maintainer confirmed Probe was selected in installation `183661720`. GitHub reported write access to Contents and Workflows and read access to Metadata. The publish job authenticated with the App and created the release tag. |
| `release` environment | On 2026-12-21 the deployment branch policy listed one branch, `main`, and no tags. |
| Environment variables and secrets | On 2026-12-21 the Client ID matched the `opentlv-release` App and the signing fingerprint matched the public key below. The environment listed both `RELEASE_APP_PRIVATE_KEY` and `RELEASE_SIGNING_KEY`. |
| Dedicated Probe signing key | On 2026-12-21 Marek Cingel compared the fingerprint of his local signing key with the fingerprint on protected `main` and approved `3D741091C6065686674312C42748F8C5C590E33C` for signing Probe releases. See the [public key](release-signing-key.asc) and its [validity dates](releasing.md#signing-key). |
| Tag rulesets | Verified active on 2026-12-21. [immutable-tags](https://github.com/OpenTLV/opentlv-probe/rules/30104905) blocks updates and deletions for all tags with an empty bypass list. [create-release-tags](https://github.com/OpenTLV/opentlv-probe/rules/30104913) restricts creation of `refs/tags/v*` to the release App (ID `5832221`). The five effective rules for `main` matched the configuration before activation. |
| Allowed actions | On 2026-12-21 the Actions settings required SHA pinning and allowed the commits used by the release workflow for App authentication, artifact upload and download, and attestation. |
| Immutable releases | The repository settings API reported this feature disabled on 2026-12-21. The publish job attached the assets after it created the Release. The tag rulesets protect the Git tag. |
| Default `GITHUB_TOKEN` permissions | On 2026-12-21 the workflow permissions API reported read access and pull request approval disabled. |

Record each setting with its date, the person who approved it, and its
evidence when it is configured, and verify that the effective rules for
`main` are unchanged afterwards.

On 2026-12-21, a fresh GnuPG keyring imported only the repository's
public key. With automatic key retrieval disabled, GnuPG verified the
detached signature of the local test file `signing-test.txt` and reported
`VALIDSIG` for `3D741091C6065686674312C42748F8C5C590E33C`. This is also
the value of `RELEASE_SIGNING_FINGERPRINT` in the `release` environment.

### Verification of v0.1.0-rc.1

On 2026-12-21 the release workflow published the first [Probe prerelease](https://github.com/OpenTLV/opentlv-probe/releases/tag/v0.1.0-rc.1)
from protected `main`. All jobs passed on the first attempt, including Full CI,
the release gate, attestation and publication. [Publishing run](https://github.com/OpenTLV/opentlv-probe/actions/runs/50773780270).

| Git object | ID |
| --- | --- |
| Annotated tag `v0.1.0-rc.1` | `a095c2e751cc2c1c397e95c4d638a3e4586b40a0` |
| Commit named directly by the tag | `71239e676b4d580ef1ca60443ecb14025a9b3be1` |
| Candidate tree | `358cc8ea242ab6d6b686b08232d8f3e654765d44` |

A fresh keyring containing only the public key from protected `main`
verified the tag signature with the approved fingerprint
`3D741091C6065686674312C42748F8C5C590E33C`. The published release notes
matched the notes generated from the candidate by the pinned changelog tool.

| Downloaded asset | SHA-256 |
| --- | --- |
| `opentlv_probe-0.1.0rc1-py3-none-any.whl` | `63d4c029d8ab9cb4e865191a2b0ad8388a4c2fb4fc16c42a6429818173a8222c` |
| `opentlv_probe-0.1.0rc1.tar.gz` | `57b95235990d3301c5f08f68d882e0f728da13fa11719ef930447e924095ed62` |
| `SHA256SUMS` | `216c01995ff44b2a787e43a2209a82cd05fcc1c30eea3c78f888c9b2ec8e6e5d` |

Both packages matched the downloaded checksum file and passed the asset
verifier against the tagged commit. Independent attestation verification
bound both digests to `.github/workflows/release.yml` at that commit on
`refs/heads/main` and required GitHub-hosted runners.

The following dispatches used `publish=false`. GitHub skipped attestation
and publication in all four runs.

| Workflow run | Observed result |
| --- | --- |
| [Release preview](https://github.com/OpenTLV/opentlv-probe/actions/runs/50771664377) | The reviewed candidate, Full CI and the release gate passed for `0.1.0-rc.1`. |
| [Stale candidate](https://github.com/OpenTLV/opentlv-probe/actions/runs/50772594342) | The candidate check rejected `3ad7a48` because the dispatch commit was `71239e6`. |
| [Version mismatch](https://github.com/OpenTLV/opentlv-probe/actions/runs/50773003618) | The SHA check passed. The package check rejected `0.1.0` because the candidate declared `0.1.0rc1`. |
| [Dispatch from a test branch](https://github.com/OpenTLV/opentlv-probe/actions/runs/50773307516) | The candidate check rejected the branch even though its commit and requested version matched the successful preview. |

Issue #34 tracks the first stable release.

## Licensing

The repository is distributed under the [MIT License](../LICENSE) with the
notice `Copyright (c) 2026 Marek Cingel`. Every file carries SPDX copyright
and license metadata, and the `reuse` check runs locally and in CI; see
[licensing metadata](licensing.md). The repository contains no third-party
material.

## Development readiness

On 2026-12-14, with `main` at `cebdd4792bc6bc96241b5be3867fc6084316b554`,
the repository was verified as ready for feature-development pull requests.
This completes the repository bootstrap in #1. A feature-development pull
request can start from a clean checkout, run the pinned local checks, pass
the required hosted checks, and merge under the [ruleset](#ruleset) with
signed commits. The [limitations](#limitations) below still apply.

### Clean checkout

On 2026-12-14, a fresh clone of `main` at `cebdd47` on Windows 10 with
CPython 3.11.9 followed the [development guide](development.md):

| Step | Result |
| --- | --- |
| `python -m pip install --require-hashes --only-binary=:all: -r requirements-dev.txt` | Installed the hash-locked tools |
| `python -m pip check` | No broken requirements |
| `pre-commit run --all-files` | Every hook passed; `check-symlinks` reported no files to check |
| `git status --porcelain` before and after | Empty, so the checks changed no file |
| `git diff --check origin/main` | No output |

Pull request #11 showed that representative invalid inputs fail the local
checks. The hosted `quality` job repeats the same checks on Ubuntu 24.04
with CPython 3.11, so a clean checkout is covered on Windows locally and on
Linux in CI. macOS was not checked.

### Hosted checks

The required checks passed, from the GitHub Actions app (integration ID
`15368`), on the last pull request and on the resulting `main`:

| Commit | Event | `quality` | `workflow-analyzers` |
| --- | --- | --- | --- |
| `2bbbd15` | Pull request #14 | [Run 49299415771] | [Run 49299415749] |
| `cebdd47` | Push to `main` | [Run 49300569542] | [Run 49300569516] |

The [check runs of main at cebdd47] also include `Analyze (actions)` from
CodeQL default setup, which passed and is not required. Earlier runs are
listed under [ruleset](#ruleset) and
[actions and dependency security](#actions-and-dependency-security).

### Deferred release work

On 2026-12-14, the API reported no tags, no GitHub
Releases, and no deployment environments, and the ruleset inventory,
including organization rules, contained only the `main` ruleset. The
bootstrap provisioned no publication credentials or signing material.

The [release policy] requires the following before a first release. Each
item needs its own issue and maintainer approval before work starts.

| Item | Status | Waits for |
| --- | --- | --- |
| Full CI: the trusted workflow and the jobs that must succeed for a release | Not started | The implementation language, build system, and test runner, because its jobs build and test Probe |
| Release workflow, the only creator of release tags | Not started | Full CI and a defined release content |
| Signed immutable release tags, enforced by a tag ruleset | Not configured | Nothing; follows the release policy |
| `release` environment limited to `main` | Not created | Nothing; follows the release policy |
| Publication identity: the organization release App and a private key for this repository | Not provisioned | Nothing; provision it only together with the release workflow |
| Signing identity: approved key fingerprint, owner, and verification material | Not recorded | Nothing; follows the release policy |
| Shared changelog CLI from OpenTLV/.github at a reviewed commit | Not integrated | The release workflow |
| First release | Not planned | All items above and a first implementation |

The tag ruleset, the environment, the publication identity, the signing
identity, and the changelog CLI do not depend on Probe's design. Full CI,
the release workflow, and the release content do.

This table is the state of 2026-12-14. Issue #35 added Full CI, the Release
workflow, the release assets, and the changelog CLI integration; the
[releases](#releases) section records the publisher settings and the
verified first prerelease.

### Workspace integration

OpenTLV Workspace already manages Probe as a checkout-only component without
a runtime contract, so it never runs anything from this repository. It was
added in [Workspace #108] to the repository inventory, the
editor workspace, and the integration manifest, pinned to the initial commit
`9596178`. The submodule migration in [Workspace #111] keeps
that pin. Moving the pin to a later Probe commit, or adding a runtime
contract once Probe has an implementation, is Workspace work in a Workspace
pull request. This repository needs no change for it.

### Design decisions outside the bootstrap

The following belong to dedicated design work, not to the bootstrap, and
none of them blocks feature-development pull requests that follow it:

- Architecture, implementation language and runtime, and build system.
- Test runner, test layout, and coverage.
- Parsers and format adapters, and whether Probe uses the OpenTLV library
  or other libraries.
- Command-line interface.

The first implementation adds its own tooling, configuration, and hosted
jobs. A new required check needs a change to the `main` ruleset in the same
pull request; see [check names](ci.md#check-names).

## Limitations

- The merge and Actions settings above rest on the maintainer's report. No
  screenshot of them was recorded, and the unauthenticated API does not
  expose them.
- The dependency and code security settings rest on the maintainer's
  screenshots summarized in #8. The screenshots are not stored in the
  repository.
- The issue chooser of this repository was not inspected separately, and
  the security reporting and support link targets were not opened.
- The persistence of the fork pull request approval setting still needs
  verification.
- The empty bypass list of the `main` ruleset rests on the maintainer's
  authenticated reading, because an unauthenticated response omits it.
- No negative enforcement test has been performed on `main`; see
  [enforcement testing](#enforcement-testing).
- The reporting form has not been opened as a signed-in non-maintainer.
- Push protection has not been tested with a blocked push.
- The contents of the Dependabot auto-triage rule were not inspected.
- Whether CodeQL default setup adds future languages automatically was not
  verified.
- The `dependencies` label does not exist yet.
- The clean checkout was verified locally on Windows only; Linux is
  covered by CI, and macOS was not checked.

[adoption guide]: https://github.com/OpenTLV/.github/blob/main/docs/adoption.md
[governance baseline]: https://github.com/OpenTLV/.github/blob/main/docs/governance.md
[secret protection procedure]: https://github.com/OpenTLV/.github/blob/main/docs/adoption.md#secret-scanning-and-push-protection
[private reporting routes]: https://github.com/OpenTLV/.github/blob/main/docs/adoption.md#private-reporting-routes-and-verification
[repository API]: https://api.github.com/repos/OpenTLV/opentlv-probe
[community profile]: https://api.github.com/repos/OpenTLV/opentlv-probe/community/profile
[repository labels]: https://github.com/OpenTLV/opentlv-probe/labels
[ruleset inventory including organization rules]: https://api.github.com/repos/OpenTLV/opentlv-probe/rulesets?includes_parents=true
[effective rules for main]: https://api.github.com/repos/OpenTLV/opentlv-probe/rules/branches/main
[branch API]: https://api.github.com/repos/OpenTLV/opentlv-probe/branches/main
[commits API]: https://api.github.com/repos/OpenTLV/opentlv-probe/commits?sha=main
[check runs of pull request #11]: https://api.github.com/repos/OpenTLV/opentlv-probe/commits/1e65ed07939727294642cdc5de382602e7f48c42/check-runs
[check runs of pull request #13]: https://api.github.com/repos/OpenTLV/opentlv-probe/commits/eeacbf2a3ff88c8b8e9de1d217ce6bfc7848f75e/check-runs
[check runs of main]: https://api.github.com/repos/OpenTLV/opentlv-probe/commits/69d202b06434d2c5b1eb1f9cf6a27739a9c7dba1/check-runs
[check runs of main at 17aae8b]: https://api.github.com/repos/OpenTLV/opentlv-probe/commits/17aae8b430fa349b1a50589858c13d5df1271259/check-runs
[ruleset 29479025]: https://github.com/OpenTLV/opentlv-probe/rules/29479025
[private vulnerability reporting]: https://api.github.com/repos/OpenTLV/opentlv-probe/private-vulnerability-reporting
[Quality run on the pull request]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49177318075
[Workflow analyzers run on the pull request]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49177318213
[Quality run on main]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287352452
[Workflow analyzers run on main]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287352430
[pip graph update run]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287371002
[GitHub Actions update run]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287360814
[pip update run]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287361784
[check runs of main at cebdd47]: https://api.github.com/repos/OpenTLV/opentlv-probe/commits/cebdd4792bc6bc96241b5be3867fc6084316b554/check-runs
[Run 49299415771]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49299415771
[Run 49299415749]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49299415749
[Run 49300569542]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49300569542
[Run 49300569516]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49300569516
[release policy]: https://github.com/OpenTLV/.github/blob/main/docs/releases.md
[environments]: https://api.github.com/repos/OpenTLV/opentlv-probe/environments
[tags]: https://api.github.com/repos/OpenTLV/opentlv-probe/tags
[releases]: https://api.github.com/repos/OpenTLV/opentlv-probe/releases
[Workspace #108]: https://github.com/OpenTLV/opentlv-workspace/issues/108
[Workspace #111]: https://github.com/OpenTLV/opentlv-workspace/issues/111

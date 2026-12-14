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
before merging. Use a regular merge commit to preserve the branch history.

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

On 2026-12-14, the [ruleset inventory including organization rules] and the
[effective rules for main] were empty, and the [branch API] reported `main`
as unprotected. The maintainer reported no classic branch protection
either.

The `main` ruleset is deferred to #9. It follows the [governance baseline]:

- It targets only `refs/heads/main`, requires signed commits and a pull
  request, permits only merge commits, and blocks force pushes and branch
  deletion.
- The solo-maintainer configuration requires zero approving reviews and
  requires conversation resolution. Code Owner approval, last-push approval,
  and linear history are disabled. The bypass list is empty.
- The required status checks are `quality` and `workflow-analyzers`, each
  from the GitHub Actions app (integration ID `15368`), with the branch up to
  date with `main`. The [check runs of pull request #11] reported these
  names and this app for its head commit `1e65ed0`, and the
  [check runs of main] reported them for `69d202b`.

Creating the ruleset needs separate maintainer approval. Until then, nothing
technically prevents a direct push to `main`.

### Commit signatures

On 2026-12-14, the [commits API] reported every commit on `main` as
verified with reason `valid`:

| Commit | Change | Signature |
| --- | --- | --- |
| `9596178` | Initial commit | PGP signature by GitHub |
| `1e65ed0` | Bootstrap commit of pull request #11 | SSH signature by the author |
| `69d202b` | Regular merge of pull request #11 | PGP signature by GitHub |

## Actions and dependency security

| Control | Setting | Evidence |
| --- | --- | --- |
| Workflows | `Quality` and `Workflow analyzers`; see [continuous integration](ci.md) | Passed on pull request #11, [Quality run on the pull request] and [Workflow analyzers run on the pull request], and on the push of its merge to `main`, [Quality run on main] and [Workflow analyzers run on main], including the online zizmor audits |
| Allowed actions | Actions from OpenTLV and selected external actions only; no blanket allowance for actions created by GitHub or by Marketplace verified creators | Reported by the maintainer on 2026-12-14. The individual entries of the external action allowlist were not inspected |
| Action pinning | Full-length commit SHA required for every action | Reported by the maintainer on 2026-12-14 |
| Default `GITHUB_TOKEN` permissions | Read-only | Reported by the maintainer on 2026-12-14. Every workflow also sets `contents: read` |
| GitHub Actions creating or approving pull requests | Not allowed | Reported by the maintainer on 2026-12-14 |
| Fork pull request workflows | Approval required for all external contributors | Changed by the maintainer on 2026-12-14. That the setting persisted after saving has not been confirmed |
| Dependency graph | Enabled | Reported by the maintainer on 2026-12-14. The [pip graph update run] on `main` succeeded the same day |
| Automatic dependency submission | Disabled | Reported by the maintainer on 2026-12-14. The requirements files and workflows are static manifests, so the dependency graph needs no submission |
| Dependabot alerts | Enabled | Reported by the maintainer on 2026-12-14 |
| Dependabot security updates | Enabled; grouped security updates disabled | Reported by the maintainer on 2026-12-14 |
| Dependabot malware alerts | Disabled | Reported by the maintainer on 2026-12-14 |
| Dependabot version updates | Monthly for GitHub Actions and pip; see [Dependabot updates](development.md#dependabot-updates) | Configured in `.github/dependabot.yml`. On 2026-12-14, the first [GitHub Actions update run] and [pip update run] succeeded without opening a pull request |
| Secret scanning and push protection | Enabled through Secret Protection | Reported by the maintainer on 2026-12-14 |
| Private vulnerability reporting | Enabled | Enabled by the maintainer on 2026-12-14; the [private vulnerability reporting] API returned `enabled: true` the same day. Opening the reporting form as a signed-in non-maintainer remains unverified |
| CodeQL code scanning | Not enabled | Deferred until the repository has code that CodeQL analyzes; see #8 |

Changes made after 2026-12-14 were not verified. Most of these settings
require authenticated access to inspect. Follow the
[secret protection procedure], the [private reporting routes], and the
[adoption guide] when checking them. Change a setting only with maintainer
approval, and record the date and the result here. Further security
verification belongs to #8.

## Licensing

The repository is distributed under the [MIT License](../LICENSE) with the
notice `Copyright (c) 2026 Marek Cingel`. Every file carries SPDX copyright
and license metadata, and the `reuse` check runs locally and in CI; see
[licensing metadata](licensing.md). The repository contains no third-party
material.

## Limitations

- The merge, Actions, and security settings above, except private
  vulnerability reporting, rest on the maintainer's report. No screenshot of
  this repository's settings was recorded, and the unauthenticated API does
  not expose them.
- The issue chooser of this repository was not inspected separately, and
  the security reporting and support link targets were not opened.
- The persistence of the fork pull request approval setting and the entries
  of the external action allowlist were not checked.
- `main` has no ruleset or branch protection until #9. No enforcement test
  has been performed.
- The reporting form has not been opened as a signed-in non-maintainer.
- The `dependencies` label does not exist yet.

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
[check runs of main]: https://api.github.com/repos/OpenTLV/opentlv-probe/commits/69d202b06434d2c5b1eb1f9cf6a27739a9c7dba1/check-runs
[private vulnerability reporting]: https://api.github.com/repos/OpenTLV/opentlv-probe/private-vulnerability-reporting
[Quality run on the pull request]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49177318075
[Workflow analyzers run on the pull request]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49177318213
[Quality run on main]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287352452
[Workflow analyzers run on main]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287352430
[pip graph update run]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287371002
[GitHub Actions update run]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287360814
[pip update run]: https://github.com/OpenTLV/opentlv-probe/actions/runs/49287361784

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
status check, and the `main` ruleset in #9 does not require it at this
stage. When the repository
gains Python code, confirm that default setup analyzes it, because the
automatic addition of new languages was not verified.

Changes made after 2026-12-14 were not verified. These settings require
authenticated access to inspect, and a missing API property does not show
that a feature is disabled. Follow the [secret protection procedure], the
[private reporting routes], and the [adoption guide] when checking them.
Change a setting only with maintainer approval, and record the date and the
result here.

## Licensing

The repository is distributed under the [MIT License](../LICENSE) with the
notice `Copyright (c) 2026 Marek Cingel`. Every file carries SPDX copyright
and license metadata, and the `reuse` check runs locally and in CI; see
[licensing metadata](licensing.md). The repository contains no third-party
material.

## Limitations

- The merge and Actions settings above rest on the maintainer's report. No
  screenshot of them was recorded, and the unauthenticated API does not
  expose them.
- The dependency and code security settings rest on the maintainer's
  screenshots summarized in #8. The screenshots are not stored in the
  repository.
- The issue chooser of this repository was not inspected separately, and
  the security reporting and support link targets were not opened.
- The persistence of the fork pull request approval setting and the entries
  of the external action allowlist were not checked.
- `main` has no ruleset or branch protection until #9. No enforcement test
  has been performed.
- The reporting form has not been opened as a signed-in non-maintainer.
- Push protection has not been tested with a blocked push.
- The contents of the Dependabot auto-triage rule were not inspected.
- Whether CodeQL default setup adds future languages automatically was not
  verified.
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

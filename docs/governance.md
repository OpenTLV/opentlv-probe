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
ruleset. The pull request that adds this record for #9 is the first merge
under it and serves as the positive test: a pull request with signed
commits and passing required checks, merged with a regular merge commit.
Its merge commit, parents, and GitHub signature verification are recorded
in #9.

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
status check, and the `main` ruleset does not require it at this stage.
When the repository gains Python code, confirm that default setup analyzes
it, because the automatic addition of new languages was not verified.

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

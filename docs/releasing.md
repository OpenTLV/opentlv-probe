<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Releasing OpenTLV Probe

This document describes what a Probe release contains, how the Release
workflow builds, checks, and publishes it, which settings publication needs,
and how maintainers and users verify a release. It applies the organization
[release policy] to OpenTLV/opentlv-probe. Where this document is silent,
the release policy applies.

## Release contents

A Probe release consists of:

- The signed, annotated Git tag `v<version>` of one commit on protected
  `main`, the candidate.
- The GitHub Release titled `OpenTLV Probe <version>` for that tag. Its
  body is the matching `CHANGELOG.md` section, prepared by the organization
  changelog CLI.
- Three Release assets, built from the candidate:

  | Asset | Contents |
  | --- | --- |
  | `opentlv_probe-<package version>-py3-none-any.whl` | The installable wheel: the `opentlv_probe` package with its schemas, examples, and transcripts, the `opentlv-probe` console script, and the license |
  | `opentlv_probe-<package version>.tar.gz` | The source distribution: `pyproject.toml`, `README.md`, `LICENSE`, `PKG-INFO`, and `src/opentlv_probe/` |
  | `SHA256SUMS` | The SHA-256 digests of the wheel and the source distribution, in `sha256sum` format |

- A [GitHub build provenance attestation] for the wheel and the source
  distribution. It binds their digests to this repository, the
  `release.yml` workflow on `refs/heads/main`, the candidate commit, and the
  run.

The source distribution holds only what building the wheel needs. The
documentation, tests, and changelog are in the tagged commit. The
**Source code** archives that GitHub adds to every Release are generated on
request and are not release assets.

Probe is not published to PyPI or any other package index. Install a
release from its wheel, as described in
[verify a release](#verify-a-release).

### Versions

The release version is the full [SemVer 2.0.0] version of the first dated
`CHANGELOG.md` section, without the `v`, as the release policy requires.
Python packages use [PEP 440] versions, so `pyproject.toml` declares the
corresponding package version. Probe releases use only the SemVer forms
that have one:

| Release version | Package version | Tag | GitHub Release |
| --- | --- | --- | --- |
| `X.Y.Z` | `X.Y.Z` | `vX.Y.Z` | Final |
| `X.Y.Z-alpha.N` | `X.Y.ZaN` | `vX.Y.Z-alpha.N` | Prerelease |
| `X.Y.Z-beta.N` | `X.Y.ZbN` | `vX.Y.Z-beta.N` | Prerelease |
| `X.Y.Z-rc.N` | `X.Y.ZrcN` | `vX.Y.Z-rc.N` | Prerelease |

For example, `0.1.0-rc.1` requires `version = "0.1.0rc1"`. Other prerelease
labels and build metadata are refused. Between releases `pyproject.toml`
declares a development version such as `0.1.0.dev0`, which no release can
use. `opentlv-probe --version` prints the package version.

```sh
python -B scripts/release_assets.py version --version 0.1.0-rc.1
```

prints the package version when `pyproject.toml` declares it, and fails
otherwise.

### Asset contract

`scripts/release_assets.py` builds and checks the assets with the locked
build backend from `requirements-test.txt`.

`build` builds from a clean checkout only. It sets `SOURCE_DATE_EPOCH` to
the commit time of `HEAD`, builds the wheel and the source distribution
twice and requires identical bytes, then builds the wheel again from the
unpacked source distribution and requires the same bytes. It writes the
assets and `SHA256SUMS` to an empty directory.

`verify` checks a directory against a candidate commit and fails unless:

- The directory holds exactly the wheel, the source distribution, and
  `SHA256SUMS`, named for the package version of the candidate, which must
  correspond to the release version if one is given.
- `SHA256SUMS` lists the wheel and the source distribution, one line each,
  sorted by name, with LF line endings, and both digests match.
- The package files of the wheel are exactly the files under
  `src/opentlv_probe/` of the candidate, byte for byte. Its `.dist-info`
  holds only `METADATA`, `WHEEL`, `RECORD`, `entry_points.txt`, and the
  license, and `RECORD` lists every file with its digest and size.
- The wheel metadata matches `pyproject.toml` of the candidate: name,
  version, required Python version, license expression and file, runtime
  dependencies, and console scripts. The wheel tag is `py3-none-any`.
- The source distribution holds only regular files under
  `opentlv_probe-<package version>/`: the files of the candidate listed
  above, byte for byte, and a `PKG-INFO` identical to the wheel metadata.

The [`quality` job](ci.md#quality) builds and verifies the assets on every
pull request and push, installs the verified wheel with the hash-locked
runtime dependencies and no package index, runs `pip check`, and runs the
whole test suite and both stub executions against that installation. The
same commands build and check the assets locally:

```sh
python -m pip install --require-hashes --only-binary=:all: -r requirements-test.txt
python -B scripts/release_assets.py build --output build/release-assets
python -B scripts/release_assets.py verify --dir build/release-assets --sha "$(git rev-parse HEAD)"
```

## Release workflow

`.github/workflows/release.yml` runs only on a manual dispatch:

| Input | Value |
| --- | --- |
| `candidate-sha` | The full, lowercase SHA of the reviewed candidate. It must be the tip of `main` when the workflow is dispatched |
| `version` | The release version of the first dated changelog section, such as `0.1.0-rc.1` |
| `publish` | Off by default. When off, the workflow validates the candidate and its assets and stops before attestation and publication |

| Order | Job | Runs | Fails or is skipped when |
| --- | --- | --- | --- |
| 1 | `candidate` | Requires a dispatch on protected `main` of the candidate, records its tree, requires the package version of `version`, and prepares the release notes with the [pinned release tools](#update-the-release-tools) | The run is not a dispatch on `refs/heads/main`, `main` is not protected, `candidate-sha` is not the full dispatch commit, `pyproject.toml` does not declare the package version of `version`, or the changelog has no valid section for `version` |
| 2 | `full-ci` | [Full CI](ci.md#full-ci) for the same commit with `version`: `quality`, which builds, verifies, installs, and tests the assets and uploads them as the `release-assets` artifact; then `workflow-analyzers` with the online audits; then the `full-ci` aggregate | Any check fails. Skipped when `candidate` fails |
| 3 | `release-gate` | After any result of the jobs above, unless the run is cancelled. Verifies the uploaded assets against the candidate and writes the release evidence, including the asset digests, to the run summary | `candidate` or `full-ci` did not succeed, Full CI did not return the candidate SHA as its `candidate-sha` output, or the assets fail `verify` |
| 4 | `attest` | Only with `publish`, on protected `main`, after `candidate` and `release-gate` succeeded. Verifies the assets again and attests the wheel and the source distribution listed in `SHA256SUMS` | Skipped unless every condition holds. Fails when the assets fail `verify` or the attestation fails |
| 5 | `publish` | Only with `publish`, on protected `main`, after `candidate`, `release-gate`, and `attest` succeeded. Enters the `release` environment, verifies the assets again, rebuilds the notes from the same commit and tool pin, runs the organization publisher, and attaches the assets | Skipped unless every condition holds. Fails when the assets fail `verify`, the publisher stops, or the Release assets do not match |

Every job checks out the commit of the run with no credentials and fails
when the checkout differs. The workflow token is read-only. Only `attest`
can request the OIDC token that signs the provenance, and it cannot read the
`release` environment. Only `publish` uses the `release` environment, so
only it can read the App key and the signing key. It runs in the single
`release-publication` concurrency group across versions without cancelling
a publication in progress.

The assets are built once, by the `quality` job of Full CI in the same run,
and tested there. Every later job downloads that artifact, which
`actions/download-artifact` checks against its upload digest, and verifies
it against the candidate before using it. Publication never rebuilds the
assets.

The publisher, `scripts/publish_release.py` of OpenTLV/.github, creates
the signed tag on the candidate, verifies its signature against
`RELEASE_SIGNING_FINGERPRINT`, its name and its direct commit target, pushes
only that tag without force, and creates the Release with `--verify-tag`,
marked as a prerelease exactly when the version has a prerelease part. A
retry reuses a matching tag and stops on any conflict, as the
[retry rules] describe.

After the Release exists, `release_assets.py attach` uploads the assets
that the Release lacks. It then reads the Release assets back and requires
exactly the three names, the `uploaded` state, and GitHub's recorded
SHA-256 digests to match the verified files. Until this step finishes, the
Release is visible without some or all of its assets.

The release evidence in the run summary records the repository, version,
package version, tag, candidate SHA, candidate tree, ref, run URL and
attempt, the job results, the digest of each asset, and the `publish`
input.

## Publisher settings

Publication needs these settings. Each is a change to repository or
organization settings, so a maintainer approves it separately, applies it
as the release policy describes, and records it in the
[governance record](governance.md#releases). Until the App, the
environment variables and secrets, and the allowlist entries are configured,
`attest` or `publish` fails before a tag or Release is created. GitHub
creates a missing environment without protection rules when a job first
refers to it, so create and restrict `release` before the first dispatch
with `publish` on.

| Setting | Value |
| --- | --- |
| Release App | The organization release App `opentlv-release`, installed on this repository among its selected repositories, with a private key generated only for this repository, and on no branch bypass list |
| `release` environment | Deployment limited to the single **Branch** rule `main`, with no tag rules. Variables `RELEASE_APP_CLIENT_ID` and `RELEASE_SIGNING_FINGERPRINT`; secrets `RELEASE_APP_PRIVATE_KEY` and `RELEASE_SIGNING_KEY` |
| Signing identity | A dedicated Probe signing key: the approved fingerprint, its owner and approval date, and the public key, retained independently of the tags it verifies. See [signing key](#signing-key) |
| Tag rulesets | `immutable-tags`: updates and deletions of all tags restricted, empty bypass list. `create-release-tags`: creation of `refs/tags/v*` restricted, only the release App as an **Always allow** bypass actor |
| Allowed actions | The commits pinned in the Release workflow of `actions/create-github-app-token`, `actions/upload-artifact`, `actions/download-artifact`, and `actions/attest`; see [action pins](ci.md#action-pins) |
| Immutable releases | Disabled, because the assets are attached after the Release is created, which immutable releases reject |
| Default token | Remains read-only |
| `main` ruleset | Unchanged. The release adds no required check and no bypass actor |

### Configure the tag rulesets

The ruleset payloads are the reviewed files of OpenTLV/.github at the
release tools pin. The creation ruleset already names the organization
release App by its numeric App ID. In Bash with jq and an authenticated
GitHub CLI, download both files, inspect the existing rulesets, then create
each missing ruleset once and record the returned ID, as in
[enforce and verify immutable tags]:

```sh
set -euo pipefail
tools=63a5c506f72173c8e7aca02c5bd5596c59ad76d7
endpoint=repos/OpenTLV/opentlv-probe/rulesets
mkdir -p build/release
for f in immutable-tags.json create-release-tags.json; do
  curl -fsSL "https://raw.githubusercontent.com/OpenTLV/.github/$tools/.github/rulesets/$f" -o "build/release/$f"
done
gh api --paginate "$endpoint?includes_parents=true&per_page=100" --jq '.[] | [.id,.source,.target,.name] | @tsv'
gh api --method POST "$endpoint" --input build/release/immutable-tags.json --jq .id
gh api --method POST "$endpoint" --input build/release/create-release-tags.json --jq .id
```

Then read both back with an account that can inspect bypass actors, and
confirm that the effective rules for `main` still come only from the
`main-protection` ruleset:

```sh
for id in "${immutable_id:?Set the immutable-tags ruleset ID}" "${creation_id:?Set the create-release-tags ruleset ID}"; do
  gh api "$endpoint/$id" --jq '{name,target,enforcement,conditions,rules,bypass_actors}'
done
gh api repos/OpenTLV/opentlv-probe/rules/branches/main --jq '[.[] | [.type, .ruleset_id]]'
```

### Create the signing key

Create a dedicated Ed25519 signing key for Probe with an expiration date,
as in step 3 of the [publisher setup], on a trusted workstation. Use a user
ID that names the repository and contains no email address, such as
`Marek Cingel (OpenTLV/opentlv-probe release signing)`, so that the
published public key carries no address. Export the public key to
`docs/release-signing-key.asc`, verify a test signature in a keyring that
holds only that file, and set the environment variables and secrets as in
step 4. Commit the public key and record the fingerprint in
[signing key](#signing-key) and in the governance record in one pull
request.

## Rehearse without publishing

A dispatch with `publish` off runs every check of a release without
credentials and creates no attestation, tag, or Release. Use it to test the
release guard safely on `main`:

| Dispatch | Expected result |
| --- | --- |
| A reviewed tip of `main` with a version that the changelog has a dated section for and `pyproject.toml` declares | `candidate`, Full CI, and `release-gate` succeed and record the evidence and the asset digests; `attest` and `publish` are skipped |
| The same with a `candidate-sha` that is not the tip of `main` | `candidate` fails, Full CI is skipped, `release-gate` fails, `attest` and `publish` are skipped |
| A version that `pyproject.toml` does not declare, such as any version while it declares a development version | `candidate` fails at the package version, and the rest as above |
| A version without a dated changelog section | `candidate` fails at the release notes, and the rest as above |
| A version with build metadata or another prerelease label, such as `0.1.0+build.1` or `0.1.0-dev.1` | `candidate` fails at the package version, and the rest as above |
| On a branch other than `main` | `candidate` fails, and the rest as above |

```sh
repo=OpenTLV/opentlv-probe
gh workflow run release.yml --repo "$repo" --ref main \
  -f candidate-sha="${candidate:?Set the reviewed commit}" -f version="${version:?Set the version}" -f publish=false
gh run list --repo "$repo" --workflow release.yml --branch main --event workflow_dispatch --commit "$candidate"
```

A rehearsal does not exercise the attestation, the App token, the
signature, the tag rulesets, the Release, or the asset upload. The first
prerelease exercises them, and the release policy describes a
[rehearsal in a disposable repository] for the full path including its
failure cases.

## Publish a release

1. Confirm the [publisher settings](#publisher-settings) and their record
   in the governance record.
2. Prepare the release in a pull request: set the package version in
   `pyproject.toml`, move the pending changelog entries into
   `## [<version>] - YYYY-MM-DD`, leave `Unreleased` empty, and update the
   link definitions, as the [contribution guidelines] describe. Publish a
   prerelease, such as `0.1.0-rc.1`, before the first final version.
3. After the pull request is merged, check out the merge commit, confirm
   that it is still the tip of `main`, and review the notes that the pinned
   CLI prepares:

   ```sh
   set -euo pipefail
   repo=OpenTLV/opentlv-probe
   tools=63a5c506f72173c8e7aca02c5bd5596c59ad76d7
   git fetch origin main
   test "$(git rev-parse origin/main)" = "${candidate:?Set the reviewed merge commit}"
   test -z "$(git status --porcelain)"
   git switch --detach "$candidate"
   python -B scripts/release_assets.py version --version "${version:?Set the version}"
   mkdir -p build/release
   curl -fsSL "https://raw.githubusercontent.com/OpenTLV/.github/$tools/scripts/release_notes.py" \
     -o build/release/release_notes.py
   GITHUB_REPOSITORY="$repo" python -B build/release/release_notes.py \
     --changelog CHANGELOG.md --version "$version" --output build/release/notes.md
   cat build/release/notes.md
   ```

4. Optionally [rehearse](#rehearse-without-publishing) the candidate with
   `publish` off. Then dispatch it with `publish` on, and follow the run:

   ```sh
   gh workflow run release.yml --repo "$repo" --ref main \
     -f candidate-sha="$candidate" -f version="$version" -f publish=true
   gh run watch "${run_id:?Set the run ID}" --repo "$repo" --exit-status
   ```

5. [Verify the release](#verify-a-release) and record the run, the
   candidate SHA and tree, the tag object ID, the asset digests, and the
   verification results in the release issue. Complete the milestone as the
   release policy describes.
6. Set `pyproject.toml` back to a development version of the next release,
   such as `0.1.1.dev0`, in a later pull request.

If `main` advanced between review and dispatch, `candidate` fails; review
the new tip instead. Never create, move, or delete a release tag by hand.

### Retry and recovery

To retry an interrupted publication, use **Re-run failed jobs** on the
original run, which keeps its version, candidate, and `release-assets`
artifact, as the [retry rules] describe:

| State after the interruption | Retry |
| --- | --- |
| No tag and no Release | Publishes as a first attempt with the same assets |
| Tag, no Release | The publisher verifies and reuses the tag and creates the Release; the assets are then attached |
| Tag and Release, some assets missing | The publisher verifies the tag and the Release; only the missing assets are uploaded |
| Tag and Release with all assets | Every check passes without a change |
| An asset with the expected name and another digest or an incomplete upload, or an unexpected asset | `attach` stops. A maintainer reviews the Release, deletes only the faulty asset, and re-runs the failed jobs |
| A conflicting tag or Release | The publisher stops for maintainer review; the tag is immutable |

Limits of recovery:

- A re-run needs the `release-assets` artifact of the original run. When it
  has expired under the repository's artifact retention period, or after
  the 30 days in which GitHub allows a re-run, the run cannot finish. If its
  tag already exists, it stays immutable on the candidate. A maintainer then
  decides whether to complete the Release from a new run of the same
  candidate, which requires that `main` still points to it, or to publish a
  new version.
- A failed run can leave an attestation for assets that were never
  published. It names the same digests, workflow, and commit, so it does not
  vouch for other content.
- An `uploaded` asset is never replaced automatically. Deleting an asset
  is a manual maintainer action, recorded in the release issue.

## Signing key

| Probe release signing key | Value |
| --- | --- |
| Public key | [Download the ASCII-armored Ed25519 key](release-signing-key.asc) |
| Fingerprint | `3D741091C6065686674312C42748F8C5C590E33C` |
| Owner | Marek Cingel |
| Approved for signing Probe releases | 2026-12-21 by Marek Cingel |
| Created | 2026-12-21 |
| Expires | 2027-12-21 |

Use the fingerprint on protected `main` to verify a release tag. The
[publisher configuration](governance.md#publisher-configuration) records
the test signature and the maintainer's fingerprint check. On rotation, keep
each earlier fingerprint and validity period here for verifying older tags.

## Verify a release

Run these commands in Bash from a clean checkout, with GnuPG, Python, jq,
and an authenticated GitHub CLI. Set `version` and `candidate` from the
release record, `public_key` to a copy of the [public key](#signing-key)
taken from protected `main`, and `fingerprint` to the approved signing
fingerprint. First check the signed tag:

```sh
set -euo pipefail
repo=OpenTLV/opentlv-probe
tag="v${version:?Set the version}"
ref="refs/tags/$tag"
mkdir -p build/release
git fetch --no-tags "https://github.com/$repo.git" "+$ref:$ref"
test "$(git cat-file -t "$ref")" = tag
test "$(git cat-file tag "$ref" | sed -n '1,3p')" = \
  "$(printf 'object %s\ntype commit\ntag %s\n' "${candidate:?Set the candidate SHA}" "$tag")"
(
  export GNUPGHOME="$(mktemp -d "$PWD/build/release/gpg.XXXXXX")"
  export MSYS2_ENV_CONV_EXCL=GNUPGHOME
  gpg --import "${public_key:?Set the approved public key}"
  git -c gpg.format=openpgp -c gpg.program=gpg verify-tag --raw "$ref" 2>&1 |
    tee build/release/tag-signature.txt
  grep -F "[GNUPG:] VALIDSIG ${fingerprint:?Set the approved fingerprint} " build/release/tag-signature.txt
)
git rev-parse "$ref^{tree}"
```

The last command prints the tree of the release, which must equal the
candidate tree in the run summary. Then download the assets into an empty
directory and check them against `SHA256SUMS`, the tagged commit, and their
provenance attestations:

```sh
test -z "$(git status --porcelain)"
git switch --detach "$ref"
assets=build/release/assets
gh release download "$tag" --repo "$repo" --dir "$assets"
(cd "$assets" && sha256sum --check --strict SHA256SUMS)
python -B scripts/release_assets.py verify --dir "$assets" --sha "$candidate" --version "$version"
for file in "$assets"/opentlv_probe-*; do
  gh attestation verify "$file" --repo "$repo" \
    --signer-workflow "$repo/.github/workflows/release.yml" \
    --source-ref refs/heads/main --source-digest "$candidate" --deny-self-hosted-runners
done
```

`verify` checks the assets against the files of the tagged commit, as the
[asset contract](#asset-contract) describes, so it does not depend on the
local build toolchain. Then compare the Release with the notes that the
release tools pinned in the tagged `release.yml` prepare from the tagged
changelog:

```sh
tools=$(sed -n 's/^ *ref: \([0-9a-f]\{40\}\)$/\1/p' .github/workflows/release.yml | sort -u)
test "$(printf '%s\n' "$tools" | wc -l)" = 1
curl -fsSL "https://raw.githubusercontent.com/OpenTLV/.github/$tools/scripts/release_notes.py" \
  -o build/release/release_notes.py
GITHUB_REPOSITORY="$repo" python -B build/release/release_notes.py \
  --changelog CHANGELOG.md --version "$version" --output build/release/expected-notes.md
gh api "repos/$repo/releases/tags/$tag" > build/release/release.json
case "$version" in *-*) prerelease=true ;; *) prerelease=false ;; esac
jq -e --arg tag "$tag" --arg title "OpenTLV Probe $version" --argjson prerelease "$prerelease" \
  --rawfile notes build/release/expected-notes.md '
  .tag_name == $tag and .name == $title and .draft == false and .prerelease == $prerelease
  and .body == $notes and ([.assets[].name] | sort) == ([$ARGS.positional[]] | sort)
' build/release/release.json --args $(ls "$assets")
```

Finally, check the publishing run record. Its workflow is
`.github/workflows/release.yml`, its event `workflow_dispatch`, its branch
`main`, and its head SHA the candidate, and every job of the recorded
attempt succeeded. A run without successful `release-gate`, `attest`, and
`publish` jobs does not qualify a release. Retain the run record with the
release evidence, because GitHub deletes run logs after the retention
period.

```sh
gh run view "${run_id:?Set the run ID}" --repo "$repo" \
  --json url,attempt,event,headBranch,headSha,workflowName,conclusion,jobs
```

### Install a release

Users who only install Probe need the downloaded wheel and `SHA256SUMS`.
Check the digest, and preferably the provenance attestation as above, then
install the wheel into a virtual environment with Python 3.11 or later:

```sh
sha256sum --check --strict SHA256SUMS
python -m pip install ./opentlv_probe-*-py3-none-any.whl
opentlv-probe --version
```

`pip` installs the runtime dependency `jsonschema` from the package index.
To install only the versions that Probe was tested with, first install the
hash-locked `requirements-test.txt` of the tagged commit, then the wheel
with `--no-deps --no-index`.

### Trust model

The release signing key is the root of trust for the tagged source. Only
the `publish` job can use the private key, in the protected `release`
environment. The tag rulesets allow only the release App to create `v*`
tags and block updates and deletions of all tags.

`SHA256SUMS` is not signed. It detects transfer errors and changes to one
asset alone. An attacker who can replace the assets can also replace the
checksums. `release_assets.py verify` binds the asset contents to the
signed tag, and the provenance attestation binds their digests to the
release workflow run on `main` for the tagged commit. The attestation
additionally depends on GitHub's OIDC issuer and the public Sigstore
instance, whose transparency log records it.

## Update the release tools

The `candidate` and `publish` jobs check out OpenTLV/.github at one
reviewed full commit SHA, `63a5c506f72173c8e7aca02c5bd5596c59ad76d7`.
Dependabot does not update this pin. To update it, review the changes to
`scripts/release_notes.py`, `scripts/publish_release.py`, the rulesets, and
the release policy since the current pin, then replace the SHA in both jobs
and in this document in one pull request. Run the changelog CLI of the new
pin on the current changelog and on a dated rehearsal section before
merging, and rehearse a release with `publish` off after merging.

The release workflow runs the publisher with `-P`, so this repository's own
`scripts/` directory cannot shadow the `scripts` package of the tools.

[release policy]: https://github.com/OpenTLV/.github/blob/main/docs/releases.md
[publisher setup]: https://github.com/OpenTLV/.github/blob/main/docs/releases.md#set-up-the-opentlvgithub-publisher
[retry rules]: https://github.com/OpenTLV/.github/blob/main/docs/releases.md#retry-an-interrupted-publication
[enforce and verify immutable tags]: https://github.com/OpenTLV/.github/blob/main/docs/releases.md#enforce-and-verify-immutable-tags
[rehearsal in a disposable repository]: https://github.com/OpenTLV/.github/blob/main/docs/releases.md#test-in-a-disposable-repository
[contribution guidelines]: https://github.com/OpenTLV/.github/blob/main/CONTRIBUTING.md#changelogs
[GitHub build provenance attestation]: https://docs.github.com/en/actions/concepts/security/artifact-attestations
[SemVer 2.0.0]: https://semver.org/spec/v2.0.0.html
[PEP 440]: https://peps.python.org/pep-0440/

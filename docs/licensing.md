<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# Licensing metadata

This repository follows the [REUSE Specification 3.3]. Every file states its
copyright holders and license as SPDX tags, and the `reuse` pre-commit hook
rejects files without them. See the [development guide](development.md) for
how to install and run the hook.

## License

The repository is distributed under the MIT License. `LICENSE` holds the
license notice. `LICENSES/MIT.txt` holds the same text under its SPDX
identifier, as the REUSE Specification requires. Keep the two files
identical.

## File headers

Every file that supports comments carries an SPDX header in its own comment
syntax, followed by a blank line:

```text
# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT
```

Markdown files use an HTML comment, which GitHub does not render:

```markdown
<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->
```

- Name the actual author or rights holder and the year of the contribution.
  Do not copy the example's name or year onto someone else's work.
- When editing a file, keep its existing copyright lines. Add your own
  `SPDX-FileCopyrightText` line for a substantial contribution.
- Contributors keep the copyright in their contributions. An MIT
  contribution does not assign copyright to another person or to the
  OpenTLV organization.

## Files without comment syntax

JSON has no comment syntax, so JSON files cannot carry a header. Binary
files, such as TLV-encoded samples, cannot carry one either.
`REUSE.toml` covers such files, and files that a tool regenerates
completely, such as the uv-generated `requirements-*.txt` locks. It lists
each file by its exact path.

Do not add glob patterns to `REUSE.toml`. A pattern would attribute files
to the listed holders before anyone has written them, and new files without
metadata would pass the check. For a new file without comment syntax,
either add its exact path to an annotation that names its actual holders,
or add a `<file>.license` sidecar that contains the SPDX tags. When someone
else substantially changes a listed file, move the path to its own
annotation that lists every holder.

The REUSE Specification exempts `LICENSE`, the texts under `LICENSES/`,
`REUSE.toml`, and `.license` sidecars. Files that Git ignores are not
checked.

## Corpus test data

The tests read case data, schemas and lifecycle logs from an external
Corpus checkout, where the files retain their licensing metadata.
Probe's scripted observations in `tests/data/phase-1-responses.json` and
`tests/data/known-defect-responses.json`, the synthetic declarations in
`tests/data/known-defects.json`, and the generated baseline in
`tests/data/reference-runs.json` carry the MIT license recorded in
`REUSE.toml`. See the [test data
inventory](../tests/data/README.md) for the source revision and setup.

## Third-party material

The repository contains no third-party code, data, or documents. Code,
TLV-encoded samples, and captures taken from a specification, a standard,
a device, or another project are third-party material. Before adding any:

1. Confirm that its license permits redistribution and is compatible with
   the MIT License. Do not add material whose redistribution rights are
   unknown.
2. Keep its upstream copyright and license notices.
3. Add its license text to `LICENSES/` under the SPDX identifier, and give
   the files their own REUSE annotation or sidecars with that identifier.
4. Record its source, revision, and modifications in the pull request and,
   where its license requires, next to the files.

Do not add samples or captures that contain personal data, credentials, or
other sensitive values, even when their license permits redistribution.

Contributor tools are installed from PyPI and are not redistributed here.
Their licenses do not apply to the files they check.

## Dependencies

Probe's dependencies are installed from PyPI and are not redistributed
here. A new runtime dependency or build backend needs a license that is
compatible with the MIT License, reviewed before it is added:

| Package | Role | License |
| --- | --- | --- |
| `jsonschema` | Runtime | MIT |
| `attrs`, `jsonschema-specifications`, `referencing`, `rpds-py` | Runtime, through `jsonschema` | MIT |
| `typing-extensions` | Runtime, through `referencing`, on Python before 3.13 | PSF-2.0 |
| `flit-core` | Build backend only; not installed with Probe | BSD-3-Clause |

The licenses were taken from the package metadata of the versions in
`requirements-test.txt`.

## Checking the metadata

The `reuse` hook runs `reuse lint` on every commit. To run it alone:

```sh
pre-commit run reuse --all-files
```

The check fails when a file lacks copyright or license information, when a
license identifier is invalid or has no text in `LICENSES/`, or when a
license text in `LICENSES/` is unused. It also checks untracked files that
Git does not ignore.

[REUSE Specification 3.3]: https://reuse.software/spec-3.3/

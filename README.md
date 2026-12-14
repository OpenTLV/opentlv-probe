<!--
SPDX-FileCopyrightText: 2026 Marek Cingel
SPDX-License-Identifier: MIT
-->

# OpenTLV Probe

OpenTLV Probe will provide tools for the inspection, analysis,
identification, and exploration of TLV-encoded data.

The repository bootstrap is complete, but it does not contain any tools
yet. The implementation language and runtime, the build system, the
parsers, and the command-line interface have not been selected; they will
be decided in dedicated design work before any implementation is added. The
repository currently provides the contributor tooling that checks
repository hygiene, JSON, TOML, YAML, Markdown, and licensing metadata, with
the same checks in continuous integration.

## Repository layout

| Path | Contents |
| --- | --- |
| `docs/` | Contributor documentation |
| `LICENSES/` | License texts referenced by the SPDX metadata |
| `.github/` | Workflows and Dependabot configuration |

No source, test, or build directories exist yet. They are added together
with the first implementation, following the selected language and
toolchain.

## Development

The [development guide](docs/development.md) describes how to set up a clean
checkout, install the pinned contributor tools, run the local quality
checks, and update the tool pins. [Continuous integration](docs/ci.md)
describes the hosted checks. The contributor tools are written in Python;
this does not select Python as the implementation language of Probe.

## Contributing

For a bug, proposal, or maintenance task, start with the
[issue chooser](https://github.com/OpenTLV/opentlv-probe/issues/new/choose).
Follow the shared [contribution guidelines] for branch names, commit messages,
pull requests, labels, and changelog entries. The [code of conduct] applies
to project discussions and reviews.

For usage questions, consult the [support guide].
Report a suspected vulnerability privately through the [security policy].

Changes reach `main` through pull requests with signed commits, as defined
by the organization [governance baseline]. The
[repository governance record](docs/governance.md) lists the settings that
maintainers have verified. Notable changes are listed in the
[changelog](CHANGELOG.md).

## License

OpenTLV Probe is distributed under the [MIT License](LICENSE). Each file
carries SPDX copyright and license metadata, as described in
[licensing metadata](docs/licensing.md).

[contribution guidelines]: https://github.com/OpenTLV/.github/blob/main/CONTRIBUTING.md
[code of conduct]: https://github.com/OpenTLV/.github/blob/main/CODE_OF_CONDUCT.md
[support guide]: https://github.com/OpenTLV/.github/blob/main/SUPPORT.md
[security policy]: https://github.com/OpenTLV/opentlv-probe/security/policy
[governance baseline]: https://github.com/OpenTLV/.github/blob/main/docs/governance.md

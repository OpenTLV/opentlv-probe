# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The `opentlv-probe` command-line interface.

`opentlv-probe select` loads one collection of a Corpus snapshot offline,
verifies it, and lists the checks that the lifecycle selection yields. It
executes nothing. Its output is informational and not a report format:

- Standard output has one line per selected check: the check ID, the
  verified definition digest, and the lifecycle state, separated by tabs.
- Standard error lists Corpus defects, excluded cases, and a summary.

Exit codes:

- 0: the snapshot has no Corpus defects and the selection is not empty.
- 1: the snapshot has a Corpus defect, or the selection is empty.
- 2: command-line misuse, including a case ID that the collection does not
  contain and a snapshot path that is not a directory.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from importlib.metadata import version
from typing import TextIO

from .model import Collection
from .selection import SelectionPolicy, select
from .snapshot import SnapshotNotFound, is_case_id, load_snapshot

EXIT_SUCCESS = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2

PROGRAM = "opentlv-probe"


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _case_id(text: str) -> str:
    if not is_case_id(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a case ID")
    return text


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="Generic test runner for the OpenTLV Corpus.",
    )
    parser.add_argument("--version", action="version", version=f"{PROGRAM} {version('opentlv-probe')}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    select_parser = commands.add_parser(
        "select",
        help="verify a Corpus snapshot and list the selected checks",
        description=(
            "Load one collection of a Corpus snapshot offline, verify its schemas, registry, "
            "lifecycle log, and definition digests, and list the selected checks. Nothing is executed."
        ),
    )
    select_parser.add_argument(
        "--corpus", required=True, metavar="DIR", help="directory of the pinned Corpus snapshot"
    )
    select_parser.add_argument(
        "--collection",
        choices=[collection.value for collection in Collection],
        default=Collection.CONFORMANCE.value,
        help="collection to load (default: conformance). Examples are never conformance evidence",
    )
    select_parser.add_argument(
        "--case",
        dest="cases",
        action="append",
        default=[],
        type=_case_id,
        metavar="ID",
        help="consider only this case; repeat to name several. Lifecycle rules still apply",
    )
    select_parser.add_argument(
        "--include-deprecated",
        action="store_true",
        help="also select deprecated cases. Invalid cases are never selected",
    )
    return parser


def _select(arguments: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    try:
        snapshot = load_snapshot(arguments.corpus, Collection(arguments.collection))
    except SnapshotNotFound as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE

    for defect in snapshot.defects:
        print(f"defect: {defect.path}: {defect.code}: {defect.message}", file=err)
    if not snapshot.usable:
        print(
            f"{PROGRAM}: the {snapshot.collection} collection cannot be used: "
            f"found {_count(len(snapshot.defects), 'Corpus defect')}",
            file=err,
        )
        return EXIT_FAILURE

    selection = select(snapshot, SelectionPolicy.of(arguments.cases, arguments.include_deprecated))
    if selection.unknown:
        names = ", ".join(selection.unknown)
        print(f"{PROGRAM}: error: the {snapshot.collection} collection has no case {names}", file=err)
        return EXIT_USAGE

    for excluded in selection.excluded:
        print(f"excluded: {excluded.case_id}: {excluded.reason}: {excluded.detail}", file=err)
    for check in selection.checks:
        print(f"{check.check_id}\t{check.digest}\t{check.state}", file=out)

    cases = len({check.case_id for check in selection.checks})
    print(
        f"summary: selected {_count(len(selection.checks), 'check')} of {_count(cases, 'case')} "
        f"from the {snapshot.collection} collection, excluded {_count(len(selection.excluded), 'case')}, "
        f"found {_count(len(snapshot.defects), 'Corpus defect')}",
        file=err,
    )
    if snapshot.collection is Collection.EXAMPLE:
        print("note: example cases are never conformance evidence", file=err)
    if snapshot.defects or not selection.checks:
        return EXIT_FAILURE
    return EXIT_SUCCESS


def main(argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None) -> int:
    """Run the command line and return its exit code."""
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    parser = _parser()
    try:
        arguments = parser.parse_args(argv)
    except SystemExit as exit_:
        return exit_.code if isinstance(exit_.code, int) else EXIT_USAGE
    return _select(arguments, out, err)


def run() -> None:
    """Entry point of the installed `opentlv-probe` command."""
    raise SystemExit(main())

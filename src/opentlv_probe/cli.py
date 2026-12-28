# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The `opentlv-probe` command-line interface.

`opentlv-probe run` loads one collection of a Corpus snapshot offline,
selects its checks, runs them in one session of an adapter, evaluates
every observation, and writes the JSON report. With `--known-defects`, it
also reads a known-defect document, refuses an invalid one before it
starts the adapter, matches its declarations, and writes report version 2;
without it, it writes report version 1. With `--report-version 3`, it
writes report version 3 in both cases, which records the results of each
edition and request. Standard error always lists each selected combination
of edition, rule set, and request without a judged check. The exit code is
the CI result of the report, which this list never changes:

- 0: successful, judged execution.
- 1: failed execution or insufficient evidence, including zero judged
  checks, a stale required declaration, and missing evidence for a
  required declaration. An execution failure takes precedence over a
  mismatch.
- 2: command-line misuse, including a case ID that the collection does not
  contain, a snapshot path that is not a directory, a report path whose
  directory does not exist, and a known-defect document that cannot be
  read or is invalid. No report is written.
- 3: unresolved conformance mismatch.

`opentlv-probe select` loads and verifies the same way and lists the checks
that the selection yields. It executes nothing. Its output is informational
and not a report format:

- Standard output has one line per selected check: the check ID, the
  verified definition digest, and the lifecycle state, separated by tabs.
- Standard error lists Corpus defects, excluded cases, and a summary.

Its exit code is 0 when the snapshot has no Corpus defects and the
selection is not empty, 1 when it has a Corpus defect or the selection is
empty, and 2 for command-line misuse.

`opentlv-probe validate` and `opentlv-probe inspect` read a saved report
offline, without a snapshot or an adapter, and never change it. `validate`
writes one line for a valid report, and `inspect` a view of the run or,
with `--check`, of one check, as text or, with `--format markdown`, as
Markdown. Their exit code describes the command and never the recorded run,
whose CI result the output shows:

- 0: the report is valid, whatever its CI result.
- 1: the report is invalid or unsupported, with the diagnostics on standard
  error and nothing on standard output, or the output cannot be written.
- 2: command-line misuse, including a file that cannot be read and a check
  that the report does not contain.

`opentlv-probe preflight` verifies the inputs for a replay of a saved
report: the supplied snapshot, the known-defect document, and the checks in
scope. It never starts a process and never uses a recorded command or path.
It writes each item of evidence with its state to standard output:

- 0: every required input is verified, every check may run again, and the
  report records the identities that a replay compares.
- 1: anything else, including an invalid or unsupported report and output
  that cannot be written.
- 2: command-line misuse, including a snapshot path that is not a
  directory, a file that cannot be read, and a check that the report does
  not contain.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from typing import Any, TextIO, cast

from .execution import SessionResult, execute
from .known_defects import InvalidKnownDefects, KnownDefects, load_known_defects
from .model import Collection
from .provenance import preflight
from .reader import SavedReport, json_text, read_report
from .reporting import build_report, report_error
from .selection import Selection, SelectionPolicy, select
from .session import AdapterCommand, ExecutionControls
from .snapshot import Snapshot, SnapshotNotFound, is_case_id, load_snapshot
from .views import check_view, has_check, preflight_view, run_view

EXIT_SUCCESS = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2
EXIT_MISMATCH = 3

PROGRAM = "opentlv-probe"

_KEY = re.compile(r"(?=.{1,32}\Z)[a-z][a-z0-9]*(-[a-z0-9]+)*", re.ASCII)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _case_id(text: str) -> str:
    if not is_case_id(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a case ID")
    return text


def _check_id(text: str) -> str:
    case_id, _, key = text.partition("/")
    if not is_case_id(case_id) or _KEY.fullmatch(key) is None:
        raise argparse.ArgumentTypeError(f"{text!r} is not a check ID")
    return text


def _seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive number of seconds")
    return value


def _add_selection(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--corpus", required=True, metavar="DIR", help="directory of the pinned Corpus snapshot")
    parser.add_argument(
        "--collection",
        choices=[collection.value for collection in Collection],
        default=Collection.CONFORMANCE.value,
        help="collection to load (default: conformance). Examples are never conformance evidence",
    )
    parser.add_argument(
        "--case",
        dest="cases",
        action="append",
        default=[],
        type=_case_id,
        metavar="ID",
        help="consider only this case; repeat to name several. Lifecycle rules still apply",
    )
    parser.add_argument(
        "--include-deprecated",
        action="store_true",
        help="also select deprecated cases. Invalid cases are never selected",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="Generic test runner for the OpenTLV Corpus.",
    )
    parser.add_argument("--version", action="version", version=f"{PROGRAM} {version('opentlv-probe')}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    defaults = ExecutionControls()
    run_parser = commands.add_parser(
        "run",
        help="run the selected checks with an adapter and write the report",
        description=(
            "Load and verify one collection of a Corpus snapshot offline, run the selected checks in one "
            "session of the adapter, evaluate the observations, apply the known-defect declarations, if "
            "given, and write the JSON report. The exit code is the CI result: 0 success, 1 failed "
            "execution, insufficient evidence, or outdated required declarations, 2 misuse, "
            "3 unresolved conformance mismatch."
        ),
    )
    _add_selection(run_parser)
    run_parser.add_argument(
        "--report", required=True, metavar="FILE", help="file to write the JSON report to; - for standard output"
    )
    run_parser.add_argument(
        "--known-defects",
        metavar="FILE",
        help=(
            "known-defect declarations to apply; an invalid document is misuse. "
            "The report then has version 2 and records each declaration and its outcome"
        ),
    )
    run_parser.add_argument(
        "--report-version",
        type=int,
        choices=(3,),
        help=(
            "write report version 3, with or without --known-defects. It also records the results of each "
            "edition and request (default: version 2 with --known-defects, otherwise version 1)"
        ),
    )
    for name, default, what in (
        ("handshake", defaults.handshake_timeout, "the handshake"),
        ("response", defaults.response_timeout, "each response"),
        ("exit", defaults.exit_timeout, "the exit after the end of input"),
    ):
        run_parser.add_argument(
            f"--{name}-timeout",
            type=_seconds,
            default=default,
            metavar="SECONDS",
            help=f"timeout for {what} (default: {default:g})",
        )
    run_parser.add_argument(
        "adapter",
        nargs="+",
        metavar="ADAPTER",
        help="the adapter program and its arguments, after --; started directly, without a shell",
    )

    select_parser = commands.add_parser(
        "select",
        help="verify a Corpus snapshot and list the selected checks",
        description=(
            "Load one collection of a Corpus snapshot offline, verify its schemas, registry, "
            "lifecycle log, and definition digests, and list the selected checks. Nothing is executed."
        ),
    )
    _add_selection(select_parser)

    for name, summary, description in (
        (
            "validate",
            "check that a saved report is valid and consistent",
            "Read a saved report of version 1, 2, or 3 offline and check its schema and its consistency.",
        ),
        (
            "inspect",
            "show a saved report, or one of its checks",
            "Read and validate a saved report of version 1, 2, or 3 offline, and show the run or one check.",
        ),
    ):
        reader_parser = commands.add_parser(
            name,
            help=summary,
            description=(
                f"{description} The exit code never repeats the recorded CI result: 0 valid report, "
                "1 invalid or unsupported report, 2 misuse."
            ),
        )
        reader_parser.add_argument("report", metavar="REPORT", help="the report file; it is only read")
        if name == "inspect":
            reader_parser.add_argument(
                "--check", type=_check_id, metavar="ID", help="show only this check, with its complete evidence"
            )
            reader_parser.add_argument(
                "--format",
                choices=("text", "markdown"),
                default="text",
                help="format of the output (default: text)",
            )

    preflight_parser = commands.add_parser(
        "preflight",
        help="verify the inputs for a replay of a saved report",
        description=(
            "Compare a saved report of version 1, 2, or 3 with a Corpus snapshot and a known-defect document, "
            "without starting an adapter. Recorded commands and paths are never used. Exit code: 0 every "
            "required input is verified, 1 anything else, 2 misuse."
        ),
    )
    preflight_parser.add_argument("report", metavar="SOURCE", help="the saved report; it is only read")
    preflight_parser.add_argument("--corpus", required=True, metavar="DIR", help="directory of the Corpus snapshot")
    preflight_parser.add_argument(
        "--known-defects", metavar="FILE", help="the known-defect document of the source run, if it had one"
    )
    preflight_parser.add_argument(
        "--check", type=_check_id, metavar="ID", help="verify only what a replay of this check needs"
    )
    return parser


def _load(arguments: argparse.Namespace, err: TextIO) -> tuple[int, Snapshot | None, Selection | None]:
    """Load and select. Return an exit code for misuse, the snapshot, and its selection if usable."""
    try:
        snapshot = load_snapshot(arguments.corpus, Collection(arguments.collection))
    except SnapshotNotFound as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE, None, None

    for defect in snapshot.defects:
        print(f"defect: {defect.path}: {defect.code}: {defect.message}", file=err)
    if not snapshot.usable:
        print(
            f"{PROGRAM}: the {snapshot.collection} collection cannot be used: "
            f"found {_count(len(snapshot.defects), 'Corpus defect')}",
            file=err,
        )
        return EXIT_SUCCESS, snapshot, None

    selection = select(snapshot, SelectionPolicy.of(arguments.cases, arguments.include_deprecated))
    if selection.unknown:
        names = ", ".join(selection.unknown)
        print(f"{PROGRAM}: error: the {snapshot.collection} collection has no case {names}", file=err)
        return EXIT_USAGE, snapshot, None

    for excluded in selection.excluded:
        print(f"excluded: {excluded.case_id}: {excluded.reason}: {excluded.detail}", file=err)
    return EXIT_SUCCESS, snapshot, selection


def _select(arguments: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    code, snapshot, selection = _load(arguments, err)
    if code != EXIT_SUCCESS or snapshot is None:
        return code
    if selection is None:
        return EXIT_FAILURE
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


_COUNTS = (
    ("selected", "selected"),
    ("attempted", "attempted"),
    ("judged", "judged"),
    ("pass", "passed"),
    ("fail", "failed"),
    ("unsupported", "unsupported"),
    ("not_applicable", "not applicable"),
    ("error", "errors"),
)


def _report_path(text: str) -> Path | None:
    """Return the report file, or `None` for standard output. Raise `ValueError` for misuse."""
    if text == "-":
        return None
    path = Path(text)
    if path.is_dir():
        raise ValueError(f"the report path {text} is a directory")
    if not path.absolute().parent.is_dir():
        raise ValueError(f"the directory of the report path {text} does not exist")
    return path


def _known_defects_data(text: str) -> bytes:
    """Read the bytes of the known-defect document. Raise `ValueError` for misuse."""
    path = Path(text)
    if path.is_dir():
        raise ValueError(f"the known-defect document {text} is a directory")
    try:
        return path.read_bytes()
    except OSError as error:
        raise ValueError(f"cannot read the known-defect document {text}: {error.strerror or error}") from None


def _invalid_known_defects(text: str, error: InvalidKnownDefects) -> str:
    return f"the known-defect document {text} is invalid: {error.code}: {error.message}"


def _known_defects(text: str) -> KnownDefects:
    """Read and validate the known-defect document. Raise `ValueError` for misuse."""
    data = _known_defects_data(text)
    try:
        return load_known_defects(data)
    except InvalidKnownDefects as error:
        raise ValueError(_invalid_known_defects(text, error)) from None


_OUTCOMES = (
    ("matched", "matched"),
    ("stale", "stale"),
    ("missing-evidence", "missing evidence"),
    ("out-of-scope", "out of scope"),
)


def _print_declarations(document: dict[str, Any], implementation: dict[str, Any], err: TextIO) -> None:
    declarations = cast(list[dict[str, Any]], document["known_defects"]["declarations"])
    outcomes = cast(list[dict[str, Any]], implementation["declarations"])
    for item in outcomes:
        if item["outcome"] in ("out-of-scope", "matched"):
            continue
        declaration = declarations[item["index"]]
        cause = f" ({item['cause']})" if item["cause"] is not None else ""
        required = "required" if declaration["required"] else "not required"
        print(
            f"declaration: {item['index']}: {declaration['finding']}: {declaration['check_id']}: "
            f"{item['outcome']}{cause}, {required}",
            file=err,
        )
    found = [item["outcome"] for item in outcomes]
    summary = ", ".join(f"{found.count(name)} {label}" for name, label in _OUTCOMES)
    print(f"declarations: {summary}", file=err)


def _print_not_judged(groups: list[dict[str, Any]], err: TextIO) -> None:
    """List each combination of edition, rule set, and request without a judged check."""
    for group in groups:
        counts = group["counts"]
        if counts["judged"]:
            continue
        found = ", ".join(f"{counts[name]} {label}" for name, label in _COUNTS[5:] if counts[name])
        names = " ".join((*group["standard"].values(), *group["request"].values()))
        print(f"not judged: {names}: {counts['selected']} selected, {found}", file=err)


def _run(arguments: argparse.Namespace, argv: Sequence[str], out: TextIO, err: TextIO) -> int:
    try:
        report_path = _report_path(arguments.report)
        known_defects = None if arguments.known_defects is None else _known_defects(arguments.known_defects)
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE

    code, snapshot, selection = _load(arguments, err)
    if code != EXIT_SUCCESS or snapshot is None:
        return code

    policy = SelectionPolicy.of(arguments.cases, arguments.include_deprecated)
    sessions: list[SessionResult] = []
    if selection is not None:
        program, *program_arguments = arguments.adapter
        command = AdapterCommand(program, tuple(program_arguments))
        controls = ExecutionControls(
            handshake_timeout=arguments.handshake_timeout,
            response_timeout=arguments.response_timeout,
            exit_timeout=arguments.exit_timeout,
        )
        session = execute(command, snapshot, selection.checks, controls)
        sessions.append(session)
        if session.detail:
            print(f"session: {session.status}: {session.detail}", file=err)
        else:
            print(f"session: {session.status}", file=err)

    report = build_report(
        snapshot,
        policy,
        selection,
        sessions,
        corpus_path=arguments.corpus,
        command=[PROGRAM, *argv],
        known_defects=known_defects,
        known_defects_path=arguments.known_defects,
        report_version=arguments.report_version,
    )
    # Validate exactly the text that would be written, so that an invalid
    # report is never published.
    try:
        text = report.to_json()
        invalid = report_error(json.loads(text))
    except (TypeError, ValueError) as error:
        invalid = f"the report cannot be serialized: {error}"
    if invalid is not None:
        print(
            f"{PROGRAM}: error: the report is invalid against its schema, so it was not written: {invalid}",
            file=err,
        )
        return EXIT_FAILURE
    try:
        if report_path is None:
            out.write(text)
            out.flush()
        else:
            report_path.write_bytes(text.encode("utf-8"))
    except OSError as error:
        print(f"{PROGRAM}: error: cannot write the report: {error}", file=err)
        return EXIT_FAILURE

    implementations = cast(list[dict[str, Any]], report.document["implementations"])
    for implementation, groups in zip(implementations, report.groups, strict=True):
        counts = cast(dict[str, int], implementation["counts"])
        summary = ", ".join(f"{counts[name]} {label}" for name, label in _COUNTS)
        if known_defects is not None:
            summary += f", {counts['known']} known, {counts['unresolved']} unresolved"
        print(f"summary: {summary}", file=err)
        _print_not_judged(groups, err)
        if known_defects is not None:
            _print_declarations(cast(dict[str, Any], report.document), implementation, err)
    if snapshot.collection is Collection.EXAMPLE:
        print("note: example cases are never conformance evidence", file=err)
    reasons = ", ".join(reason.value for reason in report.reasons) or "none"
    print(f"result: {report.result} (exit code {report.exit_code}); reasons: {reasons}", file=err)
    return report.exit_code


def _write_text(text: str, out: TextIO | None) -> None:
    """Write text as UTF-8 with LF line endings, whatever the platform. Raise `OSError` on failure."""
    if out is None:
        raise OSError("standard output is closed")
    buffer = getattr(out, "buffer", None)
    if buffer is None:
        out.write(text)
        out.flush()
        return
    try:
        out.flush()
        buffer.write(text.encode("utf-8"))
        buffer.flush()
    except OSError:
        if out is sys.stdout:
            # The interpreter flushes standard output again when it exits,
            # which would fail again and replace the exit code.
            with open(os.devnull, "wb") as null:
                os.dup2(null.fileno(), out.fileno())
        raise


def _read_source(name: str, err: TextIO) -> tuple[int, SavedReport | None]:
    """Read and validate a saved report. Return an exit code, and the report if it is valid."""
    try:
        data = Path(name).read_bytes()
    except OSError as error:
        print(f"{PROGRAM}: error: cannot read the report {name}: {error.strerror or error}", file=err)
        return EXIT_USAGE, None
    report = read_report(data)
    if report.document is None:
        for diagnostic in report.diagnostics:
            print(f"{name}: {diagnostic}", file=err)
        return EXIT_FAILURE, None
    return EXIT_SUCCESS, report


def _unknown_check(check_id: str, err: TextIO) -> int:
    print(f"{PROGRAM}: error: the report has no check {json_text(check_id)}", file=err)
    return EXIT_USAGE


def _read_saved(arguments: argparse.Namespace, out: TextIO | None, err: TextIO) -> int:
    """Run `validate` or `inspect`."""
    code, report = _read_source(arguments.report, err)
    if report is None or report.document is None:
        return code

    if arguments.command == "validate":
        version, ci = report.document["schema"].rsplit(":", 1)[1], report.document["ci"]
        text = f"valid: report version {version}, recorded CI result {ci['result']} (exit code {ci['exit_code']})\n"
    elif arguments.check is not None and not has_check(report, arguments.check):
        return _unknown_check(arguments.check, err)
    try:
        if arguments.command == "inspect":
            markdown = arguments.format == "markdown"
            if arguments.check is None:
                text = run_view(report, markdown)
            else:
                text = check_view(report, arguments.check, markdown)
        _write_text(text, out)
    except RecursionError:
        print(f"{PROGRAM}: error: cannot show the report: a value is nested too deeply", file=err)
        return EXIT_FAILURE
    except OSError as error:
        print(f"{PROGRAM}: error: cannot write the output: {error}", file=err)
        return EXIT_FAILURE
    return EXIT_SUCCESS


def _preflight(arguments: argparse.Namespace, out: TextIO | None, err: TextIO) -> int:
    try:
        known_defects = None if arguments.known_defects is None else _known_defects_data(arguments.known_defects)
        if not Path(arguments.corpus).is_dir():
            raise ValueError(f"{arguments.corpus} is not a directory")
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE
    code, source = _read_source(arguments.report, err)
    if source is None:
        return code
    if arguments.check is not None and not has_check(source, arguments.check):
        return _unknown_check(arguments.check, err)
    try:
        result = preflight(source, arguments.corpus, known_defects, arguments.check)
        _write_text(preflight_view(result), out)
    except InvalidKnownDefects as error:
        print(f"{PROGRAM}: error: {_invalid_known_defects(arguments.known_defects, error)}", file=err)
        return EXIT_USAGE
    except SnapshotNotFound as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE
    except RecursionError:
        print(f"{PROGRAM}: error: cannot verify the report: a value is nested too deeply", file=err)
        return EXIT_FAILURE
    except OSError as error:
        print(f"{PROGRAM}: error: cannot write the output: {error}", file=err)
        return EXIT_FAILURE
    return EXIT_FAILURE if result.reasons else EXIT_SUCCESS


def main(argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None) -> int:
    """Run the command line and return its exit code."""
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    arguments_list = list(sys.argv[1:] if argv is None else argv)
    parser = _parser()
    try:
        arguments = parser.parse_args(arguments_list)
    except SystemExit as exit_:
        return exit_.code if isinstance(exit_.code, int) else EXIT_USAGE
    if arguments.command == "run":
        return _run(arguments, arguments_list, out, err)
    if arguments.command in ("validate", "inspect"):
        return _read_saved(arguments, out, err)
    if arguments.command == "preflight":
        return _preflight(arguments, out, err)
    return _select(arguments, out, err)


def run() -> None:
    """Entry point of the installed `opentlv-probe` command."""
    raise SystemExit(main())

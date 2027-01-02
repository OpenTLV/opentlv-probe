# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The `opentlv-probe` command-line interface.

`opentlv-probe run` loads one collection of a Corpus snapshot offline,
selects its checks, runs them in one session of an adapter, evaluates
every observation, and writes the JSON report. With `--known-defects`, it
also reads a known-defect document, refuses an invalid one before it
starts the adapter, matches its declarations, and writes report version 2;
without it, it writes report version 1. With `--report-version 5`, it
writes report version 3 in both cases, which records the results of each
edition and request. Standard error always lists each selected combination
of edition, rule set, and request without a judged check. The exit code is
the CI result of the report, which this list never changes:

- 0: successful, judged execution.
- 1: failed execution or insufficient evidence, including zero judged
  checks, a stale required declaration, and missing evidence for a
  required declaration. An execution failure takes precedence over a
  mismatch.
- 2: command-line misuse, including a case ID or a metadata filter that the
  collection does not have, a snapshot path that is not a directory, a report path whose
  directory does not exist, and a known-defect document that cannot be
  read or is invalid. No report is written.
- 3: unresolved conformance mismatch.

With `--isolation check`, `run` uses a session for each check, and with
`--restart-budget`, it continues with the checks that were not sent after a
session failed. `--cpu-time-limit` and `--memory-limit` limit each session.
Any of these options selects report version 6, which `--report-version 6`
also does alone. A required limit that the platform cannot enforce starts
no adapter and is a failed execution, exit code 1. A session that failed
gives exit code 1 also when every later check passes.

`opentlv-probe select` loads and verifies the same way and lists the checks
that the selection yields. It executes nothing. Its output is informational
and not a report format:

- Standard output has one line per selected check: the check ID, the
  verified definition digest, and the lifecycle state, separated by tabs.
- Standard error lists Corpus defects, excluded cases, and a summary.

Its exit code is 0 when the snapshot has no Corpus defects and the
selection is not empty, 1 when it has a Corpus defect or the selection is
empty, and 2 for command-line misuse.

`opentlv-probe plan` selects the same way and records the checks in an
execution plan, and `opentlv-probe verify-plan` selects again and compares
the result with a saved plan. Both execute nothing. Standard output has one
line per check: the number of its group, and then the members that `select`
writes. With `--json`, `plan` writes the plan instead. Their exit codes:

- 0: the plan was made, or the saved plan is verified.
- 1: the snapshot has a Corpus defect, the selection is empty, the saved
  plan is invalid or does not match the snapshot, or an output cannot be
  written.
- 2: command-line misuse, as for `select`, including groups that do not have
  every selected check exactly once, and a plan that cannot be read.

`opentlv-probe run-plan` verifies a saved plan in the same way and runs its
groups with the adapter command after `--`, each in sessions of its own and at
most `--workers` at the same time. It evaluates all groups together and writes
one report of version 7, which contains the plan. Ctrl+C ends the adapters, and
the report then accounts for the checks that did not run. Its exit codes:

- 0, 1, and 3: as for `run`. A plan that is invalid or not verified gives 1
  too, starts no adapter, and writes no report.
- 2: command-line misuse, as for `run`, including a plan that cannot be read
  and a report that would replace the plan.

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

`opentlv-probe replay` verifies the same inputs, runs the checks of the
saved report again, or only the one that `--check` names, with the adapter
command after `--`, and compares the results. It writes an ordinary report
of the new run and a separate replay record, and never changes the saved
report. Its exit code describes the reproduction and not conformance, which
only the CI result of the new report states:

- 0: every check in scope gave the recorded evidence again, also when that
  evidence is a mismatch.
- 1: the replay does not show whether the recorded result still holds, for
  example because an input or identity changed or the execution failed, or
  the saved report is invalid, or an output cannot be written.
- 2: command-line misuse, including the misuse of `preflight`, a missing
  adapter command, and an output that is an input or the other output.
  Nothing is written.
- 3: with verified inputs and identities, the outcome differs.

`opentlv-probe compare` compares saved reports offline: two or more peers
without a direction, or a named baseline with a candidate. It writes the
comparison artifact as JSON, its Markdown view, or both, and a summary to
standard error. Its exit code describes the command and never what the
comparison found:

- 0: the comparison was written, whatever its result.
- 1: a report is invalid or unsupported, the reports cannot be compared, or
  an output cannot be written.
- 2: command-line misuse, including a single peer, a baseline without a
  candidate, no output, a file that cannot be read, and an output that is
  an input or the other output. Nothing is written.

`opentlv-probe energy` shows the counts of saved Callgrind profiles and,
with `--calibration`, their estimated energy, and compares every other
profile with the first. It is optional, runs no profiler, reads no sensor,
and has no part in a conformance report or its CI result. It writes the
energy comparison as JSON, its Markdown view, or both, and a summary to
standard error. Its exit code describes the command and never what the
comparison found:

- 0: the energy comparison was written, also without any estimate.
- 1: a profile or the calibration is invalid or unsupported, or an output
  cannot be written.
- 2: command-line misuse, including no output, a file that cannot be read,
  and an output that is an input or the other output. Nothing is written.

`opentlv-probe performance` compares saved time and memory measurements of
a candidate with those of a baseline. Each side has at most one measurement
of each kind, of one implementation and one workload. The command is
optional, measures nothing, and has no part in a conformance report or its
CI result. It writes the performance comparison as JSON, its Markdown view,
or both, and a summary to standard error. Its exit code describes the
command and never what the comparison found:

- 0: the performance comparison was written, also for a regression.
- 1: a measurement is invalid or unsupported, the measurements of a side do
  not belong together, or an output cannot be written.
- 2: command-line misuse, as for `energy`, including a missing baseline or
  candidate. Nothing is written.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import signal
import sys
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from typing import Any, TextIO, cast

from .callgrind import read_profile
from .compare import ComparisonInput, NotComparable, compare_baseline, compare_peers, comparison_text
from .energy import read_calibration
from .energy_compare import EnergyInput, compare_energy, energy_comparison_text
from .execution import SessionResult, execute
from .isolation import ExecutionResult, Isolation, IsolationMode, SessionEvidence, StopReason, execute_sessions
from .known_defects import InvalidKnownDefects, KnownDefects, load_known_defects
from .model import Collection
from .parallel import PlanRefused, execute_plan
from .performance import read_measurement
from .performance_compare import (
    ContradictorySide,
    PerformanceInput,
    compare_performance,
    performance_comparison_text,
)
from .plan import PlanVerification, build_plan, plan_text, read_plan, verify_plan
from .plan_execution import PlanExecution
from .provenance import REPLAYABLE_SCHEMAS, ItemState, preflight
from .reader import Diagnostic, SavedReport, json_text, read_report
from .replay import Comparison, Replay, record, record_error, replay
from .reporting import Report, build_plan_report, build_report, report_error
from .resources import LimitState, ResourceControls, ResourceLimits
from .selection import Selection, SelectionPolicy, select
from .session import AdapterCommand, Cleanup, ExecutionControls, SessionStatus
from .snapshot import Snapshot, SnapshotNotFound, is_case_id, load_snapshot
from .views import check_view, comparison_view, energy_view, has_check, performance_view, preflight_view, run_view
from .workload import SavedDocument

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


def _workers(value: int) -> None:
    if value < 1:
        raise ValueError("there must be at least one worker")


def _whole(settings: Callable[[int], object]) -> Callable[[str], int]:
    """Return the type of an option with a whole number, whose range `settings` checks with a `ValueError`."""

    def convert(text: str) -> int:
        try:
            if not (text.isascii() and text.isdigit()):
                raise ValueError("it is not a whole number")
            value = int(text)
            settings(value)
        except ValueError as error:
            raise argparse.ArgumentTypeError(f"{text!r} is not valid: {error}") from None
        return value

    return convert


def _add_corpus(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--corpus", required=True, metavar="DIR", help="directory of the pinned Corpus snapshot")


def _add_selection(parser: argparse.ArgumentParser) -> None:
    _add_corpus(parser)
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
        "--request", dest="requests", action="append", nargs=5, default=[],
        metavar=("FORMAT_URN", "RULES", "OPERATION", "STRICTNESS", "VIEW"),
        help="select an exact request descriptor; repeat for additional descriptors",
    )
    for option, destination, metavar, what in (
        ("--format", "formats", "FORMAT_URN", "cases of this format"),
        ("--rules", "rules", "RULES", "cases with this rule set"),
        ("--tag", "tags", "TAG", "cases with this tag"),
        (
            "--required-capability",
            "required_capabilities",
            "CAPABILITY",
            "checks that require this capability, whether or not the adapter declares it",
        ),
    ):
        parser.add_argument(
            option,
            dest=destination,
            action="append",
            default=[],
            metavar=metavar,
            help=f"select only {what}; repeat for alternatives. Different filters must all match",
        )
    parser.add_argument(
        "--include-deprecated",
        action="store_true",
        help="also select deprecated cases. Invalid cases are never selected",
    )


def _add_timeouts(parser: argparse.ArgumentParser) -> None:
    defaults = ExecutionControls()
    for name, default, what in (
        ("handshake", defaults.handshake_timeout, "the handshake"),
        ("response", defaults.response_timeout, "each response"),
        ("exit", defaults.exit_timeout, "the exit after the end of input"),
    ):
        parser.add_argument(
            f"--{name}-timeout",
            type=_seconds,
            default=default,
            metavar="SECONDS",
            help=f"timeout for {what} (default: {default:g})",
        )


def _add_isolation(parser: argparse.ArgumentParser, scope: str, note: str = "") -> None:
    """Add the options for sessions and limits. `scope` is what the restart budget applies to."""
    # Without a default, so that each option selects report version 6 of `run` also with its default value.
    parser.add_argument(
        "--isolation",
        choices=[mode.value for mode in IsolationMode],
        help=(
            f"check: run each check in a session of its own; none: run all checks of {scope} in one session "
            f"(default: none). The checks must not depend on each other{note}"
        ),
    )
    parser.add_argument(
        "--restart-budget",
        type=_whole(lambda value: Isolation(restart_budget=value)),
        metavar="N",
        help=(
            "after a failed session, continue with the checks that were not sent in a new session, at most N times "
            f"in {scope} (default: 0). A check that was sent is never repeated, and the exit code stays 1"
        ),
    )
    parser.add_argument(
        "--cpu-time-limit",
        type=_whole(lambda value: ResourceLimits(cpu_time=value)),
        metavar="SECONDS",
        help="limit of the CPU time of each session, in whole seconds (default: no limit)",
    )
    parser.add_argument(
        "--memory-limit",
        type=_whole(lambda value: ResourceLimits(memory=value)),
        metavar="MIB",
        help="limit of the memory of each session, in whole MiB (default: no limit)",
    )
    parser.add_argument(
        "--best-effort-limits",
        action="store_true",
        help=(
            "run without a limit that this platform cannot enforce, and say so. "
            "By default, such a limit starts no adapter and the exit code is 1"
        ),
    )


def _add_replay_inputs(parser: argparse.ArgumentParser, check: str) -> None:
    parser.add_argument("report", metavar="SOURCE", help="the saved report; it is only read")
    parser.add_argument("--corpus", required=True, metavar="DIR", help="directory of the Corpus snapshot")
    parser.add_argument(
        "--known-defects", metavar="FILE", help="the known-defect document of the source run, if it had one"
    )
    parser.add_argument("--check", type=_check_id, metavar="ID", help=check)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="Generic test runner for the OpenTLV Corpus.",
    )
    parser.add_argument("--version", action="version", version=f"{PROGRAM} {version('opentlv-probe')}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    run_parser = commands.add_parser(
        "run",
        help="run the selected checks with an adapter and write the report",
        description=(
            "Load and verify one collection of a Corpus snapshot offline, run the selected checks in one "
            "session of the adapter, or in more with --isolation or --restart-budget, evaluate the observations, apply the known-defect declarations, if "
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
            "The report records each declaration and its outcome"
        ),
    )
    run_parser.add_argument(
        "--report-version",
        type=int,
        choices=(5, 6),
        help=(
            "write request groups and snapshot provenance (5, default), or also record isolated sessions (6)"
        ),
    )
    _add_timeouts(run_parser)
    _add_isolation(run_parser, "the run", ". This option and the four after it select report version 6")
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

    plan_parser = commands.add_parser(
        "plan",
        help="record the selected checks and their groups in an execution plan",
        description=(
            "Load and select like select, and record the exact checks for a later execution. Without --json, show "
            "the plan. Nothing is executed. Exit code: 0 the plan was made, 1 a Corpus defect, an empty selection, "
            "or output that cannot be written, 2 misuse."
        ),
    )
    _add_selection(plan_parser)
    grouping = plan_parser.add_mutually_exclusive_group()
    grouping.add_argument(
        "--independent",
        choices=("cases", "checks"),
        help=(
            "state that all selected cases, or all selected checks, are independent of each other, and make a group "
            "of each. Probe cannot check this (default: one group)"
        ),
    )
    grouping.add_argument(
        "--group",
        dest="groups",
        action="append",
        nargs="+",
        metavar="ID",
        help=(
            "make a group of these checks, or of the selected checks of these cases, and state that it is "
            "independent of every other group; repeat until every selected check is in one group"
        ),
    )
    plan_parser.add_argument(
        "--json", metavar="FILE", help="file to write the plan to; - for standard output"
    )

    verify_parser = commands.add_parser(
        "verify-plan",
        help="verify a saved execution plan with a Corpus snapshot",
        description=(
            "Read a saved execution plan, select again from the snapshot, and compare the checks, their definitions "
            "and lifecycle, and the exclusions. A verified plan is shown. Nothing is executed. Exit code: 0 "
            "verified, 1 not verified, 2 misuse."
        ),
    )
    verify_parser.add_argument("plan", metavar="PLAN", help="the saved plan; it is only read")
    _add_corpus(verify_parser)

    # `main` separates the adapter command, as for `replay`.
    run_plan_parser = commands.add_parser(
        "run-plan",
        help="verify a saved execution plan, run its groups, and write the report",
        usage=(
            "%(prog)s PLAN --corpus DIR --report FILE [--workers N] [--known-defects FILE] [OPTION ...] "
            "-- ADAPTER [ARGUMENT ...]"
        ),
        description=(
            "Verify a saved execution plan like verify-plan, run each of its groups in sessions of its own with the "
            "adapter that follows --, evaluate all groups together, and write one JSON report of version 7. The exit "
            "code is the CI result: 0 success, 1 failed execution, insufficient evidence, outdated required "
            "declarations, or a plan that is not verified, 2 misuse, 3 unresolved conformance mismatch."
        ),
    )
    run_plan_parser.add_argument("plan", metavar="PLAN", help="the saved plan; it is only read")
    _add_corpus(run_plan_parser)
    run_plan_parser.add_argument(
        "--report", required=True, metavar="FILE", help="file to write the JSON report to; - for standard output"
    )
    run_plan_parser.add_argument(
        "--workers",
        type=_whole(_workers),
        default=1,
        metavar="N",
        help="run at most N groups, and so N adapters, at the same time (default: 1, one after the other)",
    )
    run_plan_parser.add_argument(
        "--known-defects", metavar="FILE", help="known-defect declarations to apply, as for run"
    )
    _add_timeouts(run_plan_parser)
    _add_isolation(run_plan_parser, "each group")

    for name, summary, description in (
        (
            "validate",
            "check that a saved report is valid and consistent",
            "Read a saved report of version 5, 6, or 7 offline and check its schema and its consistency.",
        ),
        (
            "inspect",
            "show a saved report, or one of its checks",
            "Read and validate a saved report of version 5, 6, or 7 offline, and show the run or one check.",
        ),
    ):
        reader_parser = commands.add_parser(
            name,
            aliases=["check"] if name == "validate" else [],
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
            "Compare a saved report of version 5 with a Corpus snapshot and a known-defect document, "
            "without starting an adapter. Recorded commands and paths are never used. Exit code: 0 every "
            "required input is verified, 1 anything else, 2 misuse."
        ),
    )
    _add_replay_inputs(preflight_parser, "verify only what a replay of this check needs")

    # `main` separates the adapter command, so that a recorded or misplaced
    # argument before -- is never started as a program.
    replay_parser = commands.add_parser(
        "replay",
        help="run the checks of a saved report again and compare the results",
        usage=(
            "%(prog)s SOURCE --corpus DIR [--known-defects FILE] [--check ID] --report FILE --record FILE "
            "[--handshake-timeout SECONDS] [--response-timeout SECONDS] [--exit-timeout SECONDS] "
            "-- ADAPTER [ARGUMENT ...]"
        ),
        description=(
            "Verify the inputs like preflight, run the checks of a saved report of version 5 again in "
            "one session of the adapter that follows --, and compare the results. Recorded commands and paths "
            "are never used. The exit code describes the reproduction and not conformance: 0 reproduced, "
            "1 unverified, 2 misuse, 3 changed."
        ),
    )
    _add_replay_inputs(replay_parser, "replay only this check, in a session of its own")
    replay_parser.add_argument(
        "--report", dest="fresh", required=True, metavar="FILE",
        help="file to write the report of the new run to; - for standard output",
    )
    replay_parser.add_argument(
        "--record", required=True, metavar="FILE", help="file to write the replay record to; - for standard output"
    )
    _add_timeouts(replay_parser)

    compare_parser = commands.add_parser(
        "compare",
        help="compare saved reports, as peers or a candidate with a baseline",
        usage=(
            "%(prog)s (--peers REPORT REPORT [REPORT ...] | --baseline REPORT --candidate REPORT) "
            "[--json FILE] [--markdown FILE]"
        ),
        description=(
            "Compare saved reports of version 5 offline, and write the comparison as JSON, as Markdown, "
            "or both. The reports are only read. The exit code never says what the comparison found: 0 the "
            "comparison was written, 1 reports that cannot be compared or output that cannot be written, 2 misuse."
        ),
    )
    compare_parser.add_argument(
        "--peers", nargs="+", action="extend", metavar="REPORT",
        help="two or more reports to compare without a direction; their order has no effect",
    )
    compare_parser.add_argument("--baseline", metavar="REPORT", help="the report to compare the candidate with")
    compare_parser.add_argument(
        "--candidate", metavar="REPORT", help="the report whose changes from the baseline are shown"
    )
    compare_parser.add_argument(
        "--json", metavar="FILE", help="file to write the comparison artifact to; - for standard output"
    )
    compare_parser.add_argument(
        "--markdown", metavar="FILE", help="file to write the Markdown summary to; - for standard output"
    )

    energy_parser = commands.add_parser(
        "energy",
        help="show and compare the counts and estimated energy of saved Callgrind profiles",
        description=(
            "Read saved Callgrind profiles offline, estimate their energy with a calibration where it supports "
            "them, and compare each with the first. An estimate is not a measurement. The exit code never says "
            "what the comparison found: 0 it was written, 1 invalid input or output that cannot be written, 2 misuse."
        ),
    )
    energy_parser.add_argument(
        "profiles", nargs="+", metavar="PROFILE", help="a saved profile; the first is the reference for the others"
    )
    energy_parser.add_argument(
        "--calibration", metavar="FILE", help="the energy calibration of the target; without it, only counts are shown"
    )
    energy_parser.add_argument(
        "--json", metavar="FILE", help="file to write the energy comparison artifact to; - for standard output"
    )
    energy_parser.add_argument(
        "--markdown", metavar="FILE", help="file to write the Markdown summary to; - for standard output"
    )

    performance_parser = commands.add_parser(
        "performance",
        help="compare saved time and memory measurements of a candidate with a baseline",
        description=(
            "Read saved time and memory measurements offline, summarize their samples, and compare a candidate with "
            "a baseline. Overlapping or too few samples are inconclusive. The exit code never says what the "
            "comparison found: 0 it was written, 1 invalid input or output that cannot be written, 2 misuse."
        ),
    )
    performance_parser.add_argument(
        "--baseline", nargs="+", action="extend", metavar="MEASUREMENT",
        help="the measurements to compare the candidate with, at most one of each kind",
    )
    performance_parser.add_argument(
        "--candidate", nargs="+", action="extend", metavar="MEASUREMENT",
        help="the measurements whose changes from the baseline are shown, at most one of each kind",
    )
    performance_parser.add_argument(
        "--json", metavar="FILE", help="file to write the performance comparison artifact to; - for standard output"
    )
    performance_parser.add_argument(
        "--markdown", metavar="FILE", help="file to write the Markdown summary to; - for standard output"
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

    selection = select(snapshot, arguments.policy)
    if selection.unknown:
        names = ", ".join(selection.unknown)
        print(f"{PROGRAM}: error: the {snapshot.collection} collection has no case {names}", file=err)
        return EXIT_USAGE, snapshot, None

    if selection.unknown_filters:
        names = ", ".join(f"{name} {value}" for name, value in selection.unknown_filters)
        print(f"{PROGRAM}: error: the {snapshot.collection} collection has no {names}", file=err)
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


def _print_plan(document: dict[str, Any], verification: PlanVerification, out: TextIO | None, err: TextIO) -> bool:
    """Show a verified plan, with its checks only if `out` is given. Return whether it succeeded."""
    if out is not None:
        lines = (
            f"{index}\t{check.check_id}\t{check.digest}\t{check.state}\n"
            for index, group in enumerate(verification.groups)
            for check in group
        )
        if not _write_output("".join(lines), None, "plan", out, err):
            return False
    print(
        f"plan: {document['digest']}: {_count(len(document['checks']), 'check')} in "
        f"{_count(len(document['groups']), 'group')}, excluded {_count(len(document['excluded']), 'case')}",
        file=err,
    )
    if document["corpus"]["collection"] == Collection.EXAMPLE:
        print("note: example cases are never conformance evidence", file=err)
    return True


def _plan(arguments: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    try:
        path = None if arguments.json is None else _output_path(arguments.json, "plan")
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE
    code, snapshot, selection = _load(arguments, err)
    if code != EXIT_SUCCESS or snapshot is None:
        return code
    if selection is None:
        return EXIT_FAILURE
    if snapshot.defects or not selection.checks:
        why = "the snapshot has Corpus defects" if snapshot.defects else "the selection has no check"
        print(f"{PROGRAM}: error: no plan was made: {why}", file=err)
        return EXIT_FAILURE
    groups = arguments.groups
    if arguments.independent == "cases":
        groups = [[case_id] for case_id in sorted({check.case_id for check in selection.checks})]
    elif arguments.independent == "checks":
        groups = [[check.check_id] for check in selection.checks]
    try:
        text = plan_text(build_plan(snapshot, arguments.policy, groups))
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE
    # The plan is read and verified as written, so that a later verification agrees.
    plan = read_plan(text.encode("utf-8"))
    verification = verify_plan(plan, snapshot)
    if plan.document is None or verification.diagnostics:
        print(f"{PROGRAM}: error: the plan is invalid, so it was not written: {verification.diagnostics[0]}", file=err)
        return EXIT_FAILURE
    if arguments.json is not None and not _write_output(text, path, "plan", out, err):
        return EXIT_FAILURE
    shown = _print_plan(plan.document, verification, out if arguments.json is None else None, err)
    return EXIT_SUCCESS if shown else EXIT_FAILURE


_SHOWN_DIAGNOSTICS = 20


def _print_refused(name: str, found: Sequence[Diagnostic], err: TextIO) -> None:
    for diagnostic in found[:_SHOWN_DIAGNOSTICS]:
        print(f"{name}: {diagnostic}", file=err)
    if len(found) > _SHOWN_DIAGNOSTICS:
        print(f"{name}: {len(found) - _SHOWN_DIAGNOSTICS} more", file=err)
    print("plan: not verified", file=err)


def _plan_inputs(
    arguments: argparse.Namespace, err: TextIO
) -> tuple[int, bytes, SavedDocument | None, Snapshot | None]:
    """Read a saved plan and load its collection. Return an exit code, its bytes, and both if the plan is valid."""
    data = b""

    def read(given: bytes) -> SavedDocument:
        nonlocal data
        data = given
        return read_plan(given)

    code, plan = _read_companion(arguments.plan, "plan", read, err)
    if code == EXIT_USAGE:
        return code, data, None, None
    collection = Collection.CONFORMANCE
    if plan is not None and plan.document is not None:
        collection = Collection(plan.document["corpus"]["collection"])
    try:
        # Misuse takes precedence over an invalid plan.
        snapshot = load_snapshot(arguments.corpus, collection)
    except SnapshotNotFound as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE, data, None, None
    if plan is None:
        return EXIT_FAILURE, data, None, None
    for defect in snapshot.defects:
        print(f"defect: {defect.path}: {defect.code}: {defect.message}", file=err)
    return EXIT_SUCCESS, data, plan, snapshot


def _verify_plan(arguments: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    code, _, plan, snapshot = _plan_inputs(arguments, err)
    if plan is None or plan.document is None or snapshot is None:
        return code
    verification = verify_plan(plan, snapshot)
    if verification.diagnostics:
        _print_refused(arguments.plan, verification.diagnostics, err)
        return EXIT_FAILURE
    return EXIT_SUCCESS if _print_plan(plan.document, verification, out, err) else EXIT_FAILURE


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


def _output_path(text: str, name: str = "report") -> Path | None:
    """Return the file of an output, or `None` for standard output. Raise `ValueError` for misuse."""
    if text == "-":
        return None
    path = Path(text)
    if path.is_dir():
        raise ValueError(f"the {name} path {text} is a directory")
    if not path.absolute().parent.is_dir():
        raise ValueError(f"the directory of the {name} path {text} does not exist")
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


def _adapter(arguments: argparse.Namespace) -> tuple[AdapterCommand, ExecutionControls]:
    program, *program_arguments = arguments.adapter
    controls = ExecutionControls(
        handshake_timeout=arguments.handshake_timeout,
        response_timeout=arguments.response_timeout,
        exit_timeout=arguments.exit_timeout,
    )
    return AdapterCommand(program, tuple(program_arguments)), controls


def _print_session(status: str, detail: str, err: TextIO) -> None:
    print(f"session: {status}: {detail}" if detail else f"session: {status}", file=err)


def _sessions_settings(arguments: argparse.Namespace) -> tuple[Isolation, ResourceLimits] | None:
    """Return the settings of an execution for report version 6, or `None` for the other versions.

    Raises `ValueError` for options that contradict each other.
    """
    isolation, resources = _sessions_options(arguments)
    values = {
        "--isolation": arguments.isolation,
        "--restart-budget": arguments.restart_budget,
        "--cpu-time-limit": arguments.cpu_time_limit,
        "--memory-limit": arguments.memory_limit,
    }
    given = [name for name, value in values.items() if value is not None]
    if given and arguments.report_version == 5:
        raise ValueError(f"{given[0]} needs report version 6, so it cannot be used with --report-version 5")
    if not given and arguments.report_version != 6:
        return None
    return isolation, resources


def _sessions_options(arguments: argparse.Namespace) -> tuple[Isolation, ResourceLimits]:
    """Return the isolation and the limits. Raise `ValueError` for options that contradict each other."""
    limits = (arguments.cpu_time_limit, arguments.memory_limit)
    if arguments.best_effort_limits and limits == (None, None):
        raise ValueError("--best-effort-limits needs --cpu-time-limit or --memory-limit")
    isolation = Isolation(IsolationMode(arguments.isolation or IsolationMode.NONE), arguments.restart_budget or 0)
    return isolation, ResourceLimits(*limits, required=not arguments.best_effort_limits)


def _print_limits(resources: ResourceControls, stopped: bool, err: TextIO) -> None:
    for name, control in (("CPU time", resources.cpu_time), ("memory", resources.memory)):
        if control is not None and control.state is LimitState.UNAVAILABLE:
            effect = "the adapter did not run" if stopped else "the adapter ran without it"
            print(f"limit: the {name} limit is unavailable, so {effect}: {control.detail}", file=err)


def _print_sessions(sessions: Sequence[SessionEvidence], err: TextIO, group: str = "") -> None:
    """Show what went wrong in each session. `group` comes before the number of the session."""
    for index, session in enumerate(sessions):
        name = f"{group}session {index}"
        if session.status is not SessionStatus.COMPLETED:
            print(f"{name}: {session.status}: {session.detail}", file=err)
        if session.limit_events:
            print(f"{name}: limit reached: {', '.join(session.limit_events)}", file=err)
        if session.cleanup is Cleanup.UNCONFIRMED:
            print(f"{name}: the cleanup of its processes is not confirmed", file=err)


def _print_execution(execution: ExecutionResult, err: TextIO) -> None:
    """Show limits without effect, the number of sessions, what went wrong in each, and why there is no other."""
    _print_limits(execution.resources, execution.stop is StopReason.CONTROL_UNAVAILABLE, err)
    isolation = execution.isolation
    print(
        f"sessions: {_count(len(execution.sessions), 'session')}, isolation {isolation.mode}, "
        f"{execution.restarts_used} of {_count(isolation.restart_budget, 'restart')} used",
        file=err,
    )
    _print_sessions(execution.sessions, err)
    print(f"stop: {execution.stop}" + (f": {execution.detail}" if execution.detail else ""), file=err)


def _print_plan_execution(execution: PlanExecution, err: TextIO) -> None:
    """Show the plan, limits without effect, what went wrong in each group, and why no other group started."""
    results = [group.result for group in execution.groups]
    started = [result for result in results if result is not None]
    unavailable = next((result for result in started if result.stop is StopReason.CONTROL_UNAVAILABLE), None)
    _print_limits(
        execution.resources if unavailable is None else unavailable.resources, unavailable is not None, err
    )
    print(
        f"plan: {execution.plan_digest}: started {len(started)} of {_count(len(results), 'group')} in "
        f"{_count(sum(len(result.sessions) for result in started), 'session')}, "
        f"at most {_count(execution.workers, 'worker')}, isolation {execution.isolation.mode}",
        file=err,
    )
    for number, result in enumerate(results):
        if result is None:
            continue
        _print_sessions(result.sessions, err, f"group {number}: ")
        if result.stop is not StopReason.FINISHED:
            print(f"group {number}: stop: {result.stop}: {result.detail}", file=err)
    print(f"stop: {execution.stop}" + (f": {execution.detail}" if execution.detail else ""), file=err)


def _report_text(report: Report, err: TextIO) -> str | None:
    """Return exactly the text to write, or `None` for an invalid report, which is never published."""
    try:
        text = report.to_json()
        text.encode("utf-8")
        invalid = report_error(json.loads(text))
    except (TypeError, ValueError) as error:
        invalid = f"the report cannot be serialized: {error}"
    if invalid is None:
        return text
    print(
        f"{PROGRAM}: error: the report is invalid against its schema, so it was not written: {invalid}",
        file=err,
    )
    return None


def _print_report(report: Report, known_defects: bool, err: TextIO) -> None:
    """Summarize each session of a report, without its CI result."""
    document = cast(dict[str, Any], report.document)
    for implementation, groups in zip(document["implementations"], report.groups, strict=True):
        counts = cast(dict[str, int], implementation["counts"])
        summary = ", ".join(f"{counts[name]} {label}" for name, label in _COUNTS)
        if "not_run" in counts:
            summary += f", {counts['not_run']} not run"
        if known_defects:
            summary += f", {counts['known']} known, {counts['unresolved']} unresolved"
        print(f"summary: {summary}", file=err)
        _print_not_judged(groups, err)
        if known_defects:
            _print_declarations(document, implementation, err)
    if document["corpus"]["collection"] == Collection.EXAMPLE:
        print("note: example cases are never conformance evidence", file=err)


def _result_line(result: str, exit_code: int, reasons: Sequence[str]) -> str:
    return f"result: {result} (exit code {exit_code}); reasons: {', '.join(reasons) or 'none'}"


def _run(arguments: argparse.Namespace, argv: Sequence[str], out: TextIO, err: TextIO) -> int:
    try:
        settings = _sessions_settings(arguments)
        report_path = _output_path(arguments.report)
        known_defects = None if arguments.known_defects is None else _known_defects(arguments.known_defects)
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE

    code, snapshot, selection = _load(arguments, err)
    if code != EXIT_SUCCESS or snapshot is None:
        return code

    policy = arguments.policy
    sessions: list[SessionResult | ExecutionResult] = []
    if selection is not None:
        command, controls = _adapter(arguments)
        if settings is None:
            session = execute(command, snapshot, selection.checks, controls)
            sessions.append(session)
            _print_session(session.status, session.detail, err)
        else:
            execution = execute_sessions(command, snapshot, selection.checks, controls, *settings)
            sessions.append(execution)
            _print_execution(execution, err)

    report = build_report(
        snapshot,
        policy,
        selection,
        sessions,
        corpus_path=arguments.corpus,
        command=[PROGRAM, *argv],
        known_defects=known_defects,
        known_defects_path=arguments.known_defects,
        report_version=arguments.report_version if settings is None else 6,
    )
    return _finish_run(report, report_path, known_defects is not None, out, err)


def _finish_run(report: Report, path: Path | None, known_defects: bool, out: TextIO, err: TextIO) -> int:
    """Write the report of a run and its summary. Return the exit code of the command."""
    text = _report_text(report, err)
    if text is None:
        return EXIT_FAILURE
    try:
        if path is None:
            out.write(text)
            out.flush()
        else:
            path.write_bytes(text.encode("utf-8"))
    except OSError as error:
        print(f"{PROGRAM}: error: cannot write the report: {error}", file=err)
        return EXIT_FAILURE

    _print_report(report, known_defects, err)
    print(_result_line(report.result, report.exit_code, report.reasons), file=err)
    return report.exit_code


@contextmanager
def _cancel_on_interrupt() -> Iterator[threading.Event]:
    """Yield an event that the first Ctrl+C sets. A second one raises `KeyboardInterrupt` as usual."""
    cancel = threading.Event()

    def handle(number: int, frame: Any) -> None:
        if cancel.is_set():
            raise KeyboardInterrupt
        cancel.set()

    if threading.current_thread() is not threading.main_thread():
        yield cancel  # Only the main thread can change what a signal does.
        return
    previous = signal.signal(signal.SIGINT, handle)
    try:
        yield cancel
    finally:
        signal.signal(signal.SIGINT, signal.SIG_DFL if previous is None else previous)


def _run_plan(arguments: argparse.Namespace, argv: Sequence[str], out: TextIO, err: TextIO) -> int:
    try:
        if not arguments.adapter:
            raise ValueError("run-plan needs the adapter command after --")
        isolation, limits = _sessions_options(arguments)
        (report_path,) = _output_paths(
            ((arguments.report, "report"),),
            ((arguments.plan, "plan"), (arguments.known_defects, "known-defect document")),
        )
        known_defects = None if arguments.known_defects is None else _known_defects(arguments.known_defects)
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE
    code, data, _, snapshot = _plan_inputs(arguments, err)
    if snapshot is None:
        return code

    command, controls = _adapter(arguments)
    try:
        with _cancel_on_interrupt() as cancel:
            execution = execute_plan(
                command, snapshot, data, controls, isolation, limits, workers=arguments.workers, cancel=cancel
            )
    except PlanRefused as error:
        _print_refused(arguments.plan, error.diagnostics, err)
        return EXIT_FAILURE
    _print_plan_execution(execution, err)
    report = build_plan_report(
        snapshot,
        execution,
        corpus_path=arguments.corpus,
        plan_path=arguments.plan,
        command=[PROGRAM, *argv],
        known_defects=known_defects,
        known_defects_path=arguments.known_defects,
    )
    return _finish_run(report, report_path, known_defects is not None, out, err)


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

    if arguments.command in ("validate", "check"):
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


def _replay_inputs(arguments: argparse.Namespace, err: TextIO) -> tuple[int, SavedReport | None, bytes | None]:
    """Read the source report and the known-defect document. Return an exit code, and both if usable."""
    try:
        known_defects = None if arguments.known_defects is None else _known_defects_data(arguments.known_defects)
        if not Path(arguments.corpus).is_dir():
            raise ValueError(f"{arguments.corpus} is not a directory")
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE, None, None
    code, source = _read_source(arguments.report, err)
    if source is not None and source.document is not None and source.document["schema"] not in REPLAYABLE_SCHEMAS:
        message = f"cannot replay {arguments.report}: the version of the report is not supported"
        print(f"{PROGRAM}: error: {message}", file=err)
        return EXIT_FAILURE, None, None
    if source is not None and arguments.check is not None and not has_check(source, arguments.check):
        return _unknown_check(arguments.check, err), None, None
    return code, source, known_defects


def _preflight(arguments: argparse.Namespace, out: TextIO | None, err: TextIO) -> int:
    code, source, known_defects = _replay_inputs(arguments, err)
    if source is None:
        return code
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


def _same_file(first: str | Path, second: str | Path) -> bool:
    """Return whether two paths name one file, also through a link and when it does not exist yet."""
    try:
        return os.path.samefile(first, second)
    except OSError:
        return os.path.normcase(os.path.realpath(first)) == os.path.normcase(os.path.realpath(second))


def _output_paths(
    outputs: Sequence[tuple[str, str]], inputs: Sequence[tuple[str | None, str]]
) -> list[Path | None]:
    """Return the file of each output, given as its path and name, or `None` for standard output.

    Raises `ValueError` when an output is unusable, the same as another one, or an input.
    """
    paths = [_output_path(text, name) for text, name in outputs]
    for index, (path, (text, name)) in enumerate(zip(paths, outputs, strict=True)):
        for other, (_, other_name) in zip(paths[:index], outputs[:index], strict=True):
            if path is None and other is None:
                raise ValueError(f"the {other_name} and the {name} cannot both use standard output")
            if path is not None and other is not None and _same_file(other, path):
                raise ValueError(f"the {other_name} and the {name} are the same file {text}")
    for path in paths:
        for given, what in inputs:
            if path is not None and given is not None and _same_file(path, given):
                raise ValueError(f"the output {path} is the {what}")
    return paths


def _print_replay(outcome: Replay, err: TextIO) -> None:
    """List the evidence and the checks that differ. The record has every value."""
    for item in outcome.items:
        if item.state in (ItemState.VERIFIED, ItemState.UNCHECKED):
            continue
        name = item.name if item.check_id is None else f"{item.check_id}: {item.name}"
        kind = item.state.value if item.required else f"{item.state}, informational"
        detail = f": {json_text(item.detail)}" if item.detail else ""
        print(f"evidence: {item.stage}: {name}: {kind}{detail}", file=err)
        if item.name == "controls":
            recorded, used = cast(dict[str, Any], item.recorded), cast(dict[str, Any], item.found)
            for control in recorded:
                if recorded[control] != used[control]:
                    print(f"control: {control}: recorded {recorded[control]}, used {used[control]}", file=err)
    for check in outcome.checks:
        if check.comparison is None or (check.comparison is Comparison.REPRODUCED and not check.diagnostics_differ):
            continue
        changes = f" ({', '.join(check.changes)})" if check.changes else ""
        diagnostics = "; the diagnostics differ" if check.diagnostics_differ else ""
        print(f"check: {check.check_id}: {check.comparison}{changes}{diagnostics}", file=err)


def _write_output(data: str, path: Path | None, name: str, out: TextIO | None, err: TextIO) -> bool:
    """Write one output with the same bytes to a file or standard output. Return whether it succeeded."""
    try:
        if path is None:
            _write_text(data, out)
        else:
            path.write_bytes(data.encode("utf-8"))
    except OSError as error:
        print(f"{PROGRAM}: error: cannot write the {name}: {error}", file=err)
        return False
    return True


def _replay(arguments: argparse.Namespace, argv: Sequence[str], out: TextIO | None, err: TextIO) -> int:
    try:
        if not arguments.adapter:
            raise ValueError("replay needs the adapter command after --; the recorded one is never used")
        fresh_path, record_path = _output_paths(
            ((arguments.fresh, "report"), (arguments.record, "record")),
            ((arguments.report, "source report"), (arguments.known_defects, "known-defect document")),
        )
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE
    code, source, known_defects = _replay_inputs(arguments, err)
    if source is None:
        return code

    command, controls = _adapter(arguments)
    try:
        outcome = replay(
            source,
            arguments.corpus,
            command,
            known_defects,
            arguments.check,
            controls=controls,
            known_defects_path=arguments.known_defects,
            command_line=[PROGRAM, *argv],
        )
        report, fresh = outcome.report, None
        if report is not None:
            fresh = _report_text(report, err)
            if fresh is None or not _write_output(fresh, fresh_path, "report", out, err):
                return EXIT_FAILURE
        try:
            document = record(
                outcome,
                arguments.report,
                None if fresh is None else arguments.fresh,
                None if fresh is None else fresh.encode("utf-8"),
            )
            text = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
            text.encode("utf-8")
            invalid = record_error(json.loads(text))
        except (TypeError, ValueError) as error:
            invalid = f"it cannot be serialized: {error}"
        if invalid is not None:
            print(f"{PROGRAM}: error: the replay record is invalid, so it was not written: {invalid}", file=err)
            return EXIT_FAILURE
    except InvalidKnownDefects as error:
        print(f"{PROGRAM}: error: {_invalid_known_defects(arguments.known_defects, error)}", file=err)
        return EXIT_USAGE
    except SnapshotNotFound as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE
    except RecursionError:
        print(f"{PROGRAM}: error: cannot replay the report: a value is nested too deeply", file=err)
        return EXIT_FAILURE
    if not _write_output(text, record_path, "replay record", out, err):
        return EXIT_FAILURE

    if report is not None:
        session = cast(Any, report.document)["implementations"][0]["session"]
        _print_session(session["status"], session["detail"], err)
        _print_report(report, known_defects is not None, err)
    _print_replay(outcome, err)
    if report is None:
        print("CI result: none, because the replay was refused and no adapter was started", file=err)
    else:
        print(f"CI {_result_line(report.result, report.exit_code, report.reasons)}", file=err)
    result = outcome.result
    print(f"replay {_result_line(result, result.exit_code, outcome.reasons)}", file=err)
    return result.exit_code


def _compared_reports(arguments: argparse.Namespace) -> list[str]:
    """Return the reports of the one mode that the arguments name. Raise `ValueError` for misuse."""
    peers, pair = arguments.peers, (arguments.baseline, arguments.candidate)
    if peers is not None:
        if pair != (None, None):
            raise ValueError("--peers cannot be used with --baseline or --candidate")
        if len(peers) < 2:
            raise ValueError("--peers needs at least two reports")
        return cast(list[str], peers)
    if None in pair:
        raise ValueError("compare needs either --peers, or both --baseline and --candidate")
    return cast(list[str], list(pair))


def _compare(arguments: argparse.Namespace, out: TextIO | None, err: TextIO) -> int:
    try:
        names = _compared_reports(arguments)
        outputs = [
            (path, name)
            for path, name in ((arguments.json, "JSON output"), (arguments.markdown, "Markdown output"))
            if path is not None
        ]
        if not outputs:
            raise ValueError("compare needs --json, --markdown, or both")
        paths = _output_paths(outputs, [(name, "report to compare") for name in names])
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE

    # Every report is read, so that each problem is shown. Misuse takes precedence.
    code, inputs = EXIT_SUCCESS, []
    for name in names:
        read, report = _read_source(name, err)
        code = max(code, read)
        if report is not None:
            inputs.append(ComparisonInput(name, report))
    if code != EXIT_SUCCESS:
        return code

    try:
        document = compare_baseline(*inputs) if arguments.peers is None else compare_peers(inputs)
        text = comparison_text(document)
        # The view shows the artifact as written, so that both outputs agree.
        texts = {"JSON output": text, "Markdown output": comparison_view(json.loads(text))}
    except NotComparable as error:
        print(f"{PROGRAM}: error: cannot compare {names[error.index]}: {error}", file=err)
        return EXIT_FAILURE
    except RecursionError:
        print(f"{PROGRAM}: error: cannot compare the reports: a value is nested too deeply", file=err)
        return EXIT_FAILURE
    except ValueError as error:
        print(f"{PROGRAM}: error: the comparison cannot be written: {error}", file=err)
        return EXIT_FAILURE
    for path, (_, output) in zip(paths, outputs, strict=True):
        if not _write_output(texts[output], path, output, out, err):
            return EXIT_FAILURE

    result, runs = document["result"], document["runs"]
    selected = ", ".join(str(run["coverage"]["selected"]) for run in runs)
    print(
        f"coverage: {_count(document['totals']['shared_judged'], 'shared judged check')}; "
        f"selected in each run: {selected}",
        file=err,
    )
    if runs[0]["corpus"]["collection"] == Collection.EXAMPLE:
        print("note: example cases are never conformance evidence", file=err)
    print(f"comparison: {result['result']}; reasons: {', '.join(result['reasons']) or 'none'}", file=err)
    return EXIT_SUCCESS


def _read_companion(
    name: str, kind: str, read: Callable[[bytes], SavedDocument], err: TextIO
) -> tuple[int, SavedDocument | None]:
    """Read and validate a companion artifact. Return an exit code, and the document if it is valid."""
    try:
        saved = read(Path(name).read_bytes())
    except OSError as error:
        print(f"{PROGRAM}: error: cannot read the {kind} {name}: {error.strerror or error}", file=err)
        return EXIT_USAGE, None
    if saved.diagnostic is not None:
        print(f"{name}: {saved.diagnostic}", file=err)
        return EXIT_FAILURE, None
    return EXIT_SUCCESS, saved


def _energy(arguments: argparse.Namespace, out: TextIO | None, err: TextIO) -> int:
    outputs = [
        (path, name)
        for path, name in ((arguments.json, "JSON output"), (arguments.markdown, "Markdown output"))
        if path is not None
    ]
    try:
        if not outputs:
            raise ValueError("energy needs --json, --markdown, or both")
        given = [(name, "profile") for name in arguments.profiles]
        paths = _output_paths(outputs, [*given, (arguments.calibration, "calibration")])
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE

    # Every document is read, so that each problem is shown. Misuse takes precedence.
    code, profiles, calibration = EXIT_SUCCESS, [], None
    for name in arguments.profiles:
        read, profile = _read_companion(name, "profile", read_profile, err)
        code = max(code, read)
        if profile is not None:
            profiles.append(EnergyInput(name, profile))
    if arguments.calibration is not None:
        read, model = _read_companion(arguments.calibration, "calibration", read_calibration, err)
        code = max(code, read)
        if model is not None:
            calibration = EnergyInput(arguments.calibration, model)
    if code != EXIT_SUCCESS:
        return code

    try:
        text = energy_comparison_text(compare_energy(profiles, calibration))
        document = json.loads(text)
        # The view shows the artifact as written, so that both outputs agree.
        texts = {"JSON output": text, "Markdown output": energy_view(document)}
    except ValueError as error:
        print(f"{PROGRAM}: error: the energy comparison cannot be written: {error}", file=err)
        return EXIT_FAILURE
    for path, (_, output) in zip(paths, outputs, strict=True):
        if not _write_output(texts[output], path, output, out, err):
            return EXIT_FAILURE

    for index, run in enumerate(document["runs"]):
        found = run["estimate"]
        if found is None:
            print(f"run {index}: no estimate: {', '.join(reason['code'] for reason in run['reasons'])}", file=err)
        else:
            energy = found["per_million"]
            print(
                f"run {index}: {found['evidence']} estimate: {energy['value']} ({energy['low']} to {energy['high']}) "
                f"{energy['unit']}",
                file=err,
            )
    for item in document["comparisons"]:
        reasons = ", ".join(dict.fromkeys(reason["code"] for reason in item["reasons"]))
        print(f"run {item['run']} compared with run 0: {item['result']}{reasons and f': {reasons}'}", file=err)
    return EXIT_SUCCESS


def _performance(arguments: argparse.Namespace, out: TextIO | None, err: TextIO) -> int:
    outputs = [
        (path, name)
        for path, name in ((arguments.json, "JSON output"), (arguments.markdown, "Markdown output"))
        if path is not None
    ]
    try:
        if arguments.baseline is None or arguments.candidate is None:
            raise ValueError("performance needs both --baseline and --candidate")
        if not outputs:
            raise ValueError("performance needs --json, --markdown, or both")
        names = [*arguments.baseline, *arguments.candidate]
        paths = _output_paths(outputs, [(name, "measurement to compare") for name in names])
    except ValueError as error:
        print(f"{PROGRAM}: error: {error}", file=err)
        return EXIT_USAGE

    # Every document is read, so that each problem is shown. Misuse takes precedence.
    code, inputs = EXIT_SUCCESS, []
    for name in names:
        read, saved = _read_companion(name, "measurement", read_measurement, err)
        code = max(code, read)
        if saved is not None:
            inputs.append(PerformanceInput(name, saved))
    if code != EXIT_SUCCESS:
        return code

    split = len(arguments.baseline)
    try:
        text = performance_comparison_text(compare_performance(inputs[:split], inputs[split:]))
        document = json.loads(text)
        # The view shows the artifact as written, so that both outputs agree.
        texts = {"JSON output": text, "Markdown output": performance_view(document)}
    except ContradictorySide as error:
        print(f"{PROGRAM}: error: cannot compare the measurements: {error}", file=err)
        return EXIT_FAILURE
    except ValueError as error:
        print(f"{PROGRAM}: error: the performance comparison cannot be written: {error}", file=err)
        return EXIT_FAILURE
    for path, (_, output) in zip(paths, outputs, strict=True):
        if not _write_output(texts[output], path, output, out, err):
            return EXIT_FAILURE

    if any(
        item["evidence"] == "synthetic" for side in ("baseline", "candidate") for item in document[side]["measurements"]
    ):
        print("note: synthetic evidence has invented values", file=err)
    for item in document["metrics"]:
        reasons = ", ".join(dict.fromkeys(reason["code"] for reason in item["reasons"]))
        print(f"{item['quantity']}: {item['result']}{reasons and f': {reasons}'}", file=err)
    return EXIT_SUCCESS


def main(argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None) -> int:
    """Run the command line and return its exit code."""
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    arguments_list = list(sys.argv[1:] if argv is None else argv)
    own, adapter = arguments_list, []
    if arguments_list[:1] in (["replay"], ["run-plan"]) and "--" in arguments_list:
        end = arguments_list.index("--")
        own, adapter = arguments_list[:end], arguments_list[end + 1 :]
    parser = _parser()
    try:
        arguments = parser.parse_args(own)
    except SystemExit as exit_:
        return exit_.code if isinstance(exit_.code, int) else EXIT_USAGE
    if arguments.command in ("select", "plan", "run"):
        try:
            arguments.policy = SelectionPolicy.of(
                arguments.cases,
                arguments.include_deprecated,
                arguments.requests,
                formats=arguments.formats,
                rules=arguments.rules,
                tags=arguments.tags,
                required_capabilities=arguments.required_capabilities,
            )
        except ValueError as error:
            print(f"{PROGRAM}: error: {error}", file=err)
            return EXIT_USAGE
    if arguments.command == "run":
        return _run(arguments, arguments_list, out, err)
    if arguments.command in ("validate", "check", "inspect"):
        return _read_saved(arguments, out, err)
    if arguments.command == "preflight":
        return _preflight(arguments, out, err)
    if arguments.command == "replay":
        arguments.adapter = adapter
        return _replay(arguments, arguments_list, out, err)
    if arguments.command == "run-plan":
        arguments.adapter = adapter
        return _run_plan(arguments, arguments_list, out, err)
    if arguments.command == "compare":
        return _compare(arguments, out, err)
    if arguments.command == "energy":
        return _energy(arguments, out, err)
    if arguments.command == "performance":
        return _performance(arguments, out, err)
    if arguments.command == "plan":
        return _plan(arguments, out, err)
    if arguments.command == "verify-plan":
        return _verify_plan(arguments, out, err)
    return _select(arguments, out, err)


def run() -> None:
    """Entry point of the installed `opentlv-probe` command."""
    raise SystemExit(main())

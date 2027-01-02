# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Text and Markdown views of a valid saved report, the text view of a preflight, and the Markdown views of a
comparison, of an energy comparison, and of a performance comparison, for people.

`run_view` shows a whole report and `check_view` one check in every
session. A view has no evidence of its own: it shows recorded values, with
the member names of the report as labels, and depends on nothing but the
bytes of the report. `docs/report-reader.md` specifies the content and the
order. The layout is not a report format; programs must read the report.

Free text of the report is written as a JSON string. Only enumeration
values, numbers, Booleans, and the words `null` and `not recorded` have no
quotation marks, so no text of a report can imitate them.

`comparison_view` shows the comparison artifact in the same way and reads
nothing else, so it cannot state more than the artifact.
`docs/report-comparison.md` specifies it. `energy_view` does the same for
the energy comparison artifact, which `docs/energy-evidence.md` specifies,
and `performance_view` for the performance comparison artifact, which
`docs/performance-evidence.md` specifies.

Both formats of a report come from the same functions, which write to
`_Lines` or `_Markdown`. Markdown puts every value in a code span, so that no text of a
report becomes markup.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from .evaluation import MISSING
from .provenance import Item, ItemState, Preflight
from .reader import SavedReport, json_text, pointer, reason_paths

NOT_RECORDED = "not recorded"
"""Shown for a member that the report version or this report does not have."""

_COUNTS = (
    "selected",
    "attempted",
    "judged",
    "pass",
    "fail",
    "unsupported",
    "not_applicable",
    "error",
    "undeclared_limit",
    "support_conflict",
    "known",
    "unresolved",
)
_SESSIONS_COUNTS = (*_COUNTS[:2], "not_run", *_COUNTS[2:])
"""The counts of versions 6 and 7. Views of version 5 do not mention the one that it lacks."""

_IDENTITY = ("name", "version", "revision")
_CONTROLS = ("handshake_timeout_ms", "response_timeout_ms", "exit_timeout_ms", "record_limit", "stderr_limit")
_LIMITS = (("cpu_time", "ms"), ("memory", "bytes"))
_NO_REQUEST = "no request was sent"
_DIAGNOSTIC_MEMBERS = ("detail", "native_code")
"""The members of a response that never affect a result."""

_DIAGNOSTICS = "diagnostics (never affect a result)"
_NO_HANDSHAKE = "there is no valid handshake"
_API = "the Python API built the report"
_NO_REASON_MATCH = "no observed rejection was compared with an expected rejection"
_NO_DISPOSITION = "the check is not a finding"
_NO_DECLARATION = "no declaration is in scope"
_NO_DOCUMENT = "no known-defect document was given"
_COMBINATION = (("standard", ("ref", "rules")), ("request", ("operation", "strictness", "view")))
"""The members that identify a combination of edition, rule set, and request."""


class _Lines:
    """Collects the lines of a text view."""

    def __init__(self, title: str) -> None:
        self.lines: list[str] = []

    def section(self, title: str) -> None:
        if self.lines:
            self.lines.append("")
        self.lines.append(title)

    def row(self, depth: int, label: str, value: str | None = None) -> None:
        self.lines.append("  " * depth + label + (":" if value is None else f": {value}"))

    def item(self, depth: int, value: str) -> None:
        self.lines.append("  " * depth + value)

    def table(self, depth: int, label: str, header: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
        self.row(depth - 1, label)
        widths = [max(len(row[column]) for row in (header, *rows)) for column in range(len(header))]
        for row in (header, *rows):
            cells = (cell.ljust(width) for cell, width in zip(row, widths))
            self.lines.append(("  " * depth + "  ".join(cells)).rstrip())

    def text(self) -> str:
        return "\n".join(self.lines) + "\n"


_PLAIN_LABEL = re.compile(r"[A-Za-z0-9_. ()]+")


def _code(value: str) -> str:
    """Return a value as a Markdown code span, in which nothing is markup.

    A value is one line, and only its JSON strings can contain a backtick,
    which would end the span, or a vertical bar, which would end a table
    cell. JSON permits an escape for both, which every Markdown renderer
    shows alike, unlike a backslash before them.
    """
    return "`" + value.replace("`", "\\u0060").replace("|", "\\u007c") + "`"


class _Markdown(_Lines):
    """Collects the lines of a Markdown view: headings, nested lists, and tables."""

    def __init__(
        self, title: str, note: str = "Derived from a saved report, which remains the evidence for every value."
    ) -> None:
        super().__init__(title)
        self.lines += [f"# {title}", "", note]
        self.top = 1
        """The depth of the outermost list items below the last heading."""

    def _heading(self, text: str, top: int) -> None:
        if self.lines[-1]:
            self.lines.append("")
        self.lines += [text, ""]
        self.top = top

    def section(self, title: str) -> None:
        self._heading(f"## {title}", 1)

    def row(self, depth: int, label: str, value: str | None = None) -> None:
        # Labels are words of this module, except for check IDs, case IDs, and locations.
        shown = label if _PLAIN_LABEL.fullmatch(label) else _code(label)
        self._entry(depth, shown + (":" if value is None else f": {_code(value)}"))

    def item(self, depth: int, value: str) -> None:
        self._entry(depth, _code(value))

    def _entry(self, depth: int, text: str) -> None:
        self.lines.append("  " * (depth - self.top) + f"- {text}")

    def table(self, depth: int, label: str, header: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
        self._heading(f"### {label.capitalize()}", depth)
        self.lines.append("| " + " | ".join(header) + " |")
        self.lines.append("| " + " | ".join("---" for _ in header) + " |")
        self.lines += ["| " + " | ".join(_code(cell) for cell in row) + " |" for row in rows]
        self.lines.append("")

    def text(self) -> str:
        return "\n".join(self.lines).rstrip("\n") + "\n"


def _null(meaning: str) -> str:
    return f"null ({meaning})"


def _word(value: str | int | None) -> str:
    """Show an enumeration value, a number, a Boolean, or a null that is explained elsewhere."""
    return value if isinstance(value, str) else json_text(value)


def _text(value: Any, null: str | None = None) -> str:
    """Show free text or an open value as JSON. `null` is the meaning of a null."""
    return _null(null) if value is None and null is not None else json_text(value)


def _optional(item: dict[str, Any], member: str) -> str:
    return json_text(item[member]) if member in item else NOT_RECORDED


def _identity(lines: _Lines, depth: int, label: str, identity: dict[str, Any] | None) -> None:
    if identity is None:
        lines.row(depth, label, _null(_NO_HANDSHAKE))
        return
    lines.row(depth, label)
    for member in _IDENTITY:
        lines.row(depth + 1, member, _optional(identity, member))


def _declaration(lines: _Lines, depth: int, declaration: dict[str, Any]) -> None:
    lines.row(depth, "finding", _text(declaration["finding"]))
    _identity(lines, depth, "implementation", declaration["implementation"])
    for member in ("check_id", "digest", "observation"):
        lines.row(depth, member, _text(declaration[member]))
    review = declaration["review"]
    lines.row(depth, "review")
    lines.row(depth + 1, "status", review["status"])
    lines.row(depth + 1, "reviewers", _optional(review, "reviewers"))
    lines.row(depth + 1, "date", _optional(review, "date"))
    lines.row(depth, "required", _word(declaration["required"]))


def _outcome(item: dict[str, Any]) -> str:
    cause = item["cause"] if item["cause"] is not None else _null("the declaration is not stale")
    return f"outcome {item['outcome']}, cause {cause}"


# Run view --------------------------------------------------------------------


def run_view(report: SavedReport, markdown: bool = False) -> str:
    """Return the run view of a valid report, as text or as Markdown."""
    document = report.document
    if document is None:
        raise ValueError("only a valid report has a view")
    lines = (_Markdown if markdown else _Lines)("Probe report")
    lines.section("Source")
    lines.row(1, "schema", document["schema"])
    lines.row(1, "size", f"{report.size} bytes")
    lines.row(1, "sha256", json_text(report.sha256))
    _ci(lines, document)
    _run(lines, document)
    if "plan" in document:
        _plan(lines, document["plan"])
    _selection(lines, document["selection"])
    _known_defects(lines, document)
    for number, implementation in enumerate(document["implementations"]):
        _implementation(lines, number, implementation)
    if not document["implementations"]:
        lines.section("Sessions: []")
    _diagnostics(lines, document["implementations"])
    return lines.text()


def _ci(lines: _Lines, document: dict[str, Any]) -> None:
    ci = document["ci"]
    lines.section("CI result")
    lines.row(1, "result", ci["result"])
    lines.row(1, "exit_code", _word(ci["exit_code"]))
    lines.row(1, "reasons", None if ci["reasons"] else "[]")
    # In a valid report, the recorded reasons are exactly the conditions met.
    for reason, paths in reason_paths(document).items():
        lines.row(2, reason)
        for path in paths:
            lines.item(3, pointer(path))
    if "known_defects" not in document:
        lines.row(1, "known findings", NOT_RECORDED)
        return
    known = [
        (pointer(("implementations", number, "checks", index)), check)
        for number, implementation in enumerate(document["implementations"])
        for index, check in enumerate(implementation["checks"])
        if check["disposition"] == "known"
    ]
    lines.row(1, "known findings", None if known else "[]")
    for location, check in known:
        lines.row(
            2,
            location,
            f"{json_text(check['check_id'])}, verdict {check['verdict']}, disposition known, "
            f"declaration {check['declaration']}",
        )


def _run(lines: _Lines, document: dict[str, Any]) -> None:
    probe, reproduction, corpus = document["probe"], document["reproduction"], document["corpus"]
    lines.section("Run")
    lines.row(1, "probe version", _text(probe["version"]))
    lines.row(1, "reproduction")
    lines.row(2, "command", _text(reproduction["command"], _API))
    for member in ("python", "platform", "dependencies"):
        lines.row(2, member, _text(reproduction[member]))
    lines.row(1, "corpus")
    lines.row(2, "path", _text(corpus["path"]))
    lines.row(2, "root", _text(corpus["root"]))
    for member in ("collection", "conformance_evidence", "usable"):
        lines.row(2, member, _word(corpus[member]))
    _corpus_evidence(lines, corpus)


def _corpus_evidence(lines: _Lines, corpus: dict[str, Any]) -> None:
    lines.row(2, "snapshot", _text(corpus["snapshot"]))
    lines.row(2, "files", None if corpus["files"] else "[]")
    for file in corpus["files"]:
        lines.row(3, "path", _text(file["path"]))
        lines.row(3, "sha256", _text(file["sha256"], "the file could not be read"))
    lines.row(2, "defects", None if corpus["defects"] else "[]")
    for index, defect in enumerate(corpus["defects"]):
        lines.row(3, f"defect {index}")
        for member in ("path", "code", "message", "case_id"):
            lines.row(4, member, _optional(defect, member))


def _plan(lines: _Lines, plan: dict[str, Any]) -> None:
    """Show the identity of the plan. Its checks and exclusions are those of the report."""
    document = plan["document"]
    lines.section("Plan")
    lines.row(1, "path", _text(plan["path"], _API))
    lines.row(1, "sha256", _text(plan["sha256"]))
    lines.row(1, "schema", document["schema"])
    lines.row(1, "digest", _text(document["digest"]))
    lines.row(1, "selection")
    for member, value in document["selection"].items():
        lines.row(2, member, _text(value))
    lines.row(1, "groups")
    for number, group in enumerate(document["groups"]):
        lines.row(2, f"group {number}", _text(group))


def _selection(lines: _Lines, selection: dict[str, Any]) -> None:
    lines.section("Selection")
    _selected(lines, 1, selection)


def _selected(lines: _Lines, depth: int, selection: dict[str, Any]) -> None:
    lines.row(depth, "requests", _text(selection["requests"]))
    lines.row(depth, "cases", _text(selection["cases"]))
    lines.row(depth, "include_deprecated", _word(selection["include_deprecated"]))
    lines.row(depth, "checks", _word(selection["checks"]))
    lines.row(depth, "excluded", None if selection["excluded"] else "[]")
    for item in selection["excluded"]:
        lines.row(depth + 1, json_text(item["case_id"]), f"{item['reason']}, {json_text(item['detail'])}")


def _known_defects(lines: _Lines, document: dict[str, Any]) -> None:
    if "known_defects" not in document:
        lines.section(f"Declarations: {NOT_RECORDED}")
        return
    known_defects = document["known_defects"]
    if known_defects is None:
        lines.section(f"Declarations: {_null(_NO_DOCUMENT)}")
        return
    lines.section("Declarations")
    lines.row(1, "path", _text(known_defects["path"], _API))
    lines.row(1, "schema", known_defects["schema"])
    lines.row(1, "sha256", _text(known_defects["sha256"]))
    lines.row(1, "declarations", None if known_defects["declarations"] else "[]")
    for index, declaration in enumerate(known_defects["declarations"]):
        lines.row(2, f"declaration {index}")
        _declaration(lines, 3, declaration)


def _title(number: int, implementation: dict[str, Any]) -> str:
    """Name an element of `implementations`: a session in version 5, and a test execution in every other one."""
    return f"{'Session' if 'session' in implementation else 'Execution'} {number}"


def _implementation(lines: _Lines, number: int, implementation: dict[str, Any]) -> None:
    command, sessions = implementation["command"], implementation.get("sessions")
    plan_groups = implementation.get("plan_groups")
    single = sessions is None and plan_groups is None
    # What version 5 records with the only session applies to all sessions of the other versions.
    common = implementation["session"] if single else implementation
    lines.section(_title(number, implementation))
    _identity(lines, 1, "adapter", implementation["adapter"])
    _identity(lines, 1, "implementation", implementation["implementation"])
    lines.row(1, "command")
    lines.row(2, "program", _text(command["program"]))
    lines.row(2, "arguments", _text(command["arguments"]))
    lines.row(2, "environment", command["environment"])
    lines.row(2, "working_directory", _text(command["working_directory"], "the working directory of Probe"))
    if not single:
        _isolation(lines, implementation["isolation"])
    if plan_groups is not None:
        lines.row(1, "workers", _word(implementation["workers"]))
        lines.row(1, "stop reason", implementation["stop"]["reason"])
    lines.row(1, "protocol")
    lines.row(2, "offered", _text(common["protocol"]["offered"]))
    lines.row(2, "selected", _text(common["protocol"]["selected"], _NO_HANDSHAKE))
    lines.row(2, "handshake", _text(implementation["handshake"], _NO_HANDSHAKE))
    lines.row(1, "containment", common["containment"])
    lines.row(1, "controls")
    for member in _CONTROLS:
        lines.row(2, member, _word(common["controls"][member]))
    if not single:
        for member, unit in _LIMITS:
            _limit(lines, 2, member, unit, common["controls"][member])
    if single:
        lines.row(1, "status", common["status"])
        _exit(lines, 1, common)
    elif plan_groups is not None:
        lines.row(1, "plan_groups")
        for index, group in enumerate(plan_groups):
            _plan_group(lines, index, group)
    else:
        lines.row(1, "sessions", None if sessions else "[]")
        for index, session in enumerate(sessions):
            lines.row(2, f"session {index}")
            _session(lines, 3, session)
    lines.row(1, "counts")
    counts, names = implementation["counts"], _COUNTS if single else _SESSIONS_COUNTS
    for member in names:
        lines.row(2, member, _optional(counts, member))

    outcomes = implementation.get("declarations")
    if outcomes is None:
        lines.row(1, "declarations", NOT_RECORDED)
    else:
        lines.row(1, "declarations", None if outcomes else "[]")
        for item in outcomes:
            lines.row(2, f"declaration {item['index']}", _outcome(item))

    _groups(lines, implementation, names)
    checks = implementation["checks"]
    if not checks:
        lines.row(1, "checks", "[]")
        return
    columns = {} if single else {"session": _NO_REQUEST}
    if plan_groups is not None:
        columns = {"plan_group": "", **columns}
    columns |= {"reason_match": _NO_REASON_MATCH, "disposition": _NO_DISPOSITION}
    if outcomes is not None:
        columns["declaration"] = _NO_DECLARATION
    rows = [
        (
            json_text(check["check_id"]),
            check["execution"]["status"],
            check["verdict"],
            *(_word(check[column]) for column in columns),
        )
        for check in checks
    ]
    lines.table(2, "checks", ("check_id", "execution", "verdict", *columns), rows)
    for column, meaning in columns.items():
        if any(check[column] is None for check in checks):
            lines.row(2, f"{column} null", meaning)
    if isinstance(lines, _Markdown):
        _not_judged(lines, checks)


def _isolation(lines: _Lines, isolation: dict[str, Any]) -> None:
    lines.row(1, "isolation")
    # Version 7 records the last two for each group.
    for member in ("mode", "restart_budget", "restarts_used"):
        if member in isolation:
            lines.row(2, member, _word(isolation[member]))
    if "stop" in isolation:
        lines.row(2, "stop reason", isolation["stop"]["reason"])


def _plan_group(lines: _Lines, number: int, group: dict[str, Any]) -> None:
    """Show the evidence of one group of a plan, whose checks the section for the plan lists."""
    if group["stop"] is None:
        lines.row(2, f"group {number}", _null("the group was not started"))
        return
    lines.row(2, f"group {number}")
    lines.row(3, "stop reason", group["stop"]["reason"])
    lines.row(3, "interruption", group["interruption"] or _null("the group was not interrupted"))
    lines.row(3, "restarts_used", _word(group["restarts_used"]))
    lines.row(3, "limits")
    for member, unit in _LIMITS:
        _limit(lines, 4, member, unit, group["limits"][member])
    lines.row(3, "sessions", None if group["sessions"] else "[]")
    for index, session in enumerate(group["sessions"]):
        lines.row(4, f"session {index}")
        _session(lines, 5, session)


def _limit(lines: _Lines, depth: int, member: str, unit: str, limit: dict[str, Any] | None) -> None:
    """Show a resource limit, with the reason when it was not in effect."""
    if limit is None:
        lines.row(depth, member, _null("no limit was requested"))
        return
    lines.row(depth, member)
    lines.row(depth + 1, "state", limit["state"])
    lines.row(depth + 1, "required", _word(limit["required"]))
    lines.row(depth + 1, f"requested_{unit}", _word(limit[f"requested_{unit}"]))
    for name in (f"effective_{unit}", "scope", "mechanism"):
        lines.row(depth + 1, name, _null("the limit is unavailable") if limit[name] is None else _word(limit[name]))
    lines.row(depth + 1, "detail", _text(limit["detail"]))


def _exit(lines: _Lines, depth: int, session: dict[str, Any]) -> None:
    no_exit = "Probe terminated the adapter" if session["terminated"] else "the adapter did not start"
    lines.row(depth, "exit_status", _text(session["exit_status"], no_exit))
    lines.row(depth, "terminated", _word(session["terminated"]))


def _session(lines: _Lines, depth: int, session: dict[str, Any]) -> None:
    """Show one element of a list of sessions. Its detail and its standard error are diagnostics."""
    lines.row(depth, "status", session["status"])
    lines.row(depth, "start", session["start"])
    lines.row(depth, "handshake", session["handshake"] or _null(_NO_HANDSHAKE))
    changed = _text(session["changed_handshake"], "the handshake is not changed")
    lines.row(depth, "changed_handshake", changed)
    lines.row(depth, "requests", _word(session["requests"]))
    _exit(lines, depth, session)
    lines.row(depth, "cleanup", session["cleanup"] or _null("no process started"))
    lines.row(depth, "limit_events", ", ".join(session["limit_events"]) or "[]")


def _groups(lines: _Lines, implementation: dict[str, Any], names: Sequence[str]) -> None:
    """Show the counts of each combination of edition, rule set, and request, and those without a judged check."""
    header = [name for _, parts in _COMBINATION for name in parts]
    for member, counts in (("groups", names), ("not_judged", ())):
        items = implementation.get(member)
        if not items:
            lines.row(1, member, NOT_RECORDED if items is None else "[]")
            continue
        rows = [
            (
                *(json_text(item[part][name]) for part, parts in _COMBINATION for name in parts),
                *(_word(item["counts"][name]) for name in counts),
            )
            for item in items
        ]
        lines.table(2, member, (*header, *counts), rows)


def _not_judged(lines: _Lines, checks: list[dict[str, Any]]) -> None:
    """Show why the selected checks without the verdict `pass` or `fail` have none."""
    rows = []
    for check in checks:
        if check["verdict"] in ("pass", "fail"):
            continue
        support, response = check["support"], check["response"] or {}
        rows.append(
            (
                json_text(check["check_id"]),
                check["execution"]["status"],
                "null" if support is None else support["applicability"],
                _optional(response, "cause"),
                _optional(response, "limit"),
            )
        )
    if not rows:
        lines.row(2, "checks not judged", "[]")
        return
    lines.table(2, "checks not judged", ("check_id", "execution", "support", "response.cause", "response.limit"), rows)
    if any(check["support"] is None for check in checks):
        lines.row(2, "support null", "the check was not run")


def _diagnostics(lines: _Lines, implementations: list[dict[str, Any]]) -> None:
    lines.section("Diagnostics (never affect a result)")
    for number, implementation in enumerate(implementations):
        lines.row(1, _title(number, implementation).lower())
        if "session" in implementation:
            _session_diagnostics(lines, 2, implementation["session"])
            continue
        if "plan_groups" in implementation:
            lines.row(2, "stop detail", _text(implementation["stop"]["detail"]))
            for index, group in enumerate(implementation["plan_groups"]):
                if group["stop"] is not None:
                    lines.row(2, f"group {index}")
                    _stop_diagnostics(lines, 3, group["stop"], group["sessions"])
            continue
        _stop_diagnostics(lines, 2, implementation["isolation"]["stop"], implementation["sessions"])
    if not implementations:
        lines.row(1, "sessions", "[]")


def _stop_diagnostics(lines: _Lines, depth: int, stop: dict[str, Any], sessions: list[dict[str, Any]]) -> None:
    lines.row(depth, "stop detail", _text(stop["detail"]))
    for index, session in enumerate(sessions):
        lines.row(depth, f"session {index}")
        _session_diagnostics(lines, depth + 1, session)


def _session_diagnostics(lines: _Lines, depth: int, session: dict[str, Any]) -> None:
    lines.row(depth, "detail", _text(session["detail"]))
    lines.row(depth, "stderr")
    for member in ("size", "truncated", "text"):
        lines.row(depth + 1, member, _text(session["stderr"][member]))


# Check view ------------------------------------------------------------------


def has_check(report: SavedReport, check_id: str) -> bool:
    """Whether a valid report contains a check."""
    implementations = report.document["implementations"] if report.document is not None else []
    return any(check["check_id"] == check_id for item in implementations for check in item["checks"])


def check_view(report: SavedReport, check_id: str, markdown: bool = False) -> str:
    """Return the view of one check of a valid report, in every session, as text or as Markdown."""
    if report.document is None or not has_check(report, check_id):
        raise ValueError("only a check of a valid report has a view")
    known_defects = report.document.get("known_defects")
    lines = (_Markdown if markdown else _Lines)("Probe report check")
    for number, implementation in enumerate(report.document["implementations"]):
        # Every session of a valid report has the same checks.
        check = next(item for item in implementation["checks"] if item["check_id"] == check_id)
        lines.section(_title(number, implementation))
        _check(lines, check)
        if known_defects is None and "declaration" not in check:
            lines.row(1, "declaration", NOT_RECORDED)
        elif known_defects is None or check["declaration"] is None:
            lines.row(1, "declaration", _null(_NO_DECLARATION))
        else:
            index = check["declaration"]
            lines.row(1, f"declaration {index}", _outcome(implementation["declarations"][index]))
            _declaration(lines, 2, known_defects["declarations"][index])
        support, response = check["support"], check["response"] or {}
        lines.row(1, _DIAGNOSTICS)
        lines.row(2, "execution.detail", _text(check["execution"]["detail"]))
        lines.row(2, "support.detail", NOT_RECORDED if support is None else _text(support["detail"]))
        for member in _DIAGNOSTIC_MEMBERS:
            lines.row(2, f"response.{member}", _optional(response, member))
    return lines.text()


def _check(lines: _Lines, check: dict[str, Any]) -> None:
    for member in ("check_id", "case_id", "key", "digest"):
        lines.row(1, member, _text(check[member]))
    lines.row(1, "state", check["state"])
    if "standard" in check:
        lines.row(1, "standard")
        for member in ("ref", "rules"):
            lines.row(2, member, _text(check["standard"][member]))
    else:
        lines.row(1, "standard", NOT_RECORDED)
    lines.row(1, "request")
    for member in ("operation", "strictness", "view"):
        lines.row(2, member, _text(check["request"][member]))
    lines.row(1, "requires", _text(check["requires"]))
    lines.row(1, "expect", _text(check["expect"]))
    support = check["support"]
    lines.row(1, "support", _null("the check was not run") if support is None else support["applicability"])
    if "plan_group" in check:
        lines.row(1, "plan_group", _word(check["plan_group"]))
    if "session" in check:
        lines.row(1, "session", _text(check["session"], _NO_REQUEST))
    lines.row(1, "request_id", _text(check["request_id"], _NO_REQUEST))
    lines.row(1, "execution status", check["execution"]["status"])
    response = check["response"]
    if response is not None:
        response = {name: value for name, value in response.items() if name not in _DIAGNOSTIC_MEMBERS}
    lines.row(1, "response", _text(response, "no valid response was received"))
    for member in ("undeclared_limit", "support_conflict"):
        lines.row(1, member, _word(check[member]))
    lines.row(1, "verdict", check["verdict"])
    lines.row(1, "reason_match", check["reason_match"] or _null(_NO_REASON_MATCH))
    lines.row(1, "differences", None if check["differences"] else "[]")
    for item in check["differences"]:
        lines.row(2, f"expected result {item['expected']}")
        lines.row(3, "truncated", _word(item["truncated"]))
        lines.row(3, "changes")
        for change in item["changes"]:
            lines.row(4, "pointer", _text(change["pointer"]))
            for member in ("expected", "observed"):
                lines.row(5, member, _optional(change, member))
    lines.row(1, "disposition", check["disposition"] or _null(_NO_DISPOSITION))


# Preflight view --------------------------------------------------------------


def preflight_view(result: Preflight) -> str:
    """Return each item of a preflight with its state, and the reasons against a replay.

    Recorded values are data of the source report, so they are never shown
    in a form that a shell would accept.
    """
    document = result.source.document
    assert document is not None
    lines = _Lines("Probe preflight")
    lines.section("Source")
    lines.row(1, "schema", document["schema"])
    lines.row(1, "sha256", json_text(result.source.sha256))
    lines.section("Scope")
    lines.row(1, "replay", "full" if result.focus is None else "focused")
    if result.focus is not None:
        lines.row(1, "check", json_text(result.focus))

    lines.section("Required items")
    for item in result.items:
        if item.required and item.check_id is None:
            _item(lines, 1, item.name, item)
    lines.section("Checks")
    ineligible = dict(result.ineligible)
    previous = None
    for item in result.items:
        if item.check_id is None:
            continue
        if item.check_id != previous:
            previous = item.check_id
            lines.row(1, json_text(item.check_id))
            if item.check_id in ineligible:
                lines.row(2, "ineligible", json_text(ineligible[item.check_id]))
        _item(lines, 2, item.name, item)
    if previous is None:
        lines.row(1, "checks", "[]")
    lines.section("Informational items (never affect the result)")
    for item in result.items:
        if not item.required:
            _item(lines, 1, item.name, item)

    lines.section("Result")
    lines.row(1, "refused", _word(result.refused))
    lines.row(1, "reasons", None if result.reasons else "[]")
    for reason in result.reasons:
        lines.item(2, reason)
    return lines.text()


def _item(lines: _Lines, depth: int, label: str, item: Item) -> None:
    lines.row(depth, label, item.state)
    if item.state is ItemState.VERIFIED:
        return
    for name, value in (("recorded", item.recorded), ("found", item.found)):
        if value is not MISSING:
            lines.row(depth + 1, name, _text(value))
    if item.detail:
        lines.row(depth + 1, "detail", json_text(item.detail))


# Comparison view -------------------------------------------------------------

_COMPARISON_NOTE = (
    "Derived from the comparison artifact of saved reports, which remain the evidence for every value. "
    "A comparison is neither a conformance verdict nor a CI result: runs can agree and all fail."
)
_NO_SESSION = "the run has no session"
_SHARED = ("verdict", "observation", "reason_match", "disposition")
"""The results that are compared only for a check that every run judged."""
_NOT_SHARED = "not shared"
_CHANGES = (
    "regression",
    "incomparable",
    "support-lost",
    "support-changed",
    "support-gained",
    "improvement",
    "unchanged",
    "not-judged",
)
"""The changes in the order of their table, in which an error is as prominent as a regression."""


def comparison_view(document: dict[str, Any]) -> str:
    """Return the Markdown view of a valid comparison artifact."""
    runs, entries = document["runs"], document["entries"]
    names = [run.get("role", f"run {index}") for index, run in enumerate(runs)]
    lines = _Markdown("Probe comparison", _COMPARISON_NOTE)
    lines.section("Result")
    lines.row(1, "schema", document["schema"])
    lines.row(1, "probe version", _text(document["probe"]["version"]))
    lines.row(1, "mode", document["mode"])
    lines.row(1, "result", document["result"]["result"])
    reasons = document["result"]["reasons"]
    lines.row(1, "reasons", None if reasons else "[]")
    for reason in reasons:
        lines.item(2, reason)
    lines.row(1, "shared judged checks", _word(document["totals"]["shared_judged"]))
    _run_tables(lines, names, runs)
    _totals(lines, document["totals"])
    if document["mode"] == "baseline":
        _changes(lines, entries)
    _entries(lines, names, entries)
    for name, run in zip(names, runs, strict=True):
        lines.section(name.capitalize())
        _compared_run(lines, run)
    return lines.text()


def _run_tables(lines: _Lines, names: Sequence[str], runs: Sequence[dict[str, Any]]) -> None:
    lines.section("Coverage")
    identities = []
    for name, run in zip(names, runs, strict=True):
        identity = run["implementation"]
        shown = ["null"] * 3 if identity is None else [_optional(identity, item) for item in _IDENTITY]
        identities.append((name, *shown, json_text(run["reproduction"]["platform"]), json_text(run["report"]["path"])))
    lines.table(2, "runs", ("run", *_IDENTITY, "platform", "report"), identities)
    if any(run["implementation"] is None for run in runs):
        lines.row(2, "implementation null", _NO_HANDSHAKE)
    columns = tuple(runs[0]["coverage"])
    rows = [
        (name, *(_word(run["coverage"][item]) for item in columns)) for name, run in zip(names, runs, strict=True)
    ]
    lines.table(2, "coverage of each run", ("run", *columns), rows)
    rows = [
        (name, *("null" if run["counts"] is None else _optional(run["counts"], item) for item in _COUNTS))
        for name, run in zip(names, runs, strict=True)
    ]
    lines.table(2, "counts of each report", ("run", *_COUNTS), rows)
    if any(run["counts"] is None for run in runs):
        lines.row(2, "counts null", _NO_SESSION)


def _totals(lines: _Lines, totals: dict[str, Any]) -> None:
    lines.section("Totals")
    lines.row(1, "entries", _word(totals["entries"]))
    lines.row(1, "shared_judged", _word(totals["shared_judged"]))
    groups = {name: value for name, value in totals.items() if isinstance(value, dict) and name != "changes"}
    groups |= {f"changes.{name}": value for name, value in totals.get("changes", {}).items()}
    rows = [
        (name, value, _word(count)) for name, counts in groups.items() for value, count in counts.items()
    ]
    lines.table(2, "number of entries", ("compared", "value", "entries"), rows)


def _changes(lines: _Lines, entries: Sequence[dict[str, Any]]) -> None:
    """List the changes from the baseline, except where nothing changed."""
    changed = [
        entry
        for entry in entries
        if entry["change"]["change"] not in ("unchanged", "not-judged")
        or entry["change"]["reason_match"] is not None
        or entry["change"]["disposition"] is not None
    ]
    lines.section("Changes")
    if not changed:
        lines.row(1, "changes", "[]")
        return
    columns = ("change", "cause", "reason_match", "disposition")
    rows = [
        (
            json_text(entry["check_id"]),
            *(_word(entry["change"][item]) for item in columns),
            *(_record(run) for run in entry["runs"]),
        )
        for entry in sorted(changed, key=lambda entry: _CHANGES.index(entry["change"]["change"]))
    ]
    lines.table(2, "changes of the candidate", ("check_id", *columns, "baseline", "candidate"), rows)
    lines.row(2, "cause null", "the entry is comparable")
    lines.row(2, "reason_match null and disposition null", "no change")


def _record(run: dict[str, Any]) -> str:
    """Show in one cell whether a run has a check, and its verdict."""
    if run["state"] == "missing":
        return f"missing ({run['reason']})"
    return str(run["verdict"] if run["state"] == "present" else run["state"])


def _entries(lines: _Lines, names: Sequence[str], entries: Sequence[dict[str, Any]]) -> None:
    lines.section("Checks")
    if not entries:
        lines.row(1, "checks", "[]")
        return
    rows = [
        (
            json_text(entry["check_id"]),
            entry["matching"],
            _word(entry["support"]),
            *(_NOT_SHARED if entry["shared"] is None else _word(entry["shared"][item]) for item in _SHARED),
            *(_record(run) for run in entry["runs"]),
        )
        for entry in entries
    ]
    lines.table(2, "all checks", ("check_id", "matching", "support", *_SHARED, *names), rows)
    lines.row(2, _NOT_SHARED, "not every run judged the check with the same definition")
    if any(entry["support"] is None for entry in entries):
        lines.row(2, "support null", "the entry is not common")
    for member, meaning in (
        ("reason_match", "a run has no reason match"),
        ("disposition", "the check is not a finding in a run"),
    ):
        if any(entry["shared"] is not None and entry["shared"][member] is None for entry in entries):
            lines.row(2, f"{member} null", meaning)

    detailed = [(index, entry) for index, entry in enumerate(entries) if _has_details(entry)]
    lines.section("Differences and gaps")
    if not detailed:
        lines.row(1, "checks", "[]")
    for index, entry in detailed:
        lines.row(1, json_text(entry["check_id"]))
        _details(lines, names, index, entry)


def _has_details(entry: dict[str, Any]) -> bool:
    """Whether a check is not shared, or anything recorded about it differs between the runs."""
    shared = entry["shared"]
    return (
        shared is None
        or shared["verdict"] == "mixed"
        or shared["observation"] != "identical"
        or "different" in (shared["reason_match"], shared["disposition"])
        or len({run["lifecycle"] for run in entry["runs"]}) > 1
    )


def _details(lines: _Lines, names: Sequence[str], index: int, entry: dict[str, Any]) -> None:
    lines.row(2, "entry", f"/entries/{index}")
    lines.row(2, "digest", json_text(entry["digest"]))
    lines.row(2, "matching", entry["matching"])
    if entry["conflicts"]:
        lines.row(2, "conflicts", ", ".join(entry["conflicts"]))
    if entry["shared"] is not None and len(entry["shared"]["groups"]) > 1:
        lines.row(2, "runs with equal observations")
        for group in entry["shared"]["groups"]:
            lines.item(3, ", ".join(names[number] for number in group))
    for name, run in zip(names, entry["runs"], strict=True):
        lines.row(2, name, _record(run))
        if run["state"] == "missing" and run["exclusion"] is not None:
            lines.row(3, "exclusion", run["exclusion"])
        if run["state"] != "present":
            continue
        lines.row(3, "pointer", run["pointer"])
        lines.row(3, "lifecycle", run["lifecycle"])
        lines.row(3, "execution", run["execution"])
        lines.row(3, "reason_match", run["reason_match"] or _null(_NO_REASON_MATCH))
        lines.row(3, "disposition", run["disposition"] or _null(_NO_DISPOSITION))
        if "unsupported" in run:
            unsupported = run["unsupported"]
            for member in ("cause", "limit"):
                lines.row(3, member, _text(unsupported[member], "the report records none"))
            for member in ("undeclared_limit", "support_conflict"):
                lines.row(3, member, _word(unsupported[member]))
        if "observation" in run:
            lines.row(3, "observation", _text(run["observation"]))


def _compared_run(lines: _Lines, run: dict[str, Any]) -> None:
    lines.row(1, "report")
    lines.row(2, "path", _text(run["report"]["path"]))
    lines.row(2, "schema", run["report"]["schema"])
    lines.row(2, "sha256", _text(run["report"]["sha256"]))
    lines.row(1, "CI result")
    lines.row(2, "result", run["ci"]["result"])
    lines.row(2, "exit_code", _word(run["ci"]["exit_code"]))
    lines.row(2, "reasons", ", ".join(run["ci"]["reasons"]) or "[]")
    lines.row(1, "known_defects_sha256", _text(run["known_defects_sha256"], "no declarations were applied"))
    _identity(lines, 1, "adapter", run["adapter"])
    _identity(lines, 1, "implementation", run["implementation"])
    session = run["session"]
    lines.row(1, "session", _null(_NO_SESSION) if session is None else None)
    if session is not None:
        lines.row(2, "status", session["status"])
        for member in _CONTROLS:
            lines.row(2, member, _word(session["controls"][member]))
    lines.row(1, "probe version", _text(run["probe"]["version"]))
    lines.row(1, "reproduction")
    for member in ("python", "platform", "dependencies"):
        lines.row(2, member, _text(run["reproduction"][member]))
    lines.row(1, "selection")
    _selected(lines, 2, run["selection"])
    corpus = run["corpus"]
    lines.row(1, "corpus")
    for member in ("collection", "conformance_evidence", "usable"):
        lines.row(2, member, _word(corpus[member]))
    _corpus_evidence(lines, corpus)


# Energy comparison view ------------------------------------------------------

_ENERGY_NOTE = (
    "Derived from the energy comparison artifact of saved Callgrind profiles, which remain the evidence for every "
    "count. An estimate is a prediction for the target of the calibration, not a measurement. It is neither a "
    "conformance verdict nor a CI result."
)
_SYNTHETIC_NOTE = (
    "**Synthetic evidence:** the calibration has invented values, so no energy here says anything about a real "
    "computer."
)
_NO_ENERGY = "no estimate"
_ENERGY = ("value", "low", "high")


def energy_view(document: dict[str, Any]) -> str:
    """Return the Markdown view of a valid energy comparison artifact."""
    calibration, runs, comparisons = document["calibration"], document["runs"], document["comparisons"]
    names = ["reference", *(f"run {index}" for index in range(1, len(runs)))]
    synthetic = calibration is not None and calibration["evidence"] == "synthetic"
    lines = _Markdown("Probe energy comparison", _ENERGY_NOTE + (f"\n\n{_SYNTHETIC_NOTE}" if synthetic else ""))

    lines.section("Result")
    lines.row(1, "schema", document["schema"])
    lines.row(1, "probe version", _text(document["probe"]["version"]))
    if calibration is None:
        lines.row(1, "calibration", _null("none was given"))
    else:
        lines.row(1, "calibration", f"{calibration['id']}, revision {calibration['revision']}")
        lines.row(1, "evidence", calibration["evidence"])
        lines.row(1, "target", _text(calibration["target"]["name"]))
        lines.row(1, "boundary", calibration["measurement"]["boundary"])
        lines.row(1, "idle energy", calibration["measurement"]["idle"])
        lines.row(1, "instrument accuracy", _text(calibration["measurement"]["accuracy"], _NO_ACCURACY))
    rows = [
        (name, *(_optional(run["implementation"], item) for item in _IDENTITY), _text(run["path"]))
        for name, run in zip(names, runs, strict=True)
    ]
    lines.table(2, "runs", ("run", *_IDENTITY, "profile"), rows)
    rows = []
    for name, run in zip(names, runs, strict=True):
        found = run["estimate"]
        rows.append(
            (name, *(4 * [_NO_ENERGY]), ", ".join(reason["code"] for reason in run["reasons"]))
            if found is None
            else (name, *(found["per_million"][item] for item in _ENERGY), found["max_error"], found["evidence"])
        )
    unit = "J per million operations"
    columns = ("run", f"estimate in {unit}", *_ENERGY[1:], "max_error", "evidence or reasons")
    lines.table(2, "estimated energy", columns, rows)
    if comparisons:
        rows = []
        for item in comparisons:
            difference = item["difference"]
            shown = 3 * ["not compared"] if difference is None else [difference[member] for member in _ENERGY]
            reasons = ", ".join(dict.fromkeys(reason["code"] for reason in item["reasons"])) or "[]"
            rows.append((names[item["run"]], item["result"], *shown, reasons))
        columns = ("run", "result", f"difference in {unit}", *_ENERGY[1:], "reasons")
        lines.table(2, "comparison with the reference", columns, rows)
        for result, meaning in _ENERGY_RESULTS.items():
            if any(item["result"] == result for item in comparisons):
                lines.row(2, result, meaning)
    else:
        lines.section("Comparison with the reference")
        lines.row(1, "comparisons", "[] (there is no other run)")
    rows = [
        (event, *(run["counters"][event].get("per_operation", run["counters"][event]["status"]) for run in runs))
        for event in runs[0]["counters"]
    ]
    lines.table(2, "counts per operation", ("event", *names), rows)

    if comparisons and any(item["reasons"] for item in comparisons):
        lines.section("Exclusions")
        for item in comparisons:
            if item["reasons"]:
                lines.row(1, names[item["run"]], item["result"])
                _reasons(lines, 2, item["reasons"])
    if calibration is not None:
        lines.section("Calibration")
        _members(lines, 1, {name: value for name, value in calibration.items() if name != "insufficiencies"})
        lines.row(1, "insufficiencies", None if calibration["insufficiencies"] else "[]")
        _reasons(lines, 2, calibration["insufficiencies"])
    for name, run in zip(names, runs, strict=True):
        lines.section(name.capitalize())
        _members(lines, 1, {member: value for member, value in run.items() if member not in ("estimate", "reasons")})
        lines.row(1, "estimate", _null("the reasons follow") if run["estimate"] is None else None)
        _members(lines, 2, run["estimate"] or {})
        lines.row(1, "reasons", None if run["reasons"] else "[]")
        _reasons(lines, 2, run["reasons"])
    return lines.text()


_NO_ACCURACY = "none is stated"
_ENERGY_RESULTS = {
    "refused": "the work or the conditions differ, so nothing is compared",
    "counts-only": "a run has no estimate, which is not an energy of zero",
    "inconclusive": "the intervals overlap, so neither run is shown to need less energy",
    "lower": "the whole interval of the run is below that of the reference",
    "higher": "the whole interval of the run is above that of the reference",
}


# Performance comparison view -------------------------------------------------

_PERFORMANCE_NOTE = (
    "Derived from the performance comparison artifact of saved measurements, which remain the evidence for every "
    "value. A result holds for this workload and environment. It is neither a statement of statistical significance "
    "nor a ranking, and neither a conformance verdict nor a CI result."
)
_SYNTHETIC_SAMPLES_NOTE = (
    "**Synthetic evidence:** at least one measurement has invented values, so its results say nothing about a real "
    "implementation."
)
_NO_VALUE = "no value"
_NO_RANGE = "too few values"
_NOT_COMPARED = "not compared"
_ZERO_BASELINE = "the median of the baseline is 0"
_PERFORMANCE_RESULTS = {
    "unavailable": "a side has no complete values, which is not a value of zero",
    "incompatible": "the work, the conditions, or the methods differ, so nothing is compared",
    "inconclusive": "there are too few samples, or the central ranges overlap, so no difference is shown",
    "equal": "every sample of both sides has the same value",
    "improvement": "the central ranges are separate, and the candidate is on the better side",
    "regression": "the central ranges are separate, and the candidate is on the worse side",
}


def performance_view(document: dict[str, Any]) -> str:
    """Return the Markdown view of a valid performance comparison artifact."""
    metrics, sides = document["metrics"], ("baseline", "candidate")
    evidence = {item["evidence"] for side in sides for item in document[side]["measurements"]}
    note = _PERFORMANCE_NOTE + (f"\n\n{_SYNTHETIC_SAMPLES_NOTE}" if "synthetic" in evidence else "")
    lines = _Markdown("Probe performance comparison", note)

    lines.section("Result")
    lines.row(1, "schema", document["schema"])
    lines.row(1, "probe version", _text(document["probe"]["version"]))
    rows = [
        (
            side,
            *(_optional(document[side]["implementation"], item) for item in _IDENTITY),
            _text(document[side]["workload"]["name"]),
            document[side]["workload"]["digest"],
        )
        for side in sides
    ]
    lines.table(2, "sides", ("side", *_IDENTITY, "workload", "workload digest"), rows)
    rows = []
    for item in metrics:
        difference = item["difference"]
        shown = (
            4 * [_NOT_COMPARED]
            if difference is None
            else [
                difference["absolute"],
                *(_NO_RANGE if difference[member] is None else difference[member] for member in ("low", "high")),
                _null(_ZERO_BASELINE) if difference["relative_percent"] is None else difference["relative_percent"],
            ]
        )
        reasons = ", ".join(dict.fromkeys(reason["code"] for reason in item["reasons"])) or "[]"
        rows.append((item["quantity"], item["unit"], item["better"], item["result"], *shown, reasons))
    columns = ("quantity", "unit", "better", "result", "difference", "low", "high", "relative_percent", "reasons")
    lines.table(2, "candidate compared with the baseline", columns, rows)
    for result, meaning in _PERFORMANCE_RESULTS.items():
        if any(item["result"] == result for item in metrics):
            lines.row(2, result, meaning)
    rows = [
        (item["quantity"], item["unit"], side, *_samples(document[side], item[side]))
        for item in metrics
        for side in sides
    ]
    columns = ("quantity", "unit", "side", "median", "minimum", "maximum", "central low", "central high", "rank")
    lines.table(2, "samples", (*columns, "available", "samples", "missing", "evidence", "source"), rows)

    if any(item["reasons"] for item in metrics):
        lines.section("Exclusions and limitations")
        for item in metrics:
            if item["reasons"]:
                lines.row(1, item["quantity"], item["result"])
                _reasons(lines, 2, item["reasons"])
    for side in sides:
        lines.section(side.capitalize())
        _members(lines, 1, document[side])
    lines.section("Source members")
    for item in metrics:
        lines.row(1, item["quantity"], item["source"])
    return lines.text()


def _samples(side: dict[str, Any], summary: dict[str, Any] | None) -> tuple[str, ...]:
    """Show the samples of one quantity and the measurement with them. A missing value is never shown as a number."""
    if summary is None:
        return (*(6 * [_NO_VALUE]), "0", "0", "[]", "no measurement", "no measurement")
    central, measurement = summary["central_range"], side["measurements"][summary["measurement"]]
    return (
        *(_NO_VALUE if summary[name] is None else summary[name] for name in ("median", "minimum", "maximum")),
        *(_NO_RANGE if central is None else _word(central[name]) for name in ("low", "high", "rank")),
        _word(summary["available"]),
        _word(summary["samples"]),
        ", ".join(f"{reason}: {count}" for reason, count in summary["missing"].items()) or "[]",
        measurement["evidence"],
        f"measurement {summary['measurement']}, sha256 {measurement['sha256']}",
    )


def _reasons(lines: _Lines, depth: int, reasons: Sequence[dict[str, Any]]) -> None:
    for reason in reasons:
        lines.row(depth, reason["code"])
        lines.row(depth + 1, "location", _text(reason["location"], "it has none"))
        lines.row(depth + 1, "message", _text(reason["message"]))


def _members(lines: _Lines, depth: int, members: dict[str, Any]) -> None:
    """Show every member of a closed object of an artifact, with text as JSON."""
    for name, value in members.items():
        if isinstance(value, dict) and value:
            lines.row(depth, name)
            _members(lines, depth + 1, value)
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            for index, item in enumerate(value):
                lines.row(depth, f"{name} {index}")
                _members(lines, depth + 1, item)
        else:
            lines.row(depth, name, json_text(value))

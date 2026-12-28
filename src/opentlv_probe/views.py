# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Text and Markdown views of a valid saved report, and the text view of a preflight, for people.

`run_view` shows a whole report and `check_view` one check in every
session. A view has no evidence of its own: it shows recorded values, with
the member names of the report as labels, and depends on nothing but the
bytes of the report. `docs/report-reader.md` specifies the content and the
order. The layout is not a report format; programs must read the report.

Free text of the report is written as a JSON string. Only enumeration
values, numbers, Booleans, and the words `null` and `not recorded` have no
quotation marks, so no text of a report can imitate them.

Both formats come from the same functions, which write to `_Lines` or
`_Markdown`. Markdown puts every value in a code span, so that no text of a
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
_CONTROLS = ("handshake_timeout_ms", "response_timeout_ms", "exit_timeout_ms", "record_limit", "stderr_limit")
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

    def __init__(self, title: str) -> None:
        super().__init__(title)
        self.lines += [f"# {title}", "", "Derived from a saved report, which remains the evidence for every value."]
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
    for member in ("name", "version", "revision"):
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
    _selection(lines, document["selection"])
    _known_defects(lines, document)
    for number, implementation in enumerate(document["implementations"]):
        _session(lines, number, implementation)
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
    lines.row(2, "files", None if corpus["files"] else "[]")
    for file in corpus["files"]:
        lines.row(3, "path", _text(file["path"]))
        lines.row(3, "sha256", _text(file["sha256"], "the file could not be read"))
    lines.row(2, "defects", None if corpus["defects"] else "[]")
    for index, defect in enumerate(corpus["defects"]):
        lines.row(3, f"defect {index}")
        for member in ("path", "code", "message", "case_id"):
            lines.row(4, member, _optional(defect, member))


def _selection(lines: _Lines, selection: dict[str, Any]) -> None:
    lines.section("Selection")
    lines.row(1, "cases", _text(selection["cases"]))
    lines.row(1, "include_deprecated", _word(selection["include_deprecated"]))
    lines.row(1, "checks", _word(selection["checks"]))
    lines.row(1, "excluded", None if selection["excluded"] else "[]")
    for item in selection["excluded"]:
        lines.row(2, json_text(item["case_id"]), f"{item['reason']}, {json_text(item['detail'])}")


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


def _session(lines: _Lines, number: int, implementation: dict[str, Any]) -> None:
    session, command = implementation["session"], implementation["command"]
    lines.section(f"Session {number}")
    _identity(lines, 1, "adapter", implementation["adapter"])
    _identity(lines, 1, "implementation", implementation["implementation"])
    lines.row(1, "command")
    lines.row(2, "program", _text(command["program"]))
    lines.row(2, "arguments", _text(command["arguments"]))
    lines.row(2, "environment", command["environment"])
    lines.row(2, "working_directory", _text(command["working_directory"], "the working directory of Probe"))
    lines.row(1, "protocol")
    lines.row(2, "offered", _text(session["protocol"]["offered"]))
    lines.row(2, "selected", _text(session["protocol"]["selected"], _NO_HANDSHAKE))
    lines.row(2, "handshake", _text(implementation["handshake"], _NO_HANDSHAKE))
    lines.row(1, "containment", session["containment"])
    lines.row(1, "controls")
    for member in _CONTROLS:
        lines.row(2, member, _word(session["controls"][member]))
    lines.row(1, "status", session["status"])
    no_exit = "Probe terminated the adapter" if session["terminated"] else "the adapter did not start"
    lines.row(1, "exit_status", _text(session["exit_status"], no_exit))
    lines.row(1, "terminated", _word(session["terminated"]))
    lines.row(1, "counts")
    counts = implementation["counts"]
    for member in _COUNTS:
        lines.row(2, member, _optional(counts, member))

    outcomes = implementation.get("declarations")
    if outcomes is None:
        lines.row(1, "declarations", NOT_RECORDED)
    else:
        lines.row(1, "declarations", None if outcomes else "[]")
        for item in outcomes:
            lines.row(2, f"declaration {item['index']}", _outcome(item))

    _groups(lines, implementation)
    checks = implementation["checks"]
    if not checks:
        lines.row(1, "checks", "[]")
        return
    columns = {"reason_match": _NO_REASON_MATCH, "disposition": _NO_DISPOSITION}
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


def _groups(lines: _Lines, implementation: dict[str, Any]) -> None:
    """Show the counts of each combination of edition, rule set, and request, and those without a judged check."""
    header = [name for _, names in _COMBINATION for name in names]
    for member, counts in (("groups", _COUNTS), ("not_judged", ())):
        items = implementation.get(member)
        if not items:
            lines.row(1, member, NOT_RECORDED if items is None else "[]")
            continue
        rows = [
            (
                *(json_text(item[part][name]) for part, names in _COMBINATION for name in names),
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
        session = implementation["session"]
        lines.row(1, f"session {number}")
        lines.row(2, "detail", _text(session["detail"]))
        lines.row(2, "stderr")
        for member in ("size", "truncated", "text"):
            lines.row(3, member, _text(session["stderr"][member]))
    if not implementations:
        lines.row(1, "sessions", "[]")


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
        lines.section(f"Session {number}")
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
    lines.row(1, "request_id", _text(check["request_id"], "no request was sent"))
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

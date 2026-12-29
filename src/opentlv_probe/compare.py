# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline comparison of saved reports and its artifact.

`compare_peers` compares two or more valid reports without a direction, and
`compare_baseline` compares a named baseline with a candidate. Both return
the comparison artifact, whose schema is published with the package.
`comparison_error` checks an artifact, and `comparison_text` returns the
exact text to write. `docs/report-comparison.md` specifies all of them.

The reports are only read. A comparison runs no adapter, changes no verdict,
and uses no recorded path or command. Checks are matched by check ID and
definition digest, and only checks that every run judged can agree.

Everything that the artifact concludes follows from the records of the runs
that it contains. The same functions draw these conclusions when an artifact
is made and when it is checked.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from referencing import Registry

from .canonical import canonicalize
from .evaluation import Disposition, ReasonMatch, Verdict
from .reader import ReadStatus, SavedReport
from .reporting import GROUPED_REPORT_SCHEMA, package_version
from .schemas import shorten
from .session import SessionStatus
from .strictjson import JsonValue, parse

COMPARISON_SCHEMA = "urn:opentlv:probe:schema:comparison:1"
"""The schema identity of the comparison artifact."""

COMPARABLE_SCHEMAS = (GROUPED_REPORT_SCHEMA,)
"""The report versions whose comparison is specified, whatever else the reader accepts."""

_SCHEMA_FILE = files("opentlv_probe") / "comparison" / "schemas" / "comparison-1.schema.json"


class ComparisonResult(StrEnum):
    """What a comparison found. It is neither a conformance verdict nor a CI result."""

    NO_EVIDENCE = "no-evidence"
    DIFFERENT = "different"
    INCOMPLETE = "incomplete"
    EQUAL = "equal"


class ComparisonReason(StrEnum):
    """Everything that limits a comparison or differs, in the order of the artifact."""

    NO_SHARED_JUDGED_CHECKS = "no-shared-judged-checks"
    SESSION_INCOMPLETE = "session-incomplete"
    DEFINITION_CONFLICT = "definition-conflict"
    DEFINITION_CHANGED = "definition-changed"
    CHECK_MISSING = "check-missing"
    EXECUTION_ERROR = "execution-error"
    SUPPORT_DIFFERS = "support-differs"
    VERDICT_DIFFERS = "verdict-differs"
    OBSERVATION_DIFFERS = "observation-differs"
    REASON_MATCH_DIFFERS = "reason-match-differs"
    DISPOSITION_DIFFERS = "disposition-differs"
    CI_DIFFERS = "ci-differs"


_DIFFERENCES = frozenset(
    {
        ComparisonReason.SUPPORT_DIFFERS,
        ComparisonReason.VERDICT_DIFFERS,
        ComparisonReason.OBSERVATION_DIFFERS,
        ComparisonReason.REASON_MATCH_DIFFERS,
        ComparisonReason.DISPOSITION_DIFFERS,
        ComparisonReason.CI_DIFFERS,
    }
)
"""The reasons that show a difference. Every other reason limits the comparison."""


class Refusal(StrEnum):
    """Why reports cannot be compared."""

    INVALID = "invalid"
    UNSUPPORTED = "unsupported"
    SESSIONS = "several-sessions"
    COLLECTIONS = "different-collections"


class NotComparable(Exception):
    """The inputs cannot be compared, so there is no artifact.

    `index` is the position of the refused input as given.
    """

    def __init__(self, refusal: Refusal, index: int, message: str) -> None:
        super().__init__(message)
        self.refusal = refusal
        self.index = index


@dataclass(frozen=True, slots=True)
class ComparisonInput:
    """One saved report and its path as given, which the artifact only records."""

    path: str
    report: SavedReport


# Runs ------------------------------------------------------------------------


def _check_inputs(inputs: Sequence[ComparisonInput]) -> None:
    """Raise `NotComparable` for the first input that cannot be compared."""
    if len(inputs) < 2:
        raise ValueError("a comparison needs at least two reports")
    for index, item in enumerate(inputs):
        document = item.report.document
        if item.report.status is ReadStatus.INVALID:
            raise NotComparable(Refusal.INVALID, index, "the report is invalid")
        if document is None or document["schema"] not in COMPARABLE_SCHEMAS:
            raise NotComparable(Refusal.UNSUPPORTED, index, "the version of the report is not supported")
        sessions = len(document["implementations"])
        if sessions > 1:
            message = f"the report has {sessions} sessions, but its CI result must belong to one"
            raise NotComparable(Refusal.SESSIONS, index, message)
    first = _document(inputs[0])["corpus"]["collection"]
    semantics = None
    for index, item in enumerate(inputs):
        corpus = _document(item)["corpus"]
        if corpus["usable"]:
            current = {file["path"]: file["sha256"] for file in corpus["files"]
                       if file["path"] == "registry.json" or file["path"].startswith("schemas/")}
            if semantics is not None and current != semantics:
                raise NotComparable(Refusal.UNSUPPORTED, index, "incompatible registry or schemas")
            semantics = current
        collection = corpus["collection"]
        if collection != first:
            message = f"the report has the collection {collection}, but the first report has {first}"
            raise NotComparable(Refusal.COLLECTIONS, index, message)


def _document(item: ComparisonInput) -> dict[str, Any]:
    assert item.report.document is not None
    return item.report.document


def _session(document: dict[str, Any]) -> dict[str, Any] | None:
    sessions = document["implementations"]
    return sessions[0] if sessions else None


def _run(item: ComparisonInput) -> dict[str, Any]:
    """Return what the artifact records about a run, apart from its role and coverage."""
    document = _document(item)
    session = _session(document)
    reproduction, corpus = document["reproduction"], document["corpus"]
    # Version 1 has no such member. It means the same as null in version 3.
    known_defects = document.get("known_defects")
    return {
        "report": {"path": item.path, "schema": document["schema"], "sha256": item.report.sha256},
        "probe": document["probe"],
        "reproduction": {name: reproduction[name] for name in ("python", "platform", "dependencies")},
        "corpus": {
            name: corpus[name] for name in ("collection", "conformance_evidence", "usable", "snapshot", "files", "defects")
        },
        "selection": document["selection"],
        "adapter": None if session is None else session["adapter"],
        "implementation": None if session is None else session["implementation"],
        "session": None
        if session is None
        else {"status": session["session"]["status"], "controls": session["session"]["controls"]},
        # Unchanged: version 1 does not record known and unresolved, which is not 0.
        "counts": None if session is None else session["counts"],
        "known_defects_sha256": None if known_defects is None else known_defects["sha256"],
        "ci": document["ci"],
    }


def _peer_order(run: dict[str, Any]) -> tuple[Any, ...]:
    """Return the key that orders peers, so that the order of the inputs has no effect."""
    identity = run["implementation"]
    named: tuple[Any, ...] = (True,)
    if identity is not None:
        revision = identity.get("revision")
        named = (False, identity["name"], identity["version"], revision is not None, revision or "")
    return named, run["reproduction"]["platform"], run["report"]["sha256"], run["report"]["path"]


# Evidence --------------------------------------------------------------------

_DEFINITION = ("standard", "request", "requires", "expect")
"""The recorded members of a check that its digest covers. Only version 3 has `standard`."""


def _missing(document: dict[str, Any], check_id: str, digest: str) -> dict[str, Any]:
    """Return the state of a run without the check, with the first reason that its report shows."""
    case_id = check_id.split("/")[0]
    selection, session = document["selection"], _session(document)
    excluded = next((item["reason"] for item in selection["excluded"] if item["case_id"] == case_id), None)
    others = [check for check in (session["checks"] if session else ()) if check["case_id"] == case_id]
    if not document["corpus"]["usable"]:
        reason = "collection-unusable"
    elif excluded is not None:
        reason = "case-excluded"
    elif selection["cases"] and case_id not in selection["cases"]:
        reason = "case-not-named"
    elif others:
        reason = "assertion-left-out" if others[0]["digest"] == digest else "case-changed"
    else:
        reason = "not-recorded"
    return {
        "state": "missing",
        "reason": reason,
        "exclusion": excluded if reason == "case-excluded" else None,
    }


def _present(index: int, check: dict[str, Any]) -> dict[str, Any]:
    """Return the record of a check that a run has, always with a copy of its observation."""
    response = check["response"] or {}
    record = {
        "state": "present",
        "pointer": f"/implementations/0/checks/{index}",
        "lifecycle": check["state"],
        "execution": check["execution"]["status"],
        "verdict": check["verdict"],
        "reason_match": check["reason_match"],
        "disposition": check["disposition"],
    }
    if check["verdict"] == Verdict.UNSUPPORTED:
        # Without a response, Probe decided it from the handshake, and there is no cause.
        record["unsupported"] = {
            "cause": response.get("cause"),
            "limit": response.get("limit"),
            "undeclared_limit": check["undeclared_limit"],
            "support_conflict": check["support_conflict"],
        }
    if Verdict(check["verdict"]).judged:
        record["observation"] = response["observation"]
    return record


def _conflicts(checks: Sequence[dict[str, Any]]) -> list[str]:
    """Return the definition members that differ although the digests are equal."""
    return [
        name
        for name in _DEFINITION
        if len({canonicalize(check[name]) for check in checks if name in check}) > 1
    ]


def _entries(documents: Sequence[dict[str, Any]], baseline: bool) -> list[dict[str, Any]]:
    runs: list[dict[str, tuple[int, dict[str, Any]]]] = []
    for document in documents:
        session = _session(document)
        checks = session["checks"] if session is not None else []
        runs.append({check["check_id"]: (index, check) for index, check in enumerate(checks)})
    entries = []
    for check_id, digest in sorted({(name, check["digest"]) for run in runs for name, (_, check) in run.items()}):
        records, present = [], []
        for document, run in zip(documents, runs, strict=True):
            index, check = run.get(check_id, (0, None))
            if check is None:
                records.append(_missing(document, check_id, digest))
            elif check["digest"] != digest:
                records.append({"state": "other-definition"})
            else:
                records.append(_present(index, check))
                present.append(check)
        entries.append(_entry(check_id, digest, _conflicts(present), records, baseline))
    return entries


# Conclusions -----------------------------------------------------------------

_SUPPORT = {
    Verdict.PASS: "supported",
    Verdict.FAIL: "supported",
    Verdict.UNSUPPORTED: "unsupported",
    Verdict.NOT_APPLICABLE: "not-applicable",
    Verdict.ERROR: "undetermined",
}

_SPECIFICITY = (ReasonMatch.UNAVAILABLE, ReasonMatch.ANCESTOR, ReasonMatch.EXACT)
"""The reason matches from the least to the most specific. `mismatch` has no place among them."""

_MATCHING_REASONS = {
    "definition-conflict": ComparisonReason.DEFINITION_CONFLICT,
    "definition-changed": ComparisonReason.DEFINITION_CHANGED,
    "partial": ComparisonReason.CHECK_MISSING,
}


def _entry(
    check_id: str, digest: str, conflicts: list[str], runs: list[dict[str, Any]], baseline: bool
) -> dict[str, Any]:
    """Return an entry with everything that follows from the records of its runs.

    Observations are kept only where the runs made different ones. Records
    without observations therefore stand for equal ones.
    """
    states = [run["state"] for run in runs]
    if conflicts:
        matching = "definition-conflict"
    elif all(state == "present" for state in states):
        matching = "common"
    else:
        matching = "definition-changed" if "other-definition" in states else "partial"

    support = shared = None
    if matching == "common":
        found = {_SUPPORT[run["verdict"]] for run in runs}
        if len(found - {"undetermined"}) > 1:
            support = "different"
        else:
            support = "undetermined" if "undetermined" in found else "same"
        if found == {"supported"}:
            shared = _shared(runs)
    if shared is None or shared["observation"] == "identical":
        runs = [{name: value for name, value in run.items() if name != "observation"} for run in runs]
    entry = {
        "check_id": check_id,
        "digest": digest,
        "matching": matching,
        "conflicts": conflicts,
        "support": support,
        "shared": shared,
    }
    if baseline:
        entry["change"] = _change(matching, runs, shared)
    return entry | {"runs": runs}


def _same(values: Sequence[Any]) -> str | None:
    """Return whether values are equal, or `None` when a run has none."""
    if None in values:
        return None
    return "same" if len(set(values)) == 1 else "different"


def _shared(runs: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Compare the evidence of a check that every run judged."""
    verdicts = {run["verdict"] for run in runs}
    observations = [run.get("observation") for run in runs]
    groups: dict[str, list[int]] = {}
    for index, item in enumerate(observations):
        groups.setdefault(canonicalize(item), []).append(index)
    if len(groups) == 1:
        observation = "identical"
    elif all(item is not None and item["outcome"] == "reject" for item in observations):
        observation = "reason-only"
    else:
        observation = "different"
    return {
        "verdict": "mixed" if len(verdicts) > 1 else f"all-{verdicts.pop()}",
        "observation": observation,
        "reason_match": _same([run["reason_match"] for run in runs]),
        "disposition": _same([run["disposition"] for run in runs]),
        "groups": list(groups.values()),
    }


def _change(matching: str, runs: Sequence[dict[str, Any]], shared: dict[str, Any] | None) -> dict[str, Any]:
    """Return the changes from the baseline, which is the first run, to the candidate."""
    change = {"change": "incomparable", "cause": None, "reason_match": None, "disposition": None}
    if matching != "common":
        return change | {"cause": _MATCHING_REASONS[matching].value}
    before, after = runs
    if Verdict.ERROR in (before["verdict"], after["verdict"]):
        return change | {"cause": ComparisonReason.EXECUTION_ERROR.value}
    old, new = _SUPPORT[before["verdict"]], _SUPPORT[after["verdict"]]
    if shared is None:
        if old == new:
            change["change"] = "not-judged"
        elif old == "supported":
            change["change"] = "support-lost"
        else:
            change["change"] = "support-gained" if new == "supported" else "support-changed"
        return change
    if before["verdict"] == after["verdict"]:
        change["change"] = "unchanged"
    else:
        change["change"] = "regression" if after["verdict"] == Verdict.FAIL else "improvement"
    if shared["reason_match"] == "different":
        matches = before["reason_match"], after["reason_match"]
        if ReasonMatch.MISMATCH in matches:
            change["reason_match"] = "changed"
        else:
            first, second = map(_SPECIFICITY.index, matches)
            change["reason_match"] = "more-specific" if second > first else "less-specific"
    if shared["disposition"] == "different":
        known = after["disposition"] == Disposition.KNOWN
        change["disposition"] = "now-known" if known else "no-longer-known"
    return change


def _coverage(index: int, entries: Sequence[dict[str, Any]]) -> dict[str, int]:
    """Divide the checks of one run."""
    own = [entry for entry in entries if entry["runs"][index]["state"] == "present"]
    judged = [entry for entry in own if Verdict(entry["runs"][index]["verdict"]).judged]
    matching = Counter(entry["matching"] for entry in own)
    shared = sum(entry["shared"] is not None for entry in judged)
    common = sum(entry["matching"] == "common" for entry in judged)
    return {
        "selected": len(own),
        "common": matching["common"],
        "definition_changed": matching["definition-changed"],
        "definition_conflict": matching["definition-conflict"],
        "partial": matching["partial"],
        "judged": len(judged),
        "shared_judged": shared,
        "judged_not_by_all": common - shared,
        "judged_not_common": len(judged) - common,
    }


_TOTALS = {
    "matching": ("common", "definition-changed", "definition-conflict", "partial"),
    "support": ("same", "different", "undetermined"),
    "verdict": ("all-pass", "all-fail", "mixed"),
    "observation": ("identical", "reason-only", "different"),
    "reason_match": ("same", "different"),
    "disposition": ("same", "different"),
}
_CHANGE_TOTALS = {
    "change": (
        "regression",
        "improvement",
        "unchanged",
        "support-lost",
        "support-gained",
        "support-changed",
        "not-judged",
        "incomparable",
    ),
    "reason_match": ("more-specific", "less-specific", "changed"),
    "disposition": ("now-known", "no-longer-known"),
}


def _count(values: Sequence[str | None], names: Sequence[str]) -> dict[str, int]:
    found = Counter(values)
    return {name.replace("-", "_"): found[name] for name in names}


def _totals(entries: Sequence[dict[str, Any]], baseline: bool) -> dict[str, Any]:
    """Count the entries with each value. The compared values count only shared judged checks."""
    shared = [entry["shared"] for entry in entries if entry["shared"] is not None]
    totals: dict[str, Any] = {"entries": len(entries), "shared_judged": len(shared)}
    for name, values in _TOTALS.items():
        items = entries if name in ("matching", "support") else shared
        totals[name] = _count([item[name] for item in items], values)
    if baseline:
        totals["changes"] = {
            name: _count([entry["change"][name] for entry in entries], values)
            for name, values in _CHANGE_TOTALS.items()
        }
    return totals


def _result(runs: Sequence[dict[str, Any]], entries: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Return the result with every reason that applies."""
    shared = [entry["shared"] for entry in entries if entry["shared"] is not None]
    found = {_MATCHING_REASONS[entry["matching"]] for entry in entries if entry["matching"] != "common"}
    conditions = {
        ComparisonReason.NO_SHARED_JUDGED_CHECKS: not shared,
        ComparisonReason.SESSION_INCOMPLETE: any(
            run["session"] is None or run["session"]["status"] != SessionStatus.COMPLETED for run in runs
        ),
        ComparisonReason.EXECUTION_ERROR: any(
            run.get("verdict") == Verdict.ERROR for entry in entries for run in entry["runs"]
        ),
        ComparisonReason.SUPPORT_DIFFERS: any(entry["support"] == "different" for entry in entries),
        ComparisonReason.VERDICT_DIFFERS: any(item["verdict"] == "mixed" for item in shared),
        ComparisonReason.OBSERVATION_DIFFERS: any(item["observation"] != "identical" for item in shared),
        ComparisonReason.REASON_MATCH_DIFFERS: any(item["reason_match"] == "different" for item in shared),
        ComparisonReason.DISPOSITION_DIFFERS: any(item["disposition"] == "different" for item in shared),
        ComparisonReason.CI_DIFFERS: len({(run["ci"]["result"], *run["ci"]["reasons"]) for run in runs}) > 1,
    }
    found |= {reason for reason, applies in conditions.items() if applies}
    if not shared:
        result = ComparisonResult.NO_EVIDENCE
    elif found & _DIFFERENCES:
        result = ComparisonResult.DIFFERENT
    else:
        result = ComparisonResult.INCOMPLETE if found else ComparisonResult.EQUAL
    return {"result": result.value, "reasons": [reason.value for reason in ComparisonReason if reason in found]}


# Comparison ------------------------------------------------------------------


def compare_peers(inputs: Sequence[ComparisonInput]) -> dict[str, Any]:
    """Compare two or more reports without a direction and return the artifact.

    The order of the inputs has no effect. Raises `NotComparable` when the
    reports cannot be compared, and `ValueError` for fewer than two.
    """
    _check_inputs(inputs)
    return _compare(sorted(inputs, key=lambda item: _peer_order(_run(item))), baseline=False)


def compare_baseline(baseline: ComparisonInput, candidate: ComparisonInput) -> dict[str, Any]:
    """Compare a candidate with a baseline and return the artifact.

    Raises `NotComparable` when the reports cannot be compared.
    """
    _check_inputs((baseline, candidate))
    return _compare((baseline, candidate), baseline=True)


def _compare(inputs: Sequence[ComparisonInput], baseline: bool) -> dict[str, Any]:
    entries = _entries([_document(item) for item in inputs], baseline)
    runs = [_run(item) | {"coverage": _coverage(index, entries)} for index, item in enumerate(inputs)]
    if baseline:
        runs = [{"role": role} | run for role, run in zip(("baseline", "candidate"), runs, strict=True)]
    return {
        "schema": COMPARISON_SCHEMA,
        "probe": {"name": "opentlv-probe", "version": package_version("opentlv-probe")},
        "mode": "baseline" if baseline else "peer",
        "result": _result(runs, entries),
        "totals": _totals(entries, baseline),
        "runs": runs,
        "entries": entries,
    }


# Validation ------------------------------------------------------------------


@lru_cache(maxsize=None)
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(_SCHEMA_FILE.read_text(encoding="utf-8")), registry=Registry())


def comparison_error(document: JsonValue) -> str | None:
    """Return a violation of the contract of the comparison artifact, or `None`.

    After the published schema, this checks what a schema cannot express:
    the order of runs and entries, and that every conclusion, count, and
    reason follows from the recorded runs.
    """
    error = best_match(_validator().iter_errors(document))
    if error is not None:
        pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
        return f"{pointer}: {shorten(error.message)}"
    assert isinstance(document, dict)
    return _contradiction(document)


def _contradiction(document: dict[str, Any]) -> str | None:
    baseline = document["mode"] == "baseline"
    runs, entries = document["runs"], document["entries"]
    if len({run["corpus"]["collection"] for run in runs}) > 1:
        return "/runs: the runs have different collections"
    if not baseline and runs != sorted(runs, key=_peer_order):
        return "/runs: the peers are not in their order"
    keys = [(entry["check_id"], entry["digest"]) for entry in entries]
    if keys != sorted(set(keys)):
        return "/entries: the entries are not in ascending order"
    if any(len(entry["runs"]) != len(runs) for entry in entries):
        return "/entries: an entry does not have one record for each run"

    checks = [
        {entry["check_id"] for entry in entries if entry["runs"][index]["state"] == "present"}
        for index in range(len(runs))
    ]
    for number, entry in enumerate(entries):
        path = f"/entries/{number}"
        for index, record in enumerate(entry["runs"]):
            if record["state"] != "present" and (record["state"] == "missing") == (entry["check_id"] in checks[index]):
                return f"{path}/runs/{index}/state: contradicts the other entries of the check"
        if len({"observation" in record for record in entry["runs"]}) > 1:
            return f"{path}/runs: only some runs have an observation"
        derived = _entry(entry["check_id"], entry["digest"], entry["conflicts"], entry["runs"], baseline)
        message = _first_difference(derived, entry, path)
        if message is not None:
            return message
        for group in entry["shared"]["groups"] if entry["shared"] is not None else ():
            if len({(entry["runs"][i]["verdict"], entry["runs"][i]["reason_match"]) for i in group}) > 1:
                return f"{path}/shared/groups: equal observations have different evaluations"

    for index, run in enumerate(runs):
        coverage = _coverage(index, entries)
        message = _first_difference(coverage, run["coverage"], f"/runs/{index}/coverage")
        if message is not None:
            return message
        verdicts = Counter(entry["runs"][index].get("verdict") for entry in entries)
        required = {"selected": coverage["selected"], "judged": coverage["judged"]}
        required |= {verdict.replace("-", "_"): verdicts[verdict] for verdict in Verdict}
        for name, number in required.items():
            if (run["counts"] or {}).get(name, 0) != number:
                return f"/runs/{index}/counts: {name} is not {number}, which the entries give"
    return _first_difference(_totals(entries, baseline), document["totals"], "/totals") or _first_difference(
        _result(runs, entries), document["result"], "/result"
    )


def _first_difference(derived: Any, recorded: Any, path: str) -> str | None:
    """Return the first recorded value that is not the derived one."""
    if isinstance(derived, dict) and isinstance(recorded, dict) and derived.keys() == recorded.keys():
        for name in derived:
            message = _first_difference(derived[name], recorded[name], f"{path}/{name}")
            if message is not None:
                return message
        return None
    return None if derived == recorded else f"{path}: contradicts the records of the runs"


def comparison_text(document: dict[str, Any]) -> str:
    """Return the text of an artifact, which ends with a line feed.

    The text has the same bytes on every platform when it is written as
    UTF-8. Raises `ValueError` when the artifact is invalid, for example
    because a path cannot be written as strict JSON.
    """
    text = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    error = comparison_error(parse(text.encode("utf-8")))
    if error is not None:
        raise ValueError(f"the comparison is invalid: {error}")
    return text

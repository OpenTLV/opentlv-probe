# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The command `replay` and the replay record, as `docs/replay.md` specifies them.

The source reports come from the reference runs with the stub adapter. A
replay starts the same stub again, with changed answers or another mode
where a test needs another outcome.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import subprocess
import unittest
import unittest.mock
from importlib.resources import files
from pathlib import Path
from typing import Any

from helpers import CONFORMANCE_LOG, INSTALLED_CLI, REGISTRY
from jsonschema import Draft202012Validator
from reference_runs import (
    ANSWERS,
    EMPTY,
    MISMATCHES,
    OTHER_ELEMENT,
    PYTHON,
    REJECT,
    SCENARIOS,
    STUB,
    Scenario,
    case_id,
    check_id,
    load_baseline,
)
from test_provenance import CASE_2, RUNS, ProvenanceTestCase, encode

from opentlv_probe import (
    AdapterCommand,
    SelectionPolicy,
    build_report,
    execute,
    load_known_defects,
    load_snapshot,
    select,
)
from opentlv_probe.cli import main
from opentlv_probe.reader import read_report
from opentlv_probe.replay import REPLAY_SCHEMA, record_error

SOURCES: dict[str, Scenario] = RUNS | {
    scenario.name: scenario
    for scenario in SCENARIOS
    if scenario.name in ("bad-request", "exit-failed-after-mismatch", "handshake-failed", "unsupported-responses")
}
# The stub answers the first request and reports every later one as unsupported.
SOURCES["session-state"] = Scenario("session-state", 1, ("support-conflict",), mode="unsupported", cases=(1, 2), after=1)
FIRST, SEQUENCE, SECOND = check_id(1, "first"), check_id(1, "sequence"), check_id(2)


class ReplayTestCase(ProvenanceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.fresh = self.directory / "fresh.json"
        self.record = self.directory / "record.json"
        self.input = self.directory / "stdin.jsonl"

    def path(self, name: str) -> str:
        return str(self.work(name) / "report.json")

    def adapter(
        self,
        name: str,
        mode: str | None = None,
        *,
        after: int | None = None,
        answers: dict[str, dict[str, Any]] | None = None,
        identity: dict[str, Any] | None = None,
    ) -> list[str]:
        """Return the adapter command of a source run, with whole responses in `answers` and other changes."""
        scenario, work = SOURCES[name], self.work(name)
        responses = json.loads((work / "responses.json").read_bytes())
        for check, response in (answers or {}).items():
            subject = self.capture.subject(check)
            responses = [item for item in responses if item["subject"] != subject]
            responses.append({"subject": subject, "response": response})
        handshake = json.loads((work / "handshake.json").read_bytes())
        handshake["implementation"].update(identity or {})
        parameters = {
            "handshake": self.capture.write(self.directory / "handshake.json", handshake),
            "responses": self.capture.write(self.directory / "responses.json", responses),
            "record": self.input,
            "after": scenario.after if after is None else after,
        }
        return [PYTHON, "-I", str(STUB), mode or scenario.mode, *(f"{key}={value}" for key, value in parameters.items())]

    def arguments(self, source: str, *options: str, corpus: Path | None = None) -> list[str]:
        root = str(corpus or self.capture.snapshot.root)
        outputs = ["--report", str(self.fresh), "--record", str(self.record)]
        return ["replay", source, "--corpus", root, *outputs, *options]

    def call(self, *arguments: str, out: io.StringIO | None = None) -> tuple[int, str]:
        err = io.StringIO()
        with unittest.mock.patch("sys.stderr", err):
            return main(list(arguments), out or io.StringIO(), err), err.getvalue()

    def options(self, name: str) -> list[str]:
        path = self.work(name) / "known-defects.json"
        return ["--known-defects", str(path)] if path.exists() else []

    def replay(
        self, name: str, *options: str, adapter: list[str] | None = None, corpus: Path | None = None
    ) -> tuple[int, dict[str, Any], str]:
        """Replay a source run, check both outputs, and return the exit code, the record, and standard error."""
        for path in (self.fresh, self.record, self.input):
            path.unlink(missing_ok=True)
        source = Path(self.path(name))
        before = source.stat().st_mtime_ns
        arguments = self.arguments(str(source), *self.options(name), *options, corpus=corpus)
        code, err = self.call(*arguments, "--", *(adapter or self.adapter(name)))
        self.assertEqual((source.read_bytes(), source.stat().st_mtime_ns), (self.data[name], before))
        record = json.loads(self.record.read_bytes())
        self.assertIsNone(record_error(record))
        self.assertEqual(record["result"]["exit_code"], code)
        self.assertEqual(
            record["source"],
            {
                "path": str(source),
                "schema": self.document(name)["schema"],
                "sha256": hashlib.sha256(self.data[name]).hexdigest(),
            },
        )
        if record["fresh"] is None:
            self.assertFalse(self.fresh.exists())
            self.assertFalse(self.input.exists())
        else:
            data = self.fresh.read_bytes()
            self.assertEqual(read_report(data).diagnostics, ())
            self.assertEqual(
                record["fresh"],
                {"path": str(self.fresh), "schema": record["source"]["schema"], "sha256": hashlib.sha256(data).hexdigest()},
            )
        return code, record, err

    def report(self) -> dict[str, Any]:
        return json.loads(self.fresh.read_bytes())

    def outcome(self, record: dict[str, Any]) -> tuple[str, list[str]]:
        return record["result"]["result"], record["result"]["reasons"]

    def comparisons(self, record: dict[str, Any]) -> dict[str, tuple[str, list[str], bool]]:
        """Return each check that is not simply reproduced."""
        found = {
            item["check_id"]: (item["comparison"], item["changes"], item["diagnostics_differ"])
            for item in record["checks"]
        }
        return {check: value for check, value in found.items() if value != ("reproduced", [], False)}

    def states(self, record: dict[str, Any]) -> dict[tuple[str, str], str]:
        return {(item["stage"], item["name"]): item["state"] for item in record["items"] if item["check_id"] is None}


def setUpModule() -> None:
    unittest.addModuleCleanup(ReplayTestCase.doClassCleanups)
    ReplayTestCase.prepare(SOURCES)


class FullReplayTest(ReplayTestCase):
    def test_every_report_version_is_reproduced(self) -> None:
        for name, ci in (
            ("success-v1", 0), ("mismatch-v1", 3), ("success-v3", 0), ("known-defects-v2", 0), ("known-defects-v3", 0),
        ):
            with self.subTest(name):
                code, record, err = self.replay(name)
                self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])))
                self.assertEqual(self.comparisons(record), {})
                self.assertEqual(record["scope"], {"replay": "full", "check": None})
                self.assertEqual({item["state"] for item in record["items"] if item["required"]}, {"verified"})
                # The adapter gets the same requests in the same order.
                self.assertEqual(self.input.read_bytes(), (self.work(name) / "stdin.jsonl").read_bytes())
                source, fresh = self.document(name), self.report()
                self.assertEqual(fresh["ci"]["exit_code"], ci)
                self.assertIn(f"\nCI result: {source['ci']['result']} (exit code {ci}); ", err)
                self.assertTrue(err.endswith("\nreplay result: reproduced (exit code 0); reasons: none\n"))
                self.assertEqual(fresh["reproduction"]["command"][:2], ["opentlv-probe", "replay"])
                for document in (source, fresh):
                    del document["reproduction"], document["implementations"][0]["command"]
                self.assertEqual(fresh, source)

    def test_a_known_mismatch_keeps_its_verdict(self) -> None:
        code, _, _ = self.replay("known-defects-v2")
        checks = {check["check_id"]: check for check in self.report()["implementations"][0]["checks"]}
        self.assertEqual(code, 0)
        for name in MISMATCHES:
            self.assertEqual((checks[name]["verdict"], checks[name]["disposition"]), ("fail", "known"))

    def test_a_replay_is_repeatable(self) -> None:
        adapter = self.adapter("mismatch-v1")
        self.replay("mismatch-v1", adapter=adapter)
        first = self.fresh.read_bytes(), self.record.read_bytes()
        self.replay("mismatch-v1", adapter=adapter)
        self.assertEqual((self.fresh.read_bytes(), self.record.read_bytes()), first)


class FocusedReplayTest(ReplayTestCase):
    def test_every_report_version_is_reproduced(self) -> None:
        for name in ("mismatch-v1", "known-defects-v2", "success-v3", "known-defects-v3"):
            with self.subTest(name):
                code, record, _ = self.replay(name, "--check", SECOND)
                self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])))
                checks = self.document(name)["implementations"][0]["checks"]
                (source,) = [check for check in checks if check["check_id"] == SECOND]
                (fresh,) = self.report()["implementations"][0]["checks"]
                # Only the opaque request ID depends on the scope.
                for check in (source, fresh):
                    del check["request_id"], check["response"]["id"]
                self.assertEqual(fresh, source)

    def test_one_of_two_assertions(self) -> None:
        code, record, _ = self.replay("known-defects-v2", "--check", FIRST)
        self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])))
        digest = self.capture.snapshot.digest(f"demo/cases/{case_id(1)}.json")
        self.assertEqual(record["scope"], {"replay": "focused", "check": {"check_id": FIRST, "digest": digest}})
        self.assertEqual([check["check_id"] for check in record["checks"]], [FIRST])
        report = self.report()
        selection = {"cases": [case_id(1)], "include_deprecated": False, "checks": 1, "excluded": []}
        self.assertEqual(report["selection"], selection)
        (implementation,) = report["implementations"]
        # Declarations of other checks are never stale and never miss evidence.
        self.assertEqual(
            [item["outcome"] for item in implementation["declarations"]], ["matched", *["out-of-scope"] * 3]
        )
        self.assertEqual(report["known_defects"], self.document("known-defects-v2")["known_defects"])
        self.assertEqual([check["verdict"] for check in implementation["checks"]], ["fail"])
        self.assertEqual(report["ci"], {"result": "success", "exit_code": 0, "reasons": []})
        # The hello record and one request.
        self.assertEqual(len(self.input.read_bytes().splitlines()), 2)

    def test_an_unsupported_check(self) -> None:
        code, record, err = self.replay("success-v1", "--check", check_id(9))
        self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])))
        self.assertEqual(self.report()["ci"]["reasons"], ["no-judged-checks"])
        self.assertIn("\nCI result: failure (exit code 1); reasons: no-judged-checks\n", err)

    def test_a_check_that_depended_on_the_session(self) -> None:
        code, record, _ = self.replay("crash-after-mismatch-v1", "--check", SEQUENCE)
        self.assertEqual((code, self.outcome(record)), (3, ("changed", ["check-changed"])))
        self.assertEqual(record["sessions"], {"source": "terminated", "fresh": "completed"})

    def test_a_failed_source_session_is_not_compared(self) -> None:
        code, record, _ = self.replay("crash-after-mismatch-v1", "--check", FIRST)
        self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])))

    def test_a_deprecated_check_of_a_source_that_included_it(self) -> None:
        corpus = self.corpus()
        corpus.append_event(
            CONFORMANCE_LOG, event="deprecate", case=case_id(2), digest=corpus.digest(CASE_2), reason="retired"
        )
        source = self.directory / "source.json"
        adapter = self.adapter("success-v1")
        run = ["run", "--corpus", str(corpus.root), "--case", case_id(2), "--include-deprecated"]
        self.assertEqual(self.call(*run, "--report", str(source), "--", *adapter)[0], 0)
        code, err = self.call(*self.arguments(str(source), "--check", SECOND, corpus=corpus.root), "--", *adapter)
        self.assertEqual(code, 0, err)
        self.assertTrue(self.report()["selection"]["include_deprecated"])


class ComparisonTest(ReplayTestCase):
    def completed(self, observation: dict[str, Any], **diagnostics: str) -> dict[str, Any]:
        return {"status": "completed", "observation": observation, **diagnostics}

    def test_changes_of_a_check(self) -> None:
        for what, check, response, comparison, code, reasons in (
            ("a wrong result", SECOND, self.completed(OTHER_ELEMENT),
             ("changed", ["response", "verdict"], False), 3, ["check-changed"]),
            ("another reason with the same verdict", check_id(3), self.completed({**REJECT, "reason": "truncated"}),
             ("changed", ["response", "reason_match"], False), 3, ["check-changed"]),
            ("a limit", SECOND, {"status": "unsupported", "cause": "limit", "limit": "value-length"},
             ("changed", ["status", "response", "verdict"], False), 3, ["check-changed"]),
            ("only diagnostics", SECOND, self.completed(ANSWERS[SECOND], detail="slow", native_code="E1"),
             ("reproduced", [], True), 0, []),
            ("a refused request", SECOND, {"status": "bad-request", "detail": "no"},
             ("execution-failed", [], True), 1, ["execution-failed"]),
        ):
            with self.subTest(what):
                found, record, err = self.replay("success-v1", adapter=self.adapter("success-v1", answers={check: response}))
                self.assertEqual((found, record["result"]["reasons"]), (code, reasons))
                self.assertEqual(self.comparisons(record), {check: comparison})
                self.assertIn(f"\ncheck: {check}: {comparison[0]}", err)
                self.assertEqual("; the diagnostics differ\n" in err, comparison[2])

    def test_another_wrong_result_of_a_known_mismatch(self) -> None:
        # The verdict stays fail, but the observation is not the declared one.
        adapter = self.adapter("known-defects-v2", answers={SECOND: self.completed(EMPTY)})
        code, record, _ = self.replay("known-defects-v2", adapter=adapter)
        self.assertEqual((code, self.outcome(record)), (3, ("changed", ["check-changed"])))
        self.assertEqual(self.comparisons(record), {SECOND: ("changed", ["response"], False)})
        self.assertEqual(self.report()["ci"]["reasons"], ["stale-declaration", "unresolved-mismatch"])

    def test_another_identity(self) -> None:
        for check in ((), ("--check", SECOND)):
            code, record, err = self.replay(
                "mismatch-v1", *check, adapter=self.adapter("mismatch-v1", identity={"version": "1"})
            )
            self.assertEqual((code, self.outcome(record)), (1, ("unverified", ["identity-changed"])))
            self.assertEqual(self.states(record)["handshake", "implementation-identity"], "changed")
            self.assertEqual(self.states(record)["handshake", "adapter-identity"], "verified")
            self.assertIn("evidence: handshake: implementation-identity: changed: ", err)

    def test_unverified_precedes_changed_and_keeps_every_reason(self) -> None:
        adapter = self.adapter("success-v1", identity={"revision": "a"}, answers={SECOND: self.completed(EMPTY)})
        code, record, _ = self.replay("success-v1", adapter=adapter)
        self.assertEqual((code, self.outcome(record)), (1, ("unverified", ["identity-changed", "check-changed"])))


class FailureTest(ReplayTestCase):
    def test_repeated_failures_are_not_reproduced(self) -> None:
        for name, reasons, failed in (
            ("bad-request", ["failure-repeated"], {SECOND: "failure-repeated"}),
            ("exit-failed-after-mismatch", ["failure-repeated"], {}),
            ("handshake-failed", ["evidence-unavailable", "failure-repeated"], {SECOND: "not-comparable"}),
            (
                "crash-after-mismatch-v1",
                ["evidence-unavailable", "failure-repeated"],
                {SEQUENCE: "failure-repeated", SECOND: "not-comparable", check_id(3): "not-comparable"},
            ),
        ):
            with self.subTest(name):
                code, record, _ = self.replay(name)
                self.assertEqual((code, self.outcome(record)), (1, ("unverified", reasons)))
                self.assertEqual({check: value[0] for check, value in self.comparisons(record).items()}, failed)

    def test_a_new_failure(self) -> None:
        for what, adapter in (
            ("crash", self.adapter("success-v1", "crash", after=1)),
            ("exit", self.adapter("success-v1", "exit-nonzero", after=99)),
            ("start", [str(self.directory / "missing-adapter")]),
        ):
            with self.subTest(what):
                code, record, _ = self.replay("success-v1", adapter=adapter)
                self.assertEqual((code, self.outcome(record)), (1, ("unverified", ["execution-failed"])))
                if what == "start":
                    self.assertEqual(self.states(record)["handshake", "adapter-identity"], "unchecked")

    def test_a_session_that_no_longer_fails(self) -> None:
        name = "exit-failed-after-mismatch"
        adapter = self.adapter(name, "scripted")
        code, record, _ = self.replay(name, adapter=adapter)
        self.assertEqual((code, self.outcome(record)), (3, ("changed", ["session-changed"])))
        code, record, _ = self.replay(name, "--check", SECOND, adapter=adapter)
        self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])))

    def test_snapshot_files_that_change_during_the_run(self) -> None:
        corpus = self.corpus()
        for change, reason, state in (
            (lambda path: path.write_bytes(path.read_bytes() + b"\n"), "input-changed", "changed"),
            (lambda path: path.unlink(), "input-missing", "missing"),
        ):
            data = corpus.path(REGISTRY).read_bytes()

            def run(*arguments: Any) -> Any:
                session = execute(*arguments)
                change(corpus.path(REGISTRY))
                return session

            with self.subTest(reason), unittest.mock.patch("opentlv_probe.replay.execute", run):
                code, record, _ = self.replay("success-v1", corpus=corpus.root)
                self.assertEqual((code, self.outcome(record)), (1, ("unverified", [reason])))
                states = self.states(record)
                self.assertEqual(states["preflight", "registry-file"], "verified")
                self.assertEqual(states["after-run", "registry-file"], state)
                self.assertEqual(states["after-run", "lifecycle-file"], "verified")
            corpus.write_bytes(REGISTRY, data)


class RefusedReplayTest(ReplayTestCase):
    def test_no_adapter_starts(self) -> None:
        corpus = self.corpus()
        corpus.append_event(
            CONFORMANCE_LOG, event="invalidate", case=case_id(2), digest=corpus.digest(CASE_2), reason="incorrect"
        )
        for name, options, root, reasons in (
            ("mismatch-v1", (), corpus.root, ["input-changed", "check-ineligible"]),
            ("mismatch-v1", ("--check", SECOND), corpus.root, ["input-changed", "check-ineligible"]),
            ("empty-selection", (), None, ["source-not-replayable"]),
            ("unusable-collection", (), None, ["source-not-replayable"]),
            ("success-v1", ("--known-defects", str(self.work("known-defects-v2") / "known-defects.json")), None,
             ["input-changed"]),
        ):
            # `replay` checks that neither an adapter ran nor a fresh report exists.
            with self.subTest(name, options=options):
                code, record, err = self.replay(name, *options, corpus=root)
                self.assertEqual((code, self.outcome(record)), (1, ("unverified", reasons)))
                self.assertIsNone(record["fresh"])
                self.assertEqual({check["comparison"] for check in record["checks"]} - {None}, set())
                self.assertIn("CI result: none, because the replay was refused", err)

    def test_a_missing_known_defect_document(self) -> None:
        arguments = self.arguments(self.path("known-defects-v2"), "--check", SEQUENCE)
        code, err = self.call(*arguments, "--", *self.adapter("known-defects-v2"))
        self.assertEqual(code, 1)
        self.assertIn("evidence: preflight: known-defects: missing: ", err)
        self.assertFalse(self.fresh.exists() or self.input.exists())
        self.assertEqual(json.loads(self.record.read_bytes())["result"]["reasons"], ["input-missing"])

    def test_an_invalid_report_gives_only_diagnostics(self) -> None:
        document = self.document("success-v1")
        document["selection"]["checks"] = 99
        source = self.directory / "source.json"
        source.write_bytes(encode(document))
        code, err = self.call(*self.arguments(str(source), "--check", check_id(99)), "--", *self.adapter("success-v1"))
        self.assertEqual(code, 1)
        self.assertIn("report.count: ", err)
        self.assertFalse(self.fresh.exists() or self.record.exists() or self.input.exists())


class CommandTest(ReplayTestCase):
    def test_misuse(self) -> None:
        source, adapter = self.path("success-v1"), self.adapter("success-v1")
        corpus = str(self.capture.snapshot.root)
        fresh, record = str(self.fresh), str(self.record)
        known = self.directory / "known-defects.json"
        known.write_bytes(self.declarations("known-defects-v2"))
        linked = self.directory / "linked.json"
        os.link(source, linked)
        alias = str(self.directory / "." / ".." / self.directory.name / "record.json")
        nowhere = str(self.directory / "none" / "file.json")

        def outputs(report: str, document: str, *options: str) -> list[str]:
            return ["replay", source, "--corpus", corpus, "--report", report, "--record", document, *options]

        before = Path(source).read_bytes(), known.read_bytes()
        for what, arguments in (
            ("no adapter", outputs(fresh, record)),
            ("an empty adapter", [*outputs(fresh, record), "--"]),
            ("an adapter without a separator", [*outputs(fresh, record), *adapter]),
            ("no record", ["replay", source, "--corpus", corpus, "--report", fresh, "--", *adapter]),
            ("a directory", [*outputs(str(self.directory), record), "--", *adapter]),
            ("a missing directory", [*outputs(fresh, nowhere), "--", *adapter]),
            ("the source", [*outputs(source, record), "--", *adapter]),
            ("the source through a link", [*outputs(fresh, str(linked)), "--", *adapter]),
            ("the document", [*outputs(str(known), record, "--known-defects", str(known)), "--", *adapter]),
            ("one file twice", [*outputs(alias, record), "--", *adapter]),
            ("standard output twice", [*outputs("-", "-"), "--", *adapter]),
            ("an unknown check", [*outputs(fresh, record, "--check", check_id(99)), "--", *adapter]),
            ("a malformed check", [*outputs(fresh, record, "--check", case_id(2)), "--", *adapter]),
            ("a timeout", [*outputs(fresh, record, "--exit-timeout", "0"), "--", *adapter]),
            ("no snapshot", [*self.arguments(source, corpus=Path(source)), "--", *adapter]),
            ("no source", [*self.arguments(str(self.directory / "none.json")), "--", *adapter]),
        ):
            with self.subTest(what):
                code, err = self.call(*arguments)
                self.assertEqual(code, 2)
                self.assertNotEqual(err, "")
                self.assertFalse(self.fresh.exists() or self.record.exists() or self.input.exists())
        self.assertEqual((Path(source).read_bytes(), known.read_bytes()), before)

    def test_every_argument_after_the_separator_belongs_to_the_adapter(self) -> None:
        adapter = [*self.adapter("success-v1"), "extra=--check"]
        extended = [*adapter[:2], "--", *adapter[2:]]
        # The options may also precede the source report.
        name, source, *options = self.arguments(self.path("success-v1"))
        code, err = self.call(name, *options, source, "--", *extended)
        self.assertEqual(code, 0, err)
        command = self.report()["implementations"][0]["command"]
        self.assertEqual([command["program"], *command["arguments"]], extended)

    def test_recorded_commands_are_never_used(self) -> None:
        marker = self.directory / "started"
        document = self.document("success-v1")
        hostile = f"$(touch {marker})\n\x1b[2J\u202ereplay result: reproduced"
        document["reproduction"]["command"] = [hostile]
        document["corpus"]["path"] = hostile
        program = {"program": PYTHON, "arguments": ["-c", f"open({str(marker)!r}, 'w')", hostile]}
        document["implementations"][0]["command"].update(program)
        source = self.directory / "source.json"
        source.write_bytes(encode(document))
        self.assertEqual(self.call(*self.arguments(str(source)))[0], 2)
        code, err = self.call(*self.arguments(str(source)), "--", *self.adapter("success-v1"))
        self.assertEqual(code, 0, err)
        self.assertFalse(marker.exists())
        self.assertEqual(source.read_bytes(), encode(document))
        self.assertFalse(set(err) & {"\x1b", "\u202e"})
        self.assertEqual(err.count("replay result:"), 1)
        items = {item["name"]: item for item in json.loads(self.record.read_bytes())["items"]}
        self.assertEqual((items["adapter-command"]["state"], items["adapter-command"]["recorded"]), ("changed", program))
        self.assertEqual((items["source-command"]["state"], items["source-command"]["recorded"]), ("unchecked", [hostile]))

    def test_the_recorded_controls_are_shown_and_not_applied(self) -> None:
        code, record, err = self.replay("success-v1", "--response-timeout", "7")
        self.assertEqual(code, 0)
        controls = self.report()["implementations"][0]["session"]["controls"]
        self.assertEqual(controls["response_timeout_ms"], 7000)
        recorded = self.document("success-v1")["implementations"][0]["session"]["controls"]["response_timeout_ms"]
        self.assertIn(f"\ncontrol: response_timeout_ms: recorded {recorded}, used 7000\n", err)
        self.assertEqual(err.count("\ncontrol: "), 1)

    def test_standard_output_has_the_hashed_bytes(self) -> None:
        adapter = self.adapter("mismatch-v1")
        for option, path in (("--report", self.fresh), ("--record", self.record)):
            arguments = self.arguments(self.path("mismatch-v1"))
            arguments[arguments.index(option) + 1] = "-"
            result = subprocess.run([INSTALLED_CLI, *arguments, "--", *adapter], capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs = {"--report": self.fresh, "--record": self.record}
            del outputs[option]
            (other,) = (item.read_bytes() for item in outputs.values())
            fresh, record = (result.stdout, other) if option == "--report" else (other, result.stdout)
            self.assertEqual(json.loads(record)["fresh"]["sha256"], hashlib.sha256(fresh).hexdigest())
            self.assertFalse(path.exists())
            for item in outputs.values():
                item.unlink()

    def test_output_that_cannot_be_written(self) -> None:
        class Full(io.StringIO):
            def write(self, text: str) -> int:
                raise OSError("no space left")

        for option, what in (("--report", "the report"), ("--record", "the replay record")):
            arguments = self.arguments(self.path("success-v1"))
            arguments[arguments.index(option) + 1] = "-"
            code, err = self.call(*arguments, "--", *self.adapter("success-v1"), out=Full())
            self.assertEqual(code, 1)
            self.assertIn(f"cannot write {what}: no space left", err)
            self.assertNotIn("replay result", err)
            # Without a report there is no record. A report stays without its record.
            self.assertEqual((self.fresh.exists(), self.record.exists()), (option == "--record", False))


class SavedReportTest(ReplayTestCase):
    """Replay of reports that the `run` command of this version did not write."""

    def replay_document(
        self, name: str, document: dict[str, Any], *options: str, adapter: list[str] | None = None, corpus: Path | None = None
    ) -> tuple[int, dict[str, Any], str]:
        """Replay a report with the known-defect document and the adapter of the source run `name`."""
        for path in (self.fresh, self.record, self.input):
            path.unlink(missing_ok=True)
        source, data = self.directory / "source.json", encode(document)
        source.write_bytes(data)
        arguments = self.arguments(str(source), *self.options(name), *options, corpus=corpus)
        code, err = self.call(*arguments, "--", *(adapter or self.adapter(name)))
        self.assertEqual(source.read_bytes(), data)
        record = json.loads(self.record.read_bytes())
        self.assertIsNone(record_error(record))
        self.assertEqual(record["fresh"] is None, not self.fresh.exists())
        return code, record, err

    def test_reports_of_the_first_release(self) -> None:
        # The baseline of the reference runs has the reports that v0.1.0 wrote, with placeholders for
        # paths and versions. Only the containment must be a value that the report schema permits.
        baseline = load_baseline()["runs"]
        for name in ("success-v1", "mismatch-v1", "known-defects-v2"):
            for options in ((), ("--check", SECOND)):
                with self.subTest(name, options=options):
                    document = baseline[name]["report"]
                    document["implementations"][0]["session"]["containment"] = "process-group"
                    code, record, err = self.replay_document(name, document, *options)
                    self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])), err)
                    self.assertEqual(self.report()["schema"], document["schema"])
                    self.assertEqual(self.states(record)["preflight", "probe"], "changed")

    def test_reports_of_the_python_api(self) -> None:
        root = self.capture.snapshot.root
        snapshot, policy = load_snapshot(root), SelectionPolicy.of()
        selection = select(snapshot, policy)
        for name, version in (("mismatch-v1", None), ("known-defects-v2", None), ("success-v3", 3), ("known-defects-v3", 3)):
            with self.subTest(name):
                program, *arguments = self.adapter(name)
                session = execute(AdapterCommand(program, tuple(arguments)), snapshot, selection.checks)
                known_defects = load_known_defects(self.declarations(name)) if self.options(name) else None

                def build(sessions: list[Any]) -> dict[str, Any]:
                    report = build_report(
                        snapshot, policy, selection, sessions, corpus_path=str(root),
                        known_defects=known_defects, report_version=version,
                    )
                    return json.loads(report.to_json())

                code, record, err = self.replay_document(name, build([session]))
                self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])), err)
                self.assertEqual(self.states(record)["source", "source-command"], "unavailable")
                code, record, _ = self.replay_document(name, build([session, session]))
                self.assertEqual((code, self.outcome(record)), (1, ("unverified", ["source-not-replayable"])))
                self.assertFalse(self.input.exists())

    def test_evidence_that_the_report_does_not_have(self) -> None:
        # The replay runs and every check gives the same evidence, but that does not verify the snapshot.
        for name in ("success-v1", "known-defects-v2", "success-v3"):
            for options in ((), ("--check", SECOND)):
                with self.subTest(name, options=options):
                    document = self.document(name)
                    document["corpus"]["files"][0]["sha256"] = None
                    code, record, err = self.replay_document(name, document, *options)
                    self.assertEqual((code, self.outcome(record)), (1, ("unverified", ["evidence-unavailable"])))
                    self.assertEqual(self.comparisons(record), {})
                    for stage in ("preflight", "after-run"):
                        self.assertEqual(self.states(record)[stage, "registry-file"], "unavailable")
                    self.assertIn("evidence: preflight: registry-file: unavailable", err)
                    self.assertIsNotNone(record["fresh"])

    def test_a_case_that_the_snapshot_does_not_have(self) -> None:
        corpus = self.corpus()
        corpus.path(CASE_2).unlink()
        for name in ("mismatch-v1", "known-defects-v2", "success-v3"):
            for options, reasons in (((), ["input-missing", "input-changed"]), (("--check", SECOND), ["input-missing"])):
                with self.subTest(name, options=options):
                    code, record, _ = self.replay_document(name, self.document(name), *options, corpus=corpus.root)
                    self.assertEqual((code, self.outcome(record)), (1, ("unverified", reasons)))
                    self.assertIsNone(record["fresh"])
                    self.assertFalse(self.input.exists())

    def test_command_strings_are_never_run(self) -> None:
        marker = self.directory / "started"
        shell = f"x; touch {marker} & echo > {marker} | $(touch {marker}) `touch {marker}`"
        program = {"program": PYTHON, "arguments": ["-c", f"open({str(marker)!r}, 'w')", shell]}
        for name in ("mismatch-v1", "known-defects-v2", "success-v3"):
            document = self.document(name)
            document["reproduction"]["command"] = [PYTHON, "-c", f"open({str(marker)!r}, 'w')"]
            document["implementations"][0]["command"].update(program)
            # The argument of the supplied command reaches the adapter as it is, without a shell.
            adapter = [*self.adapter(name), f"note={shell}"]
            for options in ((), ("--check", SECOND)):
                with self.subTest(name, options=options):
                    code, _, err = self.replay_document(name, document, *options, adapter=adapter)
                    self.assertEqual(code, 0, err)
                    self.assertEqual(self.report()["implementations"][0]["command"]["arguments"], adapter[1:])
                    self.assertFalse(marker.exists())
            with self.subTest(name, adapter="missing"):
                # The recorded command does not replace one that cannot start.
                missing = [str(self.directory / "missing-adapter")]
                code, record, _ = self.replay_document(name, document, adapter=missing)
                self.assertEqual((code, self.outcome(record)), (1, ("unverified", ["execution-failed"])))
                self.assertEqual(record["sessions"]["fresh"], "start-failed")
                self.assertFalse(marker.exists())


class SessionStateTest(ReplayTestCase):
    def test_only_a_full_replay_repeats_earlier_requests(self) -> None:
        name = "session-state"
        code, record, _ = self.replay(name)
        self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])))
        for check in (SEQUENCE, SECOND):
            with self.subTest(check):
                code, record, _ = self.replay(name, "--check", check)
                self.assertEqual((code, self.outcome(record)), (3, ("changed", ["check-changed"])))
                self.assertEqual(self.comparisons(record)[check][1], ["status", "response", "verdict"])
                # The hello record and one request: Probe does not send the earlier ones.
                self.assertEqual(len(self.input.read_bytes().splitlines()), 2)
        # The first request has no earlier ones.
        self.assertEqual(self.replay(name, "--check", FIRST)[0], 0)

    def test_a_focused_replay_says_nothing_about_other_checks(self) -> None:
        adapter = self.adapter("success-v1", "crash", after=1)
        code, record, _ = self.replay("success-v1", "--check", FIRST, adapter=adapter)
        self.assertEqual((code, self.outcome(record)), (0, ("reproduced", [])))
        self.assertEqual([check["check_id"] for check in record["checks"]], [FIRST])
        code, record, _ = self.replay("success-v1", adapter=adapter)
        self.assertEqual((code, self.outcome(record)), (1, ("unverified", ["execution-failed"])))


class RecordSchemaTest(ReplayTestCase):
    def test_the_published_schema(self) -> None:
        directory = files("opentlv_probe") / "record" / "schemas"
        self.assertEqual([item.name for item in directory.iterdir()], ["replay-1.schema.json"])
        schema = json.loads((directory / "replay-1.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        self.assertEqual(schema["$id"], REPLAY_SCHEMA)

    def test_contradictions_are_refused(self) -> None:
        _, valid, _ = self.replay("success-v1", "--check", SECOND)

        def scope(record: dict[str, Any]) -> None:
            record["scope"]["check"] = None

        def refused(record: dict[str, Any]) -> None:
            record["fresh"] = None

        def result(record: dict[str, Any]) -> None:
            record["result"].update(result="changed", exit_code=3)

        def reason(record: dict[str, Any]) -> None:
            record["result"]["reasons"] = ["check-changed"]

        def hidden(record: dict[str, Any]) -> None:
            record["result"].update(result="changed", exit_code=3, reasons=["identity-changed", "check-changed"])

        def changes(record: dict[str, Any]) -> None:
            record["checks"][0]["comparison"] = "changed"

        def member(record: dict[str, Any]) -> None:
            record["items"][0]["time"] = "now"

        self.assertIsNone(record_error(valid))
        for change in (scope, refused, result, reason, hidden, changes, member):
            with self.subTest(change.__name__):
                document = copy.deepcopy(valid)
                change(document)
                self.assertIsNotNone(record_error(document))


if __name__ == "__main__":
    unittest.main()
